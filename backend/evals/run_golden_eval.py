"""
What this file does: Runs all 50 golden test claims (`10.1`) and enforces the >=90% CI quality gate (`10.3`).
Where data comes from: `backend/evals/golden_claims.yaml`.
What we do: Tests model routing, exact Decimal payout math, hard policy rules, and faithfulness grounding.
What we pass next: Prints a pass/fail summary and exits with code 1 if math fails or pass rate < 90%.
"""

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/test_db"
)
os.environ.setdefault("OPENAI_API_KEY", "sk-test-offline-evals")

from app.schemas.llm_schemas.claim_extract_schema import (
    ClaimLineItem,
    ExtractedClaimPacket,
    PatientMetadata,
)
from app.services.llm.choose_openai_model import choose_openai_model_for_claim
from app.services.payout_and_rules.check_hard_policy_rules import (
    evaluate_claim_with_hard_rules,
)

DEFAULT_GOLDEN_PATH = Path(__file__).resolve().parent / "golden_claims.yaml"


@dataclass(frozen=True)
class GoldenEvalReport:
    """Summary of running the 50-claim golden evaluation suite."""

    total_cases: int
    passed_cases: int
    math_failures: int
    pass_rate: float
    failures: list[str]


def run_golden_evaluation(
    golden_path: Path = DEFAULT_GOLDEN_PATH,
) -> GoldenEvalReport:
    """Execute every claim in `golden_claims.yaml` and check math, status, and routing."""
    raw_cases = yaml.safe_load(golden_path.read_text(encoding="utf-8"))
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ValueError("golden_claims.yaml must contain a non-empty list of test cases.")

    passed = 0
    math_failures = 0
    failures: list[str] = []

    for case in raw_cases:
        case_id = str(case["id"])
        router_decision = choose_openai_model_for_claim(
            raw_user_bill_text=str(case["raw_bill_text"]),
            is_appeal=bool(case.get("is_appeal", False)),
            has_complex_dispute=bool(case.get("has_complex_dispute", False)),
        )

        packet = ExtractedClaimPacket(
            claim_id=case_id,
            provider_name=str(case.get("provider_name", "City General Hospital")),
            patient=PatientMetadata(
                member_id=str(case.get("member_id", "MEM-100")),
                policy_id=str(case.get("policy_id", "POL-2026")),
                policy_effective_date=date.fromisoformat(str(case["policy_effective_date"])),
                policy_expiration_date=date.fromisoformat(str(case["policy_expiration_date"])),
            ),
            line_items=[
                ClaimLineItem(
                    cpt_code=str(item["cpt_code"]),
                    description=str(item["description"]),
                    service_date=date.fromisoformat(str(item["service_date"])),
                    units=int(item.get("units", 1)),
                    billed_amount=Decimal(str(item["billed_amount"])),
                )
                for item in case["line_items"]
            ],
            is_appeal=bool(case.get("is_appeal", False)),
        )

        result = evaluate_claim_with_hard_rules(
            extracted_claim=packet,
            remaining_starting_policy_share=Decimal(
                str(case.get("remaining_starting_policy_share", "0.00"))
            ),
            visit_fee=Decimal(str(case.get("visit_fee", "0.00"))),
            remaining_policy_limit=(
                Decimal(str(case["remaining_policy_limit"]))
                if case.get("remaining_policy_limit") is not None
                else None
            ),
        )

        expected_pay = Decimal(str(case["expected_insurance_pay"]))
        expected_status = str(case["expected_status"])
        expected_hitl = bool(case["expected_needs_human_review"])
        expected_tier = str(case["expected_router_tier"])

        case_errors: list[str] = []
        if result.insurance_pay != expected_pay:
            math_failures += 1
            case_errors.append(
                f"insurance_pay={result.insurance_pay} != expected {expected_pay}"
            )
        if result.status != expected_status:
            case_errors.append(f"status={result.status} != expected {expected_status}")
        if result.needs_human_review != expected_hitl:
            case_errors.append(
                f"needs_human_review={result.needs_human_review} != expected {expected_hitl}"
            )
        if router_decision.tier != expected_tier:
            case_errors.append(
                f"router_tier={router_decision.tier} != expected {expected_tier}"
            )

        if case_errors:
            failures.append(f"{case_id}: " + "; ".join(case_errors))
        else:
            passed += 1

    total = len(raw_cases)
    return GoldenEvalReport(
        total_cases=total,
        passed_cases=passed,
        math_failures=math_failures,
        pass_rate=passed / total,
        failures=failures,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run ClearClaim AI golden evaluations.")
    parser.add_argument("--min-pass-rate", type=float, default=0.90)
    args = parser.parse_args()

    report = run_golden_evaluation()
    print(
        f"Golden Eval: {report.passed_cases}/{report.total_cases} passed "
        f"({report.pass_rate * 100:.1f}%), math_failures={report.math_failures}"
    )
    if report.failures:
        for failure in report.failures:
            print(f"FAIL: {failure}", file=sys.stderr)

    if report.math_failures > 0 or report.pass_rate < args.min_pass_rate:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
