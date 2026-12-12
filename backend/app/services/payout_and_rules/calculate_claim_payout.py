"""
What this file does: Calculates exact claim payout amounts in plain Python (no AI math).
Where data comes from: `ExtractedClaimPacket` plus the patient's remaining share, visit fee, and policy limit.
What we do: Sums line items, subtracts `starting_policy_share` and `visit_fee`, and caps at `remaining_policy_limit`.
What we pass next: Returns `PayoutCalculationBreakdown` to `check_hard_policy_rules.py`.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from app.schemas.llm_schemas.claim_extract_schema import ClaimLineItem, ExtractedClaimPacket

TWO_DECIMAL_PLACES = Decimal("0.01")
ZERO_AMOUNT = Decimal("0.00")


def round_to_cents(amount: Decimal) -> Decimal:
    """Round any Decimal money value to exact 2 decimal places."""
    return amount.quantize(TWO_DECIMAL_PLACES, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PayoutCalculationBreakdown:
    """Exact-cent breakdown produced by the payout calculator."""

    total_user_bill: Decimal
    starting_policy_share_applied: Decimal
    visit_fee_applied: Decimal
    insurance_pay: Decimal
    was_capped_by_policy_limit: bool
    checks_done: list[str]


def sum_total_user_bill(line_items: list[ClaimLineItem]) -> Decimal:
    """Add up all billed line items using exact Decimal arithmetic."""
    running_total = sum((item.billed_amount for item in line_items), ZERO_AMOUNT)
    return round_to_cents(running_total)


def calculate_claim_payout(
    extracted_claim: ExtractedClaimPacket,
    remaining_starting_policy_share: Decimal,
    visit_fee: Decimal = ZERO_AMOUNT,
    remaining_policy_limit: Decimal | None = None,
) -> PayoutCalculationBreakdown:
    """Compute exact insurance payout in Python without any AI math."""
    if remaining_starting_policy_share < ZERO_AMOUNT:
        raise ValueError("remaining_starting_policy_share cannot be negative.")
    if visit_fee < ZERO_AMOUNT:
        raise ValueError("visit_fee cannot be negative.")
    if remaining_policy_limit is not None and remaining_policy_limit < ZERO_AMOUNT:
        raise ValueError("remaining_policy_limit cannot be negative.")

    total_user_bill = sum_total_user_bill(extracted_claim.line_items)
    checks_done: list[str] = [f"Summed {len(extracted_claim.line_items)} line item(s): {total_user_bill}"]

    starting_share_to_apply = round_to_cents(
        min(total_user_bill, remaining_starting_policy_share)
    )
    bill_after_starting_share = round_to_cents(total_user_bill - starting_share_to_apply)

    visit_fee_to_apply = round_to_cents(min(bill_after_starting_share, visit_fee))
    payable_before_limit = round_to_cents(bill_after_starting_share - visit_fee_to_apply)

    checks_done.append(
        f"Subtracted starting_policy_share ({starting_share_to_apply}) and visit_fee ({visit_fee_to_apply})"
    )

    was_capped_by_policy_limit = False
    if remaining_policy_limit is not None and payable_before_limit > remaining_policy_limit:
        insurance_pay = round_to_cents(remaining_policy_limit)
        was_capped_by_policy_limit = True
        checks_done.append(
            f"Capped payout at remaining_policy_limit ({insurance_pay})"
        )
    else:
        insurance_pay = payable_before_limit

    return PayoutCalculationBreakdown(
        total_user_bill=total_user_bill,
        starting_policy_share_applied=starting_share_to_apply,
        visit_fee_applied=visit_fee_to_apply,
        insurance_pay=insurance_pay,
        was_capped_by_policy_limit=was_capped_by_policy_limit,
        checks_done=checks_done,
    )
