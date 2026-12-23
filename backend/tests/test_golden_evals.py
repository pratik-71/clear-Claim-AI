"""
What this file does: Runs the 50-claim golden dataset inside pytest (`10.1` & `10.3`).
Where data comes from: `backend/evals/golden_claims.yaml`.
What we do: Asserts >= 50 cases exist, 0 math failures occur, and pass rate >= 90%.
What we pass next: Blocks bad releases in CI if any rule or math regression appears.
"""

from evals.run_golden_eval import run_golden_evaluation


def test_golden_claims_dataset_passes_ci_quality_gate() -> None:
    report = run_golden_evaluation()

    assert report.total_cases == 50
    assert report.math_failures == 0, f"Math failures: {report.failures}"
    assert report.pass_rate >= 0.90, f"Pass rate {report.pass_rate} < 0.90: {report.failures}"
