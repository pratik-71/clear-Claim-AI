"""
What this file does: Defines the data shape for a matching policy rule found in an uploaded rulebook PDF.
Where data comes from: Policy PDF search / retrieval (`policy_id`, `page_number`, `section_title`, `rule_text`).
What we do: Validates that every matched rule includes its source document and page number.
What we pass next: Attaches `PolicyDataExtract` items onto `ClaimPayoutResult` as audit proof.
"""

from pydantic import BaseModel, ConfigDict, Field


class PolicyDataExtract(BaseModel):
    """Matching rule and page number pulled from the uploaded policy PDF."""

    model_config = ConfigDict(str_strip_whitespace=True)

    policy_id: str = Field(..., min_length=1, max_length=64)
    page_number: int = Field(..., ge=1)
    section_title: str = Field(..., min_length=1, max_length=255)
    rule_text: str = Field(..., min_length=1, max_length=1000)
