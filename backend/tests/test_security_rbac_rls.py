"""
What this file does: Tests JWT RBAC, cross-tenant isolation, Postgres RLS DDL, and tenant-safe vector search (`18.1`–`18.3`).
Where data comes from: `app/core/auth.py`, `app/api/claim_audit.py`, `hybrid_search.py`, and Alembic `005`.
What we do: Verifies 401/403 role blocks, Company A vs Company B claim isolation, tenant SQL filters, and RLS DDL.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pytest import CaptureFixture
from sqlalchemy.dialects import postgresql

from app.api.claim_audit import AuditWorkflowRuntime, get_audit_runtime
from app.core.auth import create_access_token
from app.main import app
from app.schemas.llm_schemas.claim_extract_schema import (
    ClaimLineItem,
    ExtractedClaimPacket,
    PatientMetadata,
)
from app.services.retrieval.hybrid_search import (
    build_keyword_search_query,
    build_vector_search_query,
)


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


def test_rbac_blocks_unauthenticated_and_adjuster_on_high_payout_resume() -> None:
    packet = ExtractedClaimPacket(
        claim_id="CLM-RBAC-1",
        provider_name="City General Hospital",
        patient=PatientMetadata(
            member_id="MEM-1",
            policy_id="POL-A",
            policy_effective_date=date(2026, 1, 1),
            policy_expiration_date=date(2026, 12, 31),
        ),
        line_items=[
            ClaimLineItem(
                cpt_code="73721",
                description="Knee MRI",
                service_date=date(2026, 6, 15),
                units=1,
                billed_amount=Decimal("3200.00"),
            )
        ],
    )
    runtime = AuditWorkflowRuntime(extractor=_FakeExtractor(packet))  # type: ignore[arg-type]
    app.dependency_overrides[get_audit_runtime] = lambda: runtime

    try:
        client = TestClient(app)

        # 1. Missing JWT -> 401 Unauthorized
        unauth_res = client.get("/api/claims/audit")
        assert unauth_res.status_code == 401

        # 2. Adjuster from Company A submits claim
        comp_a_adjuster = create_access_token(
            user_id="adj-a", tenant_id="company-a", role="adjuster"
        )
        sub_res = client.post(
            "/api/claims/adjudicate",
            headers={"Authorization": f"Bearer {comp_a_adjuster}"},
            json={
                "raw_user_bill_text": "Member MEM-1, CPT 73721 Knee MRI billed $3200.00.",
            },
        )
        assert sub_res.status_code == 200

        # 3. Adjuster trying to approve >$2,500 claim -> 403 Forbidden
        forbidden_res = client.post(
            "/api/claims/CLM-RBAC-1/resume",
            headers={"Authorization": f"Bearer {comp_a_adjuster}"},
            json={"decision": "approved", "auditor_id": "adj-a", "version": 1},
        )
        assert forbidden_res.status_code == 403

        # 4. Senior Auditor from Company B cannot see or resume Company A's claim
        comp_b_auditor = create_access_token(
            user_id="aud-b", tenant_id="company-b", role="senior_auditor"
        )
        b_headers = {"Authorization": f"Bearer {comp_b_auditor}"}
        assert client.get("/api/claims/audit", headers=b_headers).json() == []
        assert client.get("/api/claims/CLM-RBAC-1/audit", headers=b_headers).status_code == 404
        assert (
            client.post(
                "/api/claims/CLM-RBAC-1/resume",
                headers=b_headers,
                json={"decision": "approved", "auditor_id": "aud-b", "version": 1},
            ).status_code
            == 404
        )
    finally:
        app.dependency_overrides.clear()


def test_hybrid_search_queries_include_tenant_id_filter() -> None:
    vec_sql = str(
        build_vector_search_query(
            query_embedding=[0.1] * 1536,
            policy_id="POL-A",
            tenant_id="company-a",
        ).compile(dialect=postgresql.dialect())
    )
    kw_sql = str(
        build_keyword_search_query(
            query_text="CPT 73721",
            policy_id="POL-A",
            tenant_id="company-a",
        ).compile(dialect=postgresql.dialect())
    )

    assert "policy_chunks.tenant_id =" in vec_sql
    assert "policy_chunks.tenant_id =" in kw_sql


def test_alembic_005_migration_enables_postgres_rls_and_policies(
    capsys: CaptureFixture[str],
) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    command.upgrade(alembic_cfg, "head", sql=True)
    generated_sql = capsys.readouterr().out

    assert "ENABLE ROW LEVEL SECURITY" in generated_sql
    assert "FORCE ROW LEVEL SECURITY" in generated_sql
    assert "CREATE POLICY tenant_isolation_policy_chunks" in generated_sql
    assert "current_setting('app.current_tenant', true)" in generated_sql
