"""
What this file does: Zero-leakage privacy tests for Presidio PII redaction and Token Vault (`16.1`–`16.3`).
Where data comes from: Sample hospital bills with names, SSNs, phones, MRNs, and Member IDs.
What we do: Verifies outbound OpenAI payloads contain zero real PII and that Token Vault rehydration works.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from pytest import CaptureFixture

from app.schemas.llm_schemas.claim_extract_schema import (
    ClaimLineItem,
    ExtractedClaimPacket,
    PatientMetadata,
)
from app.services.llm.extract_details_from_claim import ClaimBillExtractor
from app.services.security.pii_redactor import PiiRedactor


def test_pii_redactor_masks_ssn_mrn_member_id_phone_email_and_rehydrates() -> None:
    redactor = PiiRedactor(use_presidio_if_available=False)
    raw = (
        "Patient: John Doe, SSN: 123-45-6789, MRN-99812, Member MEM-101, "
        "Phone 555-234-5678, Email john.doe@example.com. "
        "CPT 73721 Knee MRI billed $1500.00. Patient: John Doe confirmed."
    )

    result = redactor.redact(raw)

    assert "John Doe" not in result.redacted_text
    assert "123-45-6789" not in result.redacted_text
    assert "MRN-99812" not in result.redacted_text
    assert "MEM-101" not in result.redacted_text
    assert "555-234-5678" not in result.redacted_text
    assert "john.doe@example.com" not in result.redacted_text

    # Clinical CPT code & dollar amount remain intact for extraction
    assert "73721" in result.redacted_text
    assert "$1500.00" in result.redacted_text
    assert "<PERSON_1>" in result.redacted_text
    assert "<US_SSN_1>" in result.redacted_text
    assert "<MRN_1>" in result.redacted_text
    assert "<MEMBER_ID_1>" in result.redacted_text

    restored = PiiRedactor.rehydrate(result.redacted_text, result.token_map)
    assert restored == raw


class _CapturingCompletionsAPI:
    def __init__(self, packet: ExtractedClaimPacket) -> None:
        self._packet = packet
        self.captured_messages: list[dict[str, str]] = []

    async def parse(self, *, model: str, temperature: float, messages: list[dict[str, str]], response_format: Any) -> SimpleNamespace:
        self.captured_messages = messages
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(parsed=self._packet, refusal=None))]
        )


class _FakeOpenAIClient:
    def __init__(self, packet: ExtractedClaimPacket) -> None:
        self.completions = _CapturingCompletionsAPI(packet)
        self.beta = SimpleNamespace(chat=SimpleNamespace(completions=self.completions))


@pytest.mark.anyio
async def test_zero_leakage_outbound_openai_payload_contains_no_real_pii() -> None:
    sample_packet = ExtractedClaimPacket(
        claim_id="CLM-PII-1",
        provider_name="City General Hospital",
        patient=PatientMetadata(
            member_id="MEMBER_ID_1",
            policy_id="POL-2026",
            policy_effective_date=date(2026, 1, 1),
            policy_expiration_date=date(2026, 12, 31),
        ),
        line_items=[
            ClaimLineItem(
                cpt_code="99214",
                description="Outpatient visit",
                service_date=date(2026, 6, 15),
                units=1,
                billed_amount=Decimal("240.00"),
            )
        ],
    )

    fake_client = _FakeOpenAIClient(sample_packet)
    extractor = ClaimBillExtractor(
        openai_client=fake_client,  # type: ignore[arg-type]
        pii_redactor=PiiRedactor(use_presidio_if_available=False),
    )

    await extractor.extract_claim_from_text(
        "Patient: Alice Smith, SSN 987-65-4321, MRN-44556, MEM-7788, CPT 99214 billed $240.00."
    )

    outbound_payload = " ".join(
        msg["content"] for msg in fake_client.completions.captured_messages
    )
    assert "Alice Smith" not in outbound_payload
    assert "987-65-4321" not in outbound_payload
    assert "MRN-44556" not in outbound_payload
    assert "MEM-7788" not in outbound_payload
    assert "<PERSON_1>" in outbound_payload
    assert "<US_SSN_1>" in outbound_payload
    assert "99214" in outbound_payload


def test_alembic_004_migration_creates_pii_token_vault_table(
    capsys: CaptureFixture[str],
) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    command.upgrade(alembic_cfg, "head", sql=True)
    generated_sql = capsys.readouterr().out

    assert "CREATE TABLE pii_token_vault" in generated_sql
