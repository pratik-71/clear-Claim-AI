"""
What this file does: Tests Redis semantic policy caching, version invalidation, and per-tenant rate limits (`19.1`–`19.3`).
Where data comes from: `semantic_cache.py`, `rate_limiter.py`, and `claim_audit.py`.
What we do: Verifies >=0.96 cache hits, tenant isolation, PDF version bump clearing, and HTTP 429 rate limiting.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from decimal import Decimal

import pytest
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
from app.services.cache.rate_limiter import (
    TenantRateLimitExceededError,
    TenantRateLimiter,
)
from app.services.cache.semantic_cache import SemanticPolicyCache


@pytest.mark.anyio
async def test_semantic_cache_hits_above_096_isolates_tenants_and_clears_on_update() -> None:
    cache = SemanticPolicyCache(similarity_threshold=0.96)
    citation = PolicyDataExtract(
        policy_id="POL-2026",
        page_number=14,
        section_title="Imaging",
        rule_text="CPT 73721 Knee MRI max allowed $1,500.",
    )

    base_vec = [1.0, 0.0, 0.0]
    near_identical_vec = [0.99, 0.05, 0.0]  # cosine > 0.99
    unrelated_vec = [0.0, 1.0, 0.0]

    await cache.set_citations(
        tenant_id="company-a",
        policy_id="POL-2026",
        query_text="Does POL-2026 cover Knee MRI 73721?",
        query_embedding=base_vec,
        citations=[citation],
    )

    # 1. Similar question in same tenant + version -> Cache HIT
    hit = await cache.get_similar_citations(
        tenant_id="company-a",
        policy_id="POL-2026",
        query_embedding=near_identical_vec,
    )
    assert hit is not None
    assert hit[0].page_number == 14

    # 2. Unrelated question -> Cache MISS
    miss_low_sim = await cache.get_similar_citations(
        tenant_id="company-a",
        policy_id="POL-2026",
        query_embedding=unrelated_vec,
    )
    assert miss_low_sim is None

    # 3. Different tenant -> Cache MISS (never leaks across companies)
    miss_other_tenant = await cache.get_similar_citations(
        tenant_id="company-b",
        policy_id="POL-2026",
        query_embedding=near_identical_vec,
    )
    assert miss_other_tenant is None

    # 4. Policy PDF updated -> bump_policy_version clears stale cache (19.2)
    new_version = await cache.bump_policy_version(
        tenant_id="company-a",
        policy_id="POL-2026",
    )
    assert new_version == 2
    miss_after_update = await cache.get_similar_citations(
        tenant_id="company-a",
        policy_id="POL-2026",
        query_embedding=near_identical_vec,
    )
    assert miss_after_update is None


@pytest.mark.anyio
async def test_rate_limiter_blocks_over_budget_tenant_with_429_only() -> None:
    limiter = TenantRateLimiter(
        max_requests_per_minute=2,
        max_tokens_per_hour=1000,
    )

    await limiter.check_and_consume(tenant_id="company-a", estimated_tokens=100)
    await limiter.check_and_consume(tenant_id="company-a", estimated_tokens=100)

    # 3rd request for company-a -> HTTP 429
    with pytest.raises(TenantRateLimitExceededError) as exc_info:
        await limiter.check_and_consume(tenant_id="company-a", estimated_tokens=100)
    assert exc_info.value.status_code == 429

    # company-b is unaffected
    await limiter.check_and_consume(tenant_id="company-b", estimated_tokens=100)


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


def test_adjudicate_endpoint_returns_429_when_tenant_rate_limited() -> None:
    packet = ExtractedClaimPacket(
        claim_id="CLM-RL-1",
        provider_name="City General Hospital",
        patient=PatientMetadata(
            member_id="MEM-1",
            policy_id="POL-A",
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
    runtime = AuditWorkflowRuntime(
        extractor=_FakeExtractor(packet),  # type: ignore[arg-type]
        rate_limiter=TenantRateLimiter(max_requests_per_minute=1),
    )
    app.dependency_overrides[get_audit_runtime] = lambda: runtime

    try:
        client = TestClient(app)
        token = create_access_token(
            user_id="adj-1", tenant_id="company-a", role="adjuster"
        )
        headers = {"Authorization": f"Bearer {token}"}

        first = client.post(
            "/api/claims/adjudicate",
            headers=headers,
            json={"raw_user_bill_text": "Member MEM-1, CPT 99214 billed $240.00."},
        )
        assert first.status_code == 200

        second = client.post(
            "/api/claims/adjudicate",
            headers=headers,
            json={"raw_user_bill_text": "Member MEM-1, CPT 99214 billed $240.00."},
        )
        assert second.status_code == 429
    finally:
        app.dependency_overrides.clear()
