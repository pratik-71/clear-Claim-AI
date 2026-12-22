"""
What this file does: Decides whether to use the fast/cheap AI (`gpt-4o-mini`) or the smarter AI (`gpt-4o`).
Where data comes from: The user's bill text and two flags (`is_appeal`, `has_complex_dispute`).
What we do: Uses the fast AI for normal bills, and the smarter AI for appeals, disputes, or very long text.
What we pass next: Gives the chosen model name to `extract_details_from_claim.py`.
"""

from dataclasses import dataclass
from typing import Literal

FAST_SMALL_MODEL = "gpt-4o-mini"
SMART_REASONING_MODEL = "gpt-4o"

LONG_CLAIM_CHAR_THRESHOLD = 4000
COMPLEX_CLAIM_KEYWORDS = (
    "appeal",
    "dispute",
    "reconsideration",
    "denied previously",
    "prior denial",
    "grievance",
)


@dataclass(frozen=True)
class ModelChoiceDecision:
    """Selected OpenAI model and the plain-English reason it was chosen."""

    model_name: str
    tier: Literal["fast_small", "smart_reasoning"]
    reason: str


def choose_openai_model_for_claim(
    *,
    raw_user_bill_text: str,
    is_appeal: bool = False,
    has_complex_dispute: bool = False,
) -> ModelChoiceDecision:
    """Send simple extraction to `gpt-4o-mini` and messy appeals/disputes to `gpt-4o`."""
    if is_appeal:
        return ModelChoiceDecision(
            model_name=SMART_REASONING_MODEL,
            tier="smart_reasoning",
            reason="Claim is marked as an appeal.",
        )

    if has_complex_dispute:
        return ModelChoiceDecision(
            model_name=SMART_REASONING_MODEL,
            tier="smart_reasoning",
            reason="Claim has a complex dispute flag.",
        )

    cleaned_text = raw_user_bill_text.strip()
    lowered_text = cleaned_text.lower()
    matched_keyword = next(
        (keyword for keyword in COMPLEX_CLAIM_KEYWORDS if keyword in lowered_text),
        None,
    )
    if matched_keyword is not None:
        return ModelChoiceDecision(
            model_name=SMART_REASONING_MODEL,
            tier="smart_reasoning",
            reason=f"Detected complex claim keyword: '{matched_keyword}'.",
        )

    if len(cleaned_text) > LONG_CLAIM_CHAR_THRESHOLD:
        return ModelChoiceDecision(
            model_name=SMART_REASONING_MODEL,
            tier="smart_reasoning",
            reason=f"Long claim text ({len(cleaned_text)} chars > {LONG_CLAIM_CHAR_THRESHOLD}).",
        )

    return ModelChoiceDecision(
        model_name=FAST_SMALL_MODEL,
        tier="fast_small",
        reason="Standard CPT bill extraction.",
    )
