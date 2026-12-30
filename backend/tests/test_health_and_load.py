"""
What this file does: Tests `/health` liveness endpoint and concurrent SSE load test (`1.4` & `20.2`).
Where data comes from: FastAPI `app` with stubbed `ClaimBillExtractor` via `httpx.ASGITransport`.
What we do: Fires 20 concurrent SSE requests and verifies 0 failures and p95 TTFT < 500ms.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.progress_loader import get_claim_extractor
from app.main import app
from app.schemas.llm_schemas.claim_extract_schema import (
    ClaimLineItem,
    ExtractedClaimPacket,
    PatientMetadata,
)
from evals.load_test import run_concurrent_sse_load_test


class _FastFakeExtractor:
    async def extract_claim_from_text(
        self,
        raw_user_bill_text: str,
        *,
        is_appeal: bool = False,
        has_complex_dispute: bool = False,
    ) -> ExtractedClaimPacket:
        return ExtractedClaimPacket(
            claim_id="CLM-LOAD-1",
            provider_name="City General Hospital",
            patient=PatientMetadata(
                member_id="MEM-100",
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


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["app"] == "ClearClaim AI"


@pytest.mark.anyio
async def test_concurrent_sse_load_meets_500ms_ttft_target() -> None:
    app.dependency_overrides[get_claim_extractor] = lambda: _FastFakeExtractor()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            summary = await run_concurrent_sse_load_test(
                client=client, concurrency=20
            )
    finally:
        app.dependency_overrides.clear()

    assert summary.total_requests == 20
    assert summary.succeeded == 20
    assert summary.failed == 0
    assert summary.p95_ttft_ms < 500.0
