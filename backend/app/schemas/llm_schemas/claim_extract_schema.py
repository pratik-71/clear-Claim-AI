"""
What this file does: Defines the exact data shape and validation rules for an extracted hospital claim.
Where data comes from: Raw bill text extracted by OpenAI (`extract_details_from_claim.py`) or form input.
What we do: Enforces valid dates, positive dollar amounts, and 5-character CPT codes.
What we pass next: Passes a clean `ExtractedClaimPacket` to `payout_and_rules/` for math and rule checks.
"""

import re
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CPT_CODE_PATTERN = re.compile(r"^\d{4}[0-9A-Z]$")


class PatientMetadata(BaseModel):
    """Validated patient and policy metadata attached to a claim."""

    model_config = ConfigDict(str_strip_whitespace=True)

    member_id: str = Field(..., min_length=1, max_length=64)
    policy_id: str = Field(..., min_length=1, max_length=64)
    policy_effective_date: date
    policy_expiration_date: date

    @model_validator(mode="after")
    def validate_policy_dates(self) -> "PatientMetadata":
        if self.policy_expiration_date < self.policy_effective_date:
            raise ValueError(
                "policy_expiration_date cannot be earlier than policy_effective_date."
            )
        return self


class ClaimLineItem(BaseModel):
    """Single billed medical service line extracted from a claim."""

    model_config = ConfigDict(str_strip_whitespace=True)

    cpt_code: str = Field(..., description="5-character CPT code (e.g., 99214)")
    description: str = Field(..., min_length=1, max_length=255)
    service_date: date
    units: int = Field(default=1, ge=1)
    billed_amount: Decimal = Field(
        ...,
        gt=Decimal("0"),
        max_digits=12,
        decimal_places=2,
        description="Positive billed amount in USD",
    )

    @field_validator("cpt_code", mode="before")
    @classmethod
    def validate_cpt_code(cls, value: str) -> str:
        normalized = str(value).strip().upper()
        if not CPT_CODE_PATTERN.match(normalized):
            raise ValueError(
                f"Invalid CPT code '{value}'. Expected 5 characters (e.g., '99214' or '0001F')."
            )
        return normalized

    @field_validator("service_date")
    @classmethod
    def validate_service_date(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("service_date cannot be in the future.")
        return value


class ExtractedClaimPacket(BaseModel):
    """Structured claim packet produced by form input or AI extraction."""

    model_config = ConfigDict(str_strip_whitespace=True)

    claim_id: str = Field(..., min_length=1, max_length=64)
    patient: PatientMetadata
    provider_name: str = Field(..., min_length=1, max_length=200)
    line_items: list[ClaimLineItem] = Field(..., min_length=1)
    is_appeal: bool = False
    notes: str | None = Field(default=None, max_length=2000)
