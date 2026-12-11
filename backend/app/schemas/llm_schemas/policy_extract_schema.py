from pydantic import BaseModel, ConfigDict, Field


class PolicyDataExtract(BaseModel):
    """Matching rule and page number pulled from the uploaded policy PDF."""

    model_config = ConfigDict(str_strip_whitespace=True)

    policy_id: str = Field(..., min_length=1, max_length=64)
    page_number: int = Field(..., ge=1)
    section_title: str = Field(..., min_length=1, max_length=255)
    rule_text: str = Field(..., min_length=1, max_length=1000)
