"""
What this file does: Defines strict Pydantic v2 input and output shapes for ClearClaim's FastMCP tools.
Where data comes from: Tool calls from LangGraph or external MCP clients.
What we do: Validates member IDs, policy IDs, and non-negative Decimal money values.
What we pass next: Used by `mcp_server/server.py` so every tool call has a strict contract.
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class DeductibleLookupInput(BaseModel):
    """Input for checking a member's remaining deductible / starting policy share."""

    model_config = ConfigDict(str_strip_whitespace=True)

    member_id: str = Field(..., min_length=1, max_length=64)
    policy_id: str = Field(..., min_length=1, max_length=64)


class DeductibleStatusOutput(BaseModel):
    """Validated deductible and policy limit summary returned by FastMCP."""

    member_id: str
    policy_id: str
    remaining_starting_policy_share: Decimal = Field(..., ge=Decimal("0.00"))
    visit_fee: Decimal = Field(..., ge=Decimal("0.00"))
    remaining_policy_limit: Decimal | None = Field(default=None, ge=Decimal("0.00"))


class ClaimHistoryInput(BaseModel):
    """Input for fetching a member's recent claim history."""

    model_config = ConfigDict(str_strip_whitespace=True)

    member_id: str = Field(..., min_length=1, max_length=64)
    limit: int = Field(default=10, ge=1, le=50)


class PastClaimSummary(BaseModel):
    """Single historical claim record."""

    claim_id: str
    service_date: str
    cpt_code: str
    status: str
    insurance_pay: Decimal = Field(..., ge=Decimal("0.00"))


class ClaimHistoryOutput(BaseModel):
    """Validated list of past claims for a member."""

    member_id: str
    claims: list[PastClaimSummary] = Field(default_factory=list)


class PayoutPreviewInput(BaseModel):
    """Input for running deterministic Decimal payout preview via MCP."""

    model_config = ConfigDict(str_strip_whitespace=True)

    total_billed: Decimal = Field(..., gt=Decimal("0.00"))
    remaining_starting_policy_share: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00")
    )
    visit_fee: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    remaining_policy_limit: Decimal | None = Field(default=None, ge=Decimal("0.00"))


class PayoutPreviewOutput(BaseModel):
    """Exact-cent payout preview returned by FastMCP."""

    total_user_bill: Decimal
    insurance_pay: Decimal
    needs_human_review: bool


class DisburseClaimInput(BaseModel):
    """Input for the write-only `disburse_claim` payout tool."""

    model_config = ConfigDict(str_strip_whitespace=True)

    claim_id: str = Field(..., min_length=1, max_length=64)
    member_id: str = Field(..., min_length=1, max_length=64)
    amount: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    adjuster_id: str = Field(default="auto_system", min_length=1, max_length=64)
    idempotency_key: str = Field(..., min_length=1, max_length=128)
    approved_by: str | None = Field(default=None, max_length=64)


class DisburseClaimOutput(BaseModel):
    """Idempotent payout confirmation returned by `disburse_claim`."""

    claim_id: str
    disbursed_amount: Decimal
    adjuster_id: str
    idempotency_key: str
    status: str
    already_disbursed: bool = False
