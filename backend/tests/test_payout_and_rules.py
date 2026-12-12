"""
What this file does: Runs fast offline unit tests for payout math and hard policy rules.
Where data comes from: Sample `ExtractedClaimPacket` test inputs created inside each test.
What we do: Tests $2,500.00 vs $2,500.01, expired policies, zero share left, duplicates, and caps.
What we pass next: Reports pass/fail results via `pytest` without calling OpenAI or Postgres.
"""

from datetime import date
from decimal import Decimal

from app.schemas.llm_schemas.claim_extract_schema import (
    ClaimLineItem,
    ExtractedClaimPacket,
    PatientMetadata,
)
from app.services.payout_and_rules.calculate_claim_payout import calculate_claim_payout
from app.services.payout_and_rules.check_hard_policy_rules import (
    evaluate_claim_with_hard_rules,
)


def make_test_claim(
    *,
    line_items: list[ClaimLineItem],
    effective_date: date = date(2026, 1, 1),
    expiration_date: date = date(2026, 12, 31),
    is_appeal: bool = False,
) -> ExtractedClaimPacket:
    return ExtractedClaimPacket(
        claim_id="CLM-TEST-1",
        patient=PatientMetadata(
            member_id="MEM-100",
            policy_id="POL-GOLD",
            policy_effective_date=effective_date,
            policy_expiration_date=expiration_date,
        ),
        provider_name="City General Hospital",
        line_items=line_items,
        is_appeal=is_appeal,
    )


def test_exact_2500_payout_is_auto_approved() -> None:
    claim = make_test_claim(
        line_items=[
            ClaimLineItem(
                cpt_code="99214",
                description="Outpatient visit",
                service_date=date(2026, 5, 10),
                billed_amount=Decimal("2500.00"),
            )
        ]
    )

    result = evaluate_claim_with_hard_rules(
        extracted_claim=claim,
        remaining_starting_policy_share=Decimal("0.00"),
        human_review_limit=Decimal("2500.00"),
    )

    assert result.status == "approved"
    assert result.needs_human_review is False
    assert result.insurance_pay == Decimal("2500.00")


def test_payout_over_2500_requires_human_review() -> None:
    claim = make_test_claim(
        line_items=[
            ClaimLineItem(
                cpt_code="73721",
                description="Knee MRI",
                service_date=date(2026, 5, 10),
                billed_amount=Decimal("2500.01"),
            )
        ]
    )

    result = evaluate_claim_with_hard_rules(
        extracted_claim=claim,
        remaining_starting_policy_share=Decimal("0.00"),
        human_review_limit=Decimal("2500.00"),
    )

    assert result.status == "needs_human_review"
    assert result.needs_human_review is True
    assert result.insurance_pay == Decimal("2500.01")


def test_expired_policy_is_denied_with_zero_payout() -> None:
    claim = make_test_claim(
        effective_date=date(2025, 1, 1),
        expiration_date=date(2025, 12, 31),
        line_items=[
            ClaimLineItem(
                cpt_code="99214",
                description="Outpatient visit",
                service_date=date(2026, 1, 15),
                billed_amount=Decimal("500.00"),
            )
        ],
    )

    result = evaluate_claim_with_hard_rules(
        extracted_claim=claim,
        remaining_starting_policy_share=Decimal("0.00"),
    )

    assert result.status == "denied"
    assert result.needs_human_review is False
    assert result.insurance_pay == Decimal("0.00")


def test_zero_starting_share_left_applies_only_visit_fee() -> None:
    claim = make_test_claim(
        line_items=[
            ClaimLineItem(
                cpt_code="99214",
                description="Doctor visit",
                service_date=date(2026, 5, 10),
                billed_amount=Decimal("1000.00"),
            )
        ]
    )

    result = evaluate_claim_with_hard_rules(
        extracted_claim=claim,
        remaining_starting_policy_share=Decimal("0.00"),
        visit_fee=Decimal("100.00"),
    )

    assert result.status == "approved"
    assert result.starting_policy_share == Decimal("0.00")
    assert result.visit_fee == Decimal("100.00")
    assert result.insurance_pay == Decimal("900.00")


def test_duplicate_cpt_code_on_same_date_flags_human_review() -> None:
    claim = make_test_claim(
        line_items=[
            ClaimLineItem(
                cpt_code="99214",
                description="Doctor visit",
                service_date=date(2026, 5, 10),
                billed_amount=Decimal("200.00"),
            ),
            ClaimLineItem(
                cpt_code="99214",
                description="Doctor visit (duplicate)",
                service_date=date(2026, 5, 10),
                billed_amount=Decimal("200.00"),
            ),
        ]
    )

    result = evaluate_claim_with_hard_rules(
        extracted_claim=claim,
        remaining_starting_policy_share=Decimal("0.00"),
    )

    assert result.status == "needs_human_review"
    assert result.needs_human_review is True
    assert any("duplicate" in check.lower() for check in result.checks_done)


def test_annual_policy_limit_caps_payout() -> None:
    claim = make_test_claim(
        line_items=[
            ClaimLineItem(
                cpt_code="27447",
                description="Major knee surgery",
                service_date=date(2026, 5, 10),
                billed_amount=Decimal("1000000.00"),
            )
        ]
    )

    breakdown = calculate_claim_payout(
        extracted_claim=claim,
        remaining_starting_policy_share=Decimal("1000.00"),
        visit_fee=Decimal("0.00"),
        remaining_policy_limit=Decimal("500000.00"),
    )

    assert breakdown.total_user_bill == Decimal("1000000.00")
    assert breakdown.insurance_pay == Decimal("500000.00")
    assert breakdown.was_capped_by_policy_limit is True


def test_bill_smaller_than_starting_share_pays_zero() -> None:
    claim = make_test_claim(
        line_items=[
            ClaimLineItem(
                cpt_code="99213",
                description="Short consultation",
                service_date=date(2026, 5, 10),
                billed_amount=Decimal("400.00"),
            )
        ]
    )

    breakdown = calculate_claim_payout(
        extracted_claim=claim,
        remaining_starting_policy_share=Decimal("1000.00"),
        visit_fee=Decimal("100.00"),
    )

    assert breakdown.starting_policy_share_applied == Decimal("400.00")
    assert breakdown.visit_fee_applied == Decimal("0.00")
    assert breakdown.insurance_pay == Decimal("0.00")
