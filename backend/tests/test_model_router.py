"""
What this file does: Tests the small vs. smart OpenAI model router.
Where data comes from: Sample claim texts and appeal/dispute flags.
What we do: Verifies simple claims pick `gpt-4o-mini` and appeals/disputes/long text pick `gpt-4o`.
What we pass next: Reports pass/fail results via `pytest` without calling OpenAI.
"""

from app.services.llm.choose_openai_model import (
    FAST_SMALL_MODEL,
    SMART_REASONING_MODEL,
    choose_openai_model_for_claim,
)


def test_simple_claim_routes_to_fast_small_model() -> None:
    decision = choose_openai_model_for_claim(
        raw_user_bill_text="Member MEM-100, CPT 99214 outpatient visit, billed $240.00.",
    )

    assert decision.model_name == FAST_SMALL_MODEL
    assert decision.tier == "fast_small"


def test_appeal_flag_routes_to_smart_reasoning_model() -> None:
    decision = choose_openai_model_for_claim(
        raw_user_bill_text="CPT 73721 knee MRI billed $1450.00.",
        is_appeal=True,
    )

    assert decision.model_name == SMART_REASONING_MODEL
    assert decision.tier == "smart_reasoning"


def test_dispute_keyword_in_text_routes_to_smart_reasoning_model() -> None:
    decision = choose_openai_model_for_claim(
        raw_user_bill_text="Requesting reconsideration after prior denial for CPT 73721.",
    )

    assert decision.model_name == SMART_REASONING_MODEL
    assert decision.tier == "smart_reasoning"


def test_long_claim_text_routes_to_smart_reasoning_model() -> None:
    decision = choose_openai_model_for_claim(
        raw_user_bill_text="x" * 4001,
    )

    assert decision.model_name == SMART_REASONING_MODEL
    assert decision.tier == "smart_reasoning"
