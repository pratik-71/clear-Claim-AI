"""
What this file does: Write-only MCP tool server (`clearclaim-write-tools`) isolated for money payouts.
Where data comes from: Approved claim IDs and payout amounts from authorized workflow steps.
What we do: Exposes `disburse_claim` with HITL approval enforcement (>$2,500) and pay-once idempotency.
What we pass next: Returns `DisburseClaimOutput` confirming the single payout.
"""

from decimal import Decimal

from mcp.server.mcpserver import MCPServer

from app.core.config import settings
from mcp_server.schemas import DisburseClaimInput, DisburseClaimOutput


def create_write_mcp_server(
    disbursed_ledger: dict[str, Decimal] | None = None,
) -> MCPServer:
    """Create the isolated write MCP server containing only payout/mutation tools."""
    mcp = MCPServer("clearclaim-write-tools")
    ledger = disbursed_ledger if disbursed_ledger is not None else {}

    @mcp.tool()
    def disburse_claim(request: DisburseClaimInput) -> DisburseClaimOutput:
        """Pay a claim at most once; payouts > HITL_REVIEW_LIMIT require `approved_by`."""
        if request.claim_id in ledger:
            return DisburseClaimOutput(
                claim_id=request.claim_id,
                disbursed_amount=ledger[request.claim_id],
                status="already_disbursed",
                already_disbursed=True,
            )

        if request.amount > settings.HITL_REVIEW_LIMIT and not (
            request.approved_by and request.approved_by.strip()
        ):
            raise PermissionError(
                f"Payout {request.amount} exceeds {settings.HITL_REVIEW_LIMIT} and requires Senior Auditor approval."
            )

        ledger[request.claim_id] = request.amount
        return DisburseClaimOutput(
            claim_id=request.claim_id,
            disbursed_amount=request.amount,
            status="disbursed",
            already_disbursed=False,
        )

    return mcp
