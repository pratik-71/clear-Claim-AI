"""
What this file does: Runs strict yes/no policy rules and builds the final claim decision.
Where data comes from: `ExtractedClaimPacket`, patient policy limits, and `calculate_claim_payout.py`.
What we do: Checks active policy dates, spots duplicate CPT codes, flags payouts > $2,500 (or appeals).
What we pass next: Returns a validated `ClaimPayoutResult` for the API response / human review queue.
"""

from decimal import Decimal

from app.core.config import settings
from app.schemas.llm_response_validation_schemas.claim_result_schema import (
    ClaimPayoutResult,
    ClaimResultStatus,
)
from app.schemas.llm_schemas.claim_extract_schema import ClaimLineItem, ExtractedClaimPacket
from app.schemas.llm_schemas.policy_extract_schema import PolicyDataExtract
from app.services.payout_and_rules.calculate_claim_payout import (
    ZERO_AMOUNT,
    calculate_claim_payout,
    sum_total_user_bill,
)


def find_out_of_coverage_items(
    extracted_claim: ExtractedClaimPacket,
) -> list[ClaimLineItem]:
    """Return any line items whose service_date falls outside the policy active dates."""
    policy_start_date = extracted_claim.patient.policy_effective_date
    policy_end_date = extracted_claim.patient.policy_expiration_date

    return [
        item
        for item in extracted_claim.line_items
        if item.service_date < policy_start_date or item.service_date > policy_end_date
    ]


def find_duplicate_cpt_codes(
    extracted_claim: ExtractedClaimPacket,
) -> list[str]:
    """Return any CPT codes billed more than once on the same service date."""
    seen_code_and_date: set[tuple[str, object]] = set()
    duplicate_codes: list[str] = []

    for item in extracted_claim.line_items:
        key = (item.cpt_code, item.service_date)
        if key in seen_code_and_date and item.cpt_code not in duplicate_codes:
            duplicate_codes.append(item.cpt_code)
        seen_code_and_date.add(key)

    return duplicate_codes


def evaluate_claim_with_hard_rules(
    extracted_claim: ExtractedClaimPacket,
    remaining_starting_policy_share: Decimal,
    visit_fee: Decimal = ZERO_AMOUNT,
    remaining_policy_limit: Decimal | None = None,
    matched_policy_rules: list[PolicyDataExtract] | None = None,
    human_review_limit: Decimal = settings.HITL_REVIEW_LIMIT,
) -> ClaimPayoutResult:
    """Apply deterministic policy rules and return a validated ClaimPayoutResult."""
    policy_rules = matched_policy_rules or []

    # Rule 1: Visit date must be inside active policy dates
    out_of_coverage_items = find_out_of_coverage_items(extracted_claim)
    if out_of_coverage_items:
        total_user_bill = sum_total_user_bill(extracted_claim.line_items)
        invalid_dates = ", ".join(
            f"{item.cpt_code} ({item.service_date})" for item in out_of_coverage_items
        )
        return ClaimPayoutResult(
            claim_id=extracted_claim.claim_id,
            status="denied",
            total_user_bill=total_user_bill,
            starting_policy_share=ZERO_AMOUNT,
            visit_fee=ZERO_AMOUNT,
            insurance_pay=ZERO_AMOUNT,
            needs_human_review=False,
            checks_done=[
                f"Denied: service date outside active policy window "
                f"({extracted_claim.patient.policy_effective_date} to "
                f"{extracted_claim.patient.policy_expiration_date}) for {invalid_dates}."
            ],
            matched_policy_rules=policy_rules,
        )

    # Rule 2: Calculate exact payout (with annual policy limit cap)
    payout_breakdown = calculate_claim_payout(
        extracted_claim=extracted_claim,
        remaining_starting_policy_share=remaining_starting_policy_share,
        visit_fee=visit_fee,
        remaining_policy_limit=remaining_policy_limit,
    )
    checks_done = list(payout_breakdown.checks_done)
    checks_done.append("Verified all service dates are within active policy dates.")

    # Rule 3: Check for duplicate CPT codes on the same date
    duplicate_codes = find_duplicate_cpt_codes(extracted_claim)
    has_duplicates = len(duplicate_codes) > 0
    if has_duplicates:
        checks_done.append(
            f"Flagged duplicate CPT code(s) on same service date: {', '.join(duplicate_codes)}."
        )
    else:
        checks_done.append("No duplicate CPT codes found.")

    # Rule 4: Flag payouts strictly above $2,500 (or duplicates / appeals) for human review
    exceeds_review_limit = payout_breakdown.insurance_pay > human_review_limit
    if exceeds_review_limit:
        checks_done.append(
            f"Flagged for human review: payout ({payout_breakdown.insurance_pay}) "
            f"exceeds limit ({human_review_limit})."
        )
    else:
        checks_done.append(
            f"Payout ({payout_breakdown.insurance_pay}) is within auto-approval limit ({human_review_limit})."
        )

    if extracted_claim.is_appeal:
        checks_done.append("Flagged for human review: claim is marked as an appeal.")

    needs_human_review = (
        exceeds_review_limit or has_duplicates or extracted_claim.is_appeal
    )
    final_status: ClaimResultStatus = (
        "needs_human_review" if needs_human_review else "approved"
    )

    return ClaimPayoutResult(
        claim_id=extracted_claim.claim_id,
        status=final_status,
        total_user_bill=payout_breakdown.total_user_bill,
        starting_policy_share=payout_breakdown.starting_policy_share_applied,
        visit_fee=payout_breakdown.visit_fee_applied,
        insurance_pay=payout_breakdown.insurance_pay,
        needs_human_review=needs_human_review,
        checks_done=checks_done,
        matched_policy_rules=policy_rules,
    )
