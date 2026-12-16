"""Assemble a case grade from retained independent stage receipts."""

from typing import Any

from evals.checks import CheckResult
from evals.execution import GenerationResult
from evals.judge import Judgment


def assemble_record(
    case_id: str,
    generated: GenerationResult,
    checks: CheckResult | None,
    judge: dict[str, Any] | None,
    *,
    framework_failure: bool = False,
) -> dict[str, Any]:
    judge_completed = bool(judge and judge.get("status") == "completed")
    judge_passed = (
        Judgment.model_validate(judge["judgment"]).passed
        if judge_completed and judge
        else None
    )
    failed_execution = (
        framework_failure
        or generated.status != "completed"
        or checks is None
        or not judge_completed
    )
    passed = bool(checks and checks.passed and judge_passed)
    not_run = generated.error_category == "call_budget_exhausted"
    return {
        "case_id": case_id,
        "status": "not_run"
        if not_run
        else "execution_failed"
        if failed_execution
        else ("passed" if passed else "failed"),
        "generation": generated.model_dump(mode="json"),
        "judge": judge,
        "checks": checks.model_dump(mode="json") if checks is not None else None,
        "deterministic_passed": checks.passed if checks is not None else None,
        "judge_passed": judge_passed,
        "framework_failure": framework_failure,
    }
