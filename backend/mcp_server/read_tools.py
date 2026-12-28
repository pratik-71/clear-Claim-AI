"""
What this file does: Read-only MCP tool server (`clearclaim-read-tools`) with zero write/payout permissions.
Where data comes from: Read-only member deductible and claim history records.
What we do: Exposes `get_deductible_remaining`, `query_claim_history`, and `calculate_payout_preview`.
What we pass next: Returns validated Pydantic read-only results to LangGraph or MCP clients.
"""

from decimal import Decimal

from mcp.server.mcpserver import MCPServer

from app.core.config import settings
from app.services.payout_and_rules.calculate_claim_payout import (
    ZERO_AMOUNT,
    round_to_cents,
)
from mcp_server.schemas import (
    ClaimHistoryInput,
    ClaimHistoryOutput,
    DeductibleLookupInput,
    DeductibleStatusOutput,
    PastClaimSummary,
    PayoutPreviewInput,
    PayoutPreviewOutput,
)

_DEFAULT_MEMBER_DEDUCTIBLES: dict[str, tuple[Decimal, Decimal, Decimal | None]] = {
    "MEM-100": (Decimal("40.00"), Decimal("20.00"), Decimal("10000.00")),
    "MEM-101": (Decimal("100.00"), Decimal("25.00"), Decimal("5000.00")),
}

_DEFAULT_CLAIM_HISTORY: dict[str, list[PastClaimSummary]] = {
    "MEM-100": [
        PastClaimSummary(
            claim_id="CLM-HIST-001",
            service_date="2026-03-10",
            cpt_code="99214",
            status="approved",
            insurance_pay=Decimal("180.00"),
        )
    ]
}


def create_read_mcp_server() -> MCPServer:
    """Create the read-only MCP server (cannot mutate DB or disburse money)."""
    mcp = MCPServer("clearclaim-read-tools")

    @mcp.tool()
    def get_deductible_remaining(
        request: DeductibleLookupInput,
    ) -> DeductibleStatusOutput:
        """Look up a member's remaining starting policy share, visit fee, and annual cap."""
        share, fee, cap = _DEFAULT_MEMBER_DEDUCTIBLES.get(
            request.member_id,
            (Decimal("0.00"), Decimal("0.00"), None),
        )
        return DeductibleStatusOutput(
            member_id=request.member_id,
            policy_id=request.policy_id,
            remaining_starting_policy_share=share,
            visit_fee=fee,
            remaining_policy_limit=cap,
        )

    @mcp.tool()
    def query_claim_history(request: ClaimHistoryInput) -> ClaimHistoryOutput:
        """Fetch recent past claims for a member (read-only lookup)."""
        history = _DEFAULT_CLAIM_HISTORY.get(request.member_id, [])
        return ClaimHistoryOutput(
            member_id=request.member_id,
            claims=history[: request.limit],
        )

    @mcp.tool()
    def calculate_payout_preview(request: PayoutPreviewInput) -> PayoutPreviewOutput:
        """Compute exact-cent Decimal payout preview and HITL flag without side effects."""
        total = round_to_cents(request.total_billed)
        after_share = max(
            ZERO_AMOUNT,
            round_to_cents(total - request.remaining_starting_policy_share),
        )
        after_fee = max(
            ZERO_AMOUNT,
            round_to_cents(after_share - request.visit_fee),
        )
        if request.remaining_policy_limit is not None:
            insurance_pay = min(after_fee, round_to_cents(request.remaining_policy_limit))
        else:
            insurance_pay = after_fee

        return PayoutPreviewOutput(
            total_user_bill=total,
            insurance_pay=insurance_pay,
            needs_human_review=insurance_pay > settings.HITL_REVIEW_LIMIT,
        )

    return mcp
