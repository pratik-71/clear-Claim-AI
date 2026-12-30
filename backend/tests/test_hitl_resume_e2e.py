"""
What this file does: End-to-end pause-and-resume integration test (`15.3`).
Where data comes from: `POST /api/claims/adjudicate`, `GET /api/claims/{id}/audit`, and `POST /api/claims/{id}/resume`.
What we do: Sends a $3,200 claim, verifies it pauses with $0 paid, resumes with approval, and verifies 1 payout + 409 on stale edit.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from app.api.claim_audit import AuditWorkflowRuntime, get_audit_runtime
from app.core.auth import create_access_token
from app.main import app
from app.schemas.llm_schemas.claim_extract_schema import (
    ClaimLineItem,
    ExtractedClaimPacket,
    PatientMetadata,
)
from app.schemas.llm_schemas.policy_extract_schema import PolicyDataExtract
from app.services.retrieval.reranker import RetrievedPolicyContext


class _FakeExtractor:
    def __init__(self, packet: ExtractedClaimPacket) -> None:
        self._packet = packet

    async def extract_claim_from_text(
        self,
        raw_user_bill_text: str,
        *,
        is_appeal: bool = False,
        has_complex_dispute: bool = False,
    ) -> ExtractedClaimPacket:
        return self._packet


def test_full_pause_and_resume_flow_for_3200_claim() -> None:
    packet = ExtractedClaimPacket(
        claim_id="CLM-E2E-3200",
        provider_name="Metro Surgical Center",
        patient=PatientMetadata(
            member_id="MEM-3200",
            policy_id="POL-2026",
            policy_effective_date=date(2026, 1, 1),
            policy_expiration_date=date(2026, 12, 31),
        ),
        line_items=[
            ClaimLineItem(
                cpt_code="73721",
                description="Knee MRI with contrast",
                service_date=date(2026, 6, 15),
                units=1,
                billed_amount=Decimal("3200.00"),
            )
        ],
    )

    async def fake_retriever(query: str, policy_id: str) -> list[RetrievedPolicyContext]:
        return [
            RetrievedPolicyContext(
                parent_id="POL-2026::p14",
                policy_id="POL-2026",
                section_title="Imaging & Prior Auth",
                page_start=14,
                page_end=14,
                effective_date=date(2026, 1, 1),
                content_markdown="CPT 73721 requires Senior Auditor sign-off above $2,500.",
                rerank_score=0.97,
                matched_child_ids=("POL-2026::p14::c1",),
                citation=PolicyDataExtract(
                    policy_id="POL-2026",
                    page_number=14,
                    section_title="Imaging & Prior Auth",
                    rule_text="CPT 73721 requires Senior Auditor sign-off above $2,500.",
                ),
            )
        ]

    runtime = AuditWorkflowRuntime(
        extractor=_FakeExtractor(packet),  # type: ignore[arg-type]
        clause_retriever=fake_retriever,
    )
    app.dependency_overrides[get_audit_runtime] = lambda: runtime

    try:
        client = TestClient(app)
        adjuster_token = create_access_token(
            user_id="adj-1", tenant_id="acme-health", role="adjuster"
        )
        auditor_token = create_access_token(
            user_id="aud-jane", tenant_id="acme-health", role="senior_auditor"
        )
        adjuster_headers = {"Authorization": f"Bearer {adjuster_token}"}
        auditor_headers = {"Authorization": f"Bearer {auditor_token}"}

        # 1. Submit $3,200 claim -> must pause at hitl_gate with $0 paid
        adjudicate_res = client.post(
            "/api/claims/adjudicate",
            headers=adjuster_headers,
            json={
                "raw_user_bill_text": "Member MEM-3200, CPT 73721 Knee MRI billed $3200.00.",
                "policy_id": "POL-2026",
                "remaining_starting_policy_share": "100.00",
                "visit_fee": "0.00",
            },
        )
        assert adjudicate_res.status_code == 200
        paused_body = adjudicate_res.json()
        assert paused_body["claim_id"] == "CLM-E2E-3200"
        assert paused_body["paused"] is True
        assert paused_body["version"] == 1
        assert Decimal(paused_body["disbursed_amount"]) == Decimal("0.00")
        assert paused_body["payout_result"]["status"] == "needs_human_review"
        assert len(runtime.disbursed_ledger) == 0

        # 2. Auditor loads side-by-side proof
        detail_res = client.get(
            "/api/claims/CLM-E2E-3200/audit", headers=auditor_headers
        )
        assert detail_res.status_code == 200
        assert detail_res.json()["payout_result"]["matched_policy_rules"][0]["page_number"] == 14

        # 3. Senior Auditor approves -> wakes LangGraph & releases exactly 1 payout ($3,100.00)
        resume_res = client.post(
            "/api/claims/CLM-E2E-3200/resume",
            headers=auditor_headers,
            json={
                "decision": "approved",
                "auditor_id": "auditor_jane",
                "version": 1,
            },
        )
        assert resume_res.status_code == 200
        resumed_body = resume_res.json()
        assert resumed_body["paused"] is False
        assert resumed_body["version"] == 2
        assert resumed_body["payout_result"]["status"] == "approved"
        assert Decimal(resumed_body["disbursed_amount"]) == Decimal("3100.00")
        assert runtime.disbursed_ledger == {"CLM-E2E-3200": Decimal("3100.00")}
        assert len(runtime.audit_logs) == 1

        # 4. Second auditor clicking with stale version=1 gets 409 Conflict & no double payout
        stale_res = client.post(
            "/api/claims/CLM-E2E-3200/resume",
            headers=auditor_headers,
            json={
                "decision": "denied",
                "auditor_id": "auditor_bob",
                "version": 1,
            },
        )
        assert stale_res.status_code == 409
        assert len(runtime.audit_logs) == 1
    finally:
        app.dependency_overrides.clear()
