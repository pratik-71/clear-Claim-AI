from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ClaimResultStatus = Literal[
    "approved",
    "denied",
    "needs_human_review",
    "blocked_suspicious",
]


class PolicyDataExtract(BaseModel):
    """Matching rule and page number pulled from the uploaded policy PDF."""

    model_config = ConfigDict(str_strip_whitespace=True)

    policy_id: str = Field(..., min_length=1, max_length=64)
    page_number: int = Field(..., ge=1)
    section_title: str = Field(..., min_length=1, max_length=255)
    rule_text: str = Field(..., min_length=1, max_length=1000)


class ClaimPayoutResult(BaseModel):
    """Final bill breakdown showing deductions and what insurance pays."""

    model_config = ConfigDict(str_strip_whitespace=True)

    claim_id: str = Field(..., min_length=1, max_length=64)
    status: ClaimResultStatus
    total_user_bill: Decimal = Field(..., ge=Decimal("0"), max_digits=12, decimal_places=2)
    starting_policy_share: Decimal = Field(
        ..., ge=Decimal("0"), max_digits=12, decimal_places=2
    )
    visit_fee: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0"), max_digits=12, decimal_places=2
    )
    insurance_pay: Decimal = Field(..., ge=Decimal("0"), max_digits=12, decimal_places=2)
    needs_human_review: bool = False
    checks_done: list[str] = Field(..., min_length=1)
    matched_policy_rules: list[PolicyDataExtract] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_money_bounds(self) -> "ClaimPayoutResult":
        if self.starting_policy_share > self.total_user_bill:
            raise ValueError("starting_policy_share cannot exceed total_user_bill.")
        if self.insurance_pay > self.total_user_bill:
            raise ValueError("insurance_pay cannot exceed total_user_bill.")
        return self
