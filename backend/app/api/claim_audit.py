"""
What this file does: Exposes audit queue, side-by-side proof, and `/resume` endpoints with HTTP 409 double-edit protection.
Where data comes from: Paused LangGraph workflows (`claim_graph.py`) and `write_tools.py` (`disburse_claim`).
What we do: Runs claims through LangGraph, pauses >$2,500 claims at `hitl_gate`, serves proof, and wakes with `Command(resume=...)`.
What we pass next: Returns `ClaimAuditDetail` to Next.js `/audit/[claimId]` and releases at most 1 payout on approval.
"""

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field

from app.agents.claim_graph import (
    ClauseRetrieverFn,
    MemberHistoryFn,
    build_claim_graph,
    build_claim_thread_config,
)
from app.core.auth import AuthenticatedUser, get_current_user, require_roles
from app.schemas.llm_response_validation_schemas.claim_result_schema import (
    ClaimPayoutResult,
)
from app.schemas.llm_schemas.claim_extract_schema import ExtractedClaimPacket
from app.services.cache.rate_limiter import TenantRateLimiter
from app.services.llm.extract_details_from_claim import ClaimBillExtractor
from mcp_server.write_tools import AuditLogEntry, create_write_mcp_server

router = APIRouter(prefix="/api/claims", tags=["audit"])


class AdjudicateClaimRequest(BaseModel):
    """Input for running a claim through the pausable LangGraph workflow."""

    model_config = ConfigDict(str_strip_whitespace=True)

    raw_user_bill_text: str = Field(..., min_length=1)
    policy_id: str | None = None
    is_appeal: bool = False
    has_complex_dispute: bool = False
    remaining_starting_policy_share: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0"), max_digits=12, decimal_places=2
    )
    visit_fee: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0"), max_digits=12, decimal_places=2
    )
    remaining_policy_limit: Decimal | None = Field(
        default=None, ge=Decimal("0"), max_digits=12, decimal_places=2
    )


class ResumeClaimRequest(BaseModel):
    """Auditor decision payload with optimistic locking `version`."""

    model_config = ConfigDict(str_strip_whitespace=True)

    decision: Literal["approved", "denied"]
    auditor_id: str = Field(..., min_length=1, max_length=64)
    version: int = Field(..., ge=1)


class ClaimAuditDetail(BaseModel):
    """Side-by-side proof and payout state rendered on `/audit/[claimId]`."""

    claim_id: str
    tenant_id: str = "default"
    version: int
    paused: bool
    disbursed_amount: Decimal
    auditor_id: str | None = None
    remaining_starting_policy_share: Decimal
    visit_fee: Decimal
    remaining_policy_limit: Decimal | None = None
    extracted_claim: ExtractedClaimPacket
    payout_result: ClaimPayoutResult


@dataclass
class _StoredClaimReview:
    claim_id: str
    tenant_id: str
    version: int
    paused: bool
    disbursed_amount: Decimal
    auditor_id: str | None
    remaining_starting_policy_share: Decimal
    visit_fee: Decimal
    remaining_policy_limit: Decimal | None
    extracted_claim: ExtractedClaimPacket
    payout_result: ClaimPayoutResult


@dataclass
class AuditWorkflowRuntime:
    """In-memory runtime holding checkpointer, write MCP ledger, and review records."""

    checkpointer: InMemorySaver = field(default_factory=InMemorySaver)
    disbursed_ledger: dict[str, Decimal] = field(default_factory=dict)
    audit_logs: list[AuditLogEntry] = field(default_factory=list)
    reviews: dict[str, _StoredClaimReview] = field(default_factory=dict)
    extractor: ClaimBillExtractor | None = None
    clause_retriever: ClauseRetrieverFn | None = None
    history_lookup: MemberHistoryFn | None = None
    rate_limiter: TenantRateLimiter = field(default_factory=TenantRateLimiter)

    def build_graph(self) -> Any:
        return build_claim_graph(
            extractor=self.extractor,
            clause_retriever=self.clause_retriever,
            history_lookup=self.history_lookup,
            checkpointer=self.checkpointer,
        )

    async def disburse_once(
        self,
        *,
        claim_id: str,
        member_id: str,
        amount: Decimal,
        auditor_id: str,
        version: int,
    ) -> Decimal:
        if amount <= Decimal("0.00"):
            return Decimal("0.00")

        write_server = create_write_mcp_server(
            disbursed_ledger=self.disbursed_ledger,
            audit_log=self.audit_logs,
        )
        call_result = await write_server.call_tool(
            "disburse_claim",
            {
                "request": {
                    "claim_id": claim_id,
                    "member_id": member_id,
                    "amount": str(amount),
                    "adjuster_id": auditor_id,
                    "idempotency_key": f"resume-{claim_id}-v{version}",
                    "approved_by": auditor_id,
                }
            },
        )
        payload = json.loads(call_result.content[0].text)
        return Decimal(str(payload["disbursed_amount"]))


_default_runtime = AuditWorkflowRuntime()


def get_audit_runtime() -> AuditWorkflowRuntime:
    """Provide the shared AuditWorkflowRuntime (overridable in tests)."""
    return _default_runtime


def _to_audit_detail(record: _StoredClaimReview) -> ClaimAuditDetail:
    return ClaimAuditDetail(
        claim_id=record.claim_id,
        tenant_id=record.tenant_id,
        version=record.version,
        paused=record.paused,
        disbursed_amount=record.disbursed_amount,
        auditor_id=record.auditor_id,
        remaining_starting_policy_share=record.remaining_starting_policy_share,
        visit_fee=record.visit_fee,
        remaining_policy_limit=record.remaining_policy_limit,
        extracted_claim=record.extracted_claim,
        payout_result=record.payout_result,
    )


@router.post("/adjudicate", response_model=ClaimAuditDetail)
async def adjudicate_claim_workflow(
    request: AdjudicateClaimRequest,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    runtime: Annotated[AuditWorkflowRuntime, Depends(get_audit_runtime)],
) -> ClaimAuditDetail:
    """Run claim through LangGraph; pause at `hitl_gate` with $0 paid if human review is needed."""
    estimated_tokens = max(1, len(request.raw_user_bill_text) // 4)
    await runtime.rate_limiter.check_and_consume(
        tenant_id=current_user.tenant_id,
        estimated_tokens=estimated_tokens,
    )
    graph = runtime.build_graph()
    # First run without thread_id? No — we extract claim_id deterministically via initial invoke on a temp thread or extract first.
    # Run initial graph using a temporary thread_id, then mirror snapshot if needed; simpler: extract claim_id via ainvoke with policy/bill.
    temp_config = build_claim_thread_config("pending-claim")
    state = await graph.ainvoke(
        {
            "raw_user_bill_text": request.raw_user_bill_text,
            "policy_id": request.policy_id,
            "is_appeal": request.is_appeal,
            "has_complex_dispute": request.has_complex_dispute,
            "remaining_starting_policy_share": request.remaining_starting_policy_share,
            "visit_fee": request.visit_fee,
            "remaining_policy_limit": request.remaining_policy_limit,
        },
        config=temp_config,
    )

    if state.get("error") and "payout_result" not in state:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(state["error"]),
        )

    extracted: ExtractedClaimPacket = state["extracted_claim"]
    payout_result: ClaimPayoutResult = state["payout_result"]
    claim_id = extracted.claim_id
    is_paused = "__interrupt__" in state

    # Re-run on the claim's canonical thread_id if paused so `/resume` wakes `thread_id = claim_id`
    if is_paused:
        canonical_config = build_claim_thread_config(claim_id)
        await graph.ainvoke(
            {
                "raw_user_bill_text": request.raw_user_bill_text,
                "policy_id": request.policy_id,
                "is_appeal": request.is_appeal,
                "has_complex_dispute": request.has_complex_dispute,
                "remaining_starting_policy_share": request.remaining_starting_policy_share,
                "visit_fee": request.visit_fee,
                "remaining_policy_limit": request.remaining_policy_limit,
            },
            config=canonical_config,
        )

    disbursed_amount = Decimal("0.00")
    if not is_paused and payout_result.status == "approved" and payout_result.insurance_pay > 0:
        disbursed_amount = await runtime.disburse_once(
            claim_id=claim_id,
            member_id=extracted.patient.member_id,
            amount=payout_result.insurance_pay,
            auditor_id="auto_system",
            version=1,
        )

    record = _StoredClaimReview(
        claim_id=claim_id,
        tenant_id=current_user.tenant_id,
        version=1,
        paused=is_paused,
        disbursed_amount=disbursed_amount,
        auditor_id=None if is_paused else "auto_system",
        remaining_starting_policy_share=state.get(
            "remaining_starting_policy_share", request.remaining_starting_policy_share
        ),
        visit_fee=state.get("visit_fee", request.visit_fee),
        remaining_policy_limit=state.get(
            "remaining_policy_limit", request.remaining_policy_limit
        ),
        extracted_claim=extracted,
        payout_result=payout_result,
    )
    runtime.reviews[claim_id] = record
    return _to_audit_detail(record)


@router.get("/audit", response_model=list[ClaimAuditDetail])
async def list_audit_claims(
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    runtime: Annotated[AuditWorkflowRuntime, Depends(get_audit_runtime)],
) -> list[ClaimAuditDetail]:
    """List all claims in the caller's tenant audit queue (paused claims first)."""
    tenant_claims = [
        item
        for item in runtime.reviews.values()
        if item.tenant_id == current_user.tenant_id
    ]
    ordered = sorted(
        tenant_claims,
        key=lambda item: (not item.paused, item.claim_id),
    )
    return [_to_audit_detail(item) for item in ordered]


@router.get("/{claim_id}/audit", response_model=ClaimAuditDetail)
async def get_claim_audit_detail(
    claim_id: str,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    runtime: Annotated[AuditWorkflowRuntime, Depends(get_audit_runtime)],
) -> ClaimAuditDetail:
    """Return full side-by-side proof for `/audit/[claimId]` (tenant-isolated)."""
    record = runtime.reviews.get(claim_id)
    if record is None or record.tenant_id != current_user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Claim '{claim_id}' not found in audit queue.",
        )
    return _to_audit_detail(record)


@router.post("/{claim_id}/resume", response_model=ClaimAuditDetail)
async def resume_claim_review(
    claim_id: str,
    request: ResumeClaimRequest,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_roles("senior_auditor", "admin"))
    ],
    runtime: Annotated[AuditWorkflowRuntime, Depends(get_audit_runtime)],
) -> ClaimAuditDetail:
    """Wake paused LangGraph workflow (Senior Auditor/Admin only, tenant-isolated, HTTP 409 lock)."""
    record = runtime.reviews.get(claim_id)
    if record is None or record.tenant_id != current_user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Claim '{claim_id}' not found in audit queue.",
        )

    if not record.paused or record.version != request.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Stale review version {request.version} for '{claim_id}' "
                f"(current version is {record.version})."
            ),
        )

    graph = runtime.build_graph()
    thread_config = build_claim_thread_config(claim_id)
    resumed_state = await graph.ainvoke(
        Command(
            resume={
                "decision": request.decision,
                "auditor_id": request.auditor_id,
            }
        ),
        config=thread_config,
    )

    updated_result: ClaimPayoutResult = resumed_state["payout_result"]
    disbursed_amount = record.disbursed_amount
    if request.decision == "approved" and updated_result.insurance_pay > 0:
        disbursed_amount = await runtime.disburse_once(
            claim_id=claim_id,
            member_id=record.extracted_claim.patient.member_id,
            amount=updated_result.insurance_pay,
            auditor_id=request.auditor_id,
            version=record.version,
        )

    record.version += 1
    record.paused = False
    record.auditor_id = request.auditor_id
    record.disbursed_amount = disbursed_amount
    record.payout_result = updated_result

    return _to_audit_detail(record)
