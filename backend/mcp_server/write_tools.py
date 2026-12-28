"""
What this file does: Write-only MCP tool server (`clearclaim-write-tools`) with idempotent payouts and append-only audit logs.
Where data comes from: Approved claim IDs, payout amounts, adjuster IDs, and unique idempotency keys.
What we do: Enforces HITL approval (>$2,500), deduplicates by `idempotency_key` and `claim_id`, and logs every payout.
What we pass next: Returns `DisburseClaimOutput` confirming the single payout.
"""

from dataclasses import dataclass
from decimal import Decimal

from mcp.server.mcpserver import MCPServer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import PayoutAuditLog, PayoutDisbursement
from mcp_server.schemas import DisburseClaimInput, DisburseClaimOutput


@dataclass(frozen=True)
class AuditLogEntry:
    """In-memory representation of one append-only payout audit log record."""

    claim_id: str
    action: str
    amount: Decimal
    adjuster_id: str
    idempotency_key: str


async def disburse_claim_in_db(
    session: AsyncSession,
    request: DisburseClaimInput,
) -> DisburseClaimOutput:
    """Execute `disburse_claim` inside a Postgres transaction with idempotency_key & audit log."""
    if request.amount > settings.HITL_REVIEW_LIMIT and not (
        request.approved_by and request.approved_by.strip()
    ):
        raise PermissionError(
            f"Payout {request.amount} exceeds {settings.HITL_REVIEW_LIMIT} and requires Senior Auditor approval."
        )

    existing_stmt = select(PayoutDisbursement).where(
        (PayoutDisbursement.idempotency_key == request.idempotency_key)
        | (PayoutDisbursement.claim_id == request.claim_id)
    )
    existing = (await session.execute(existing_stmt)).scalars().first()
    if existing is not None:
        return DisburseClaimOutput(
            claim_id=existing.claim_id,
            disbursed_amount=Decimal(str(existing.amount)),
            adjuster_id=existing.adjuster_id,
            idempotency_key=existing.idempotency_key,
            status="already_disbursed",
            already_disbursed=True,
        )

    session.add(
        PayoutDisbursement(
            claim_id=request.claim_id,
            member_id=request.member_id,
            amount=float(request.amount),
            adjuster_id=request.adjuster_id,
            idempotency_key=request.idempotency_key,
        )
    )
    session.add(
        PayoutAuditLog(
            claim_id=request.claim_id,
            action="disbursed",
            amount=float(request.amount),
            adjuster_id=request.adjuster_id,
            idempotency_key=request.idempotency_key,
        )
    )
    await session.flush()

    return DisburseClaimOutput(
        claim_id=request.claim_id,
        disbursed_amount=request.amount,
        adjuster_id=request.adjuster_id,
        idempotency_key=request.idempotency_key,
        status="disbursed",
        already_disbursed=False,
    )


def create_write_mcp_server(
    disbursed_ledger: dict[str, Decimal] | None = None,
    idempotency_keys: dict[str, DisburseClaimOutput] | None = None,
    audit_log: list[AuditLogEntry] | None = None,
) -> MCPServer:
    """Create the isolated write MCP server containing only payout/mutation tools."""
    mcp = MCPServer("clearclaim-write-tools")
    ledger = disbursed_ledger if disbursed_ledger is not None else {}
    key_store = idempotency_keys if idempotency_keys is not None else {}
    logs = audit_log if audit_log is not None else []

    @mcp.tool()
    def disburse_claim(request: DisburseClaimInput) -> DisburseClaimOutput:
        """Pay a claim at most once using idempotency_key + append-only audit log."""
        if request.idempotency_key in key_store:
            existing = key_store[request.idempotency_key]
            return existing.model_copy(
                update={"status": "already_disbursed", "already_disbursed": True}
            )

        if request.claim_id in ledger:
            return DisburseClaimOutput(
                claim_id=request.claim_id,
                disbursed_amount=ledger[request.claim_id],
                adjuster_id=request.adjuster_id,
                idempotency_key=request.idempotency_key,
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
        output = DisburseClaimOutput(
            claim_id=request.claim_id,
            disbursed_amount=request.amount,
            adjuster_id=request.adjuster_id,
            idempotency_key=request.idempotency_key,
            status="disbursed",
            already_disbursed=False,
        )
        key_store[request.idempotency_key] = output
        logs.append(
            AuditLogEntry(
                claim_id=request.claim_id,
                action="disbursed",
                amount=request.amount,
                adjuster_id=request.adjuster_id,
                idempotency_key=request.idempotency_key,
            )
        )
        return output

    return mcp
