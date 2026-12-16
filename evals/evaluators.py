"""Pydantic Evals evaluators with separately retained check/judge evidence."""

import asyncio
from time import monotonic
from typing import Any

from pydantic_ai import Agent, capture_run_messages
from pydantic_ai.messages import ModelMessage
from pydantic_evals.evaluators import EvaluationReason, Evaluator, EvaluatorContext

from evals.artifacts import ArtifactStore
from evals.budget import CallBudget
from evals.checks import CheckResult, check_extraction
from evals.execution import (
    EXECUTION_ERRORS,
    GenerationResult,
    captured_metadata,
    error_category,
    require_complete_response,
    result_metadata,
)
from evals.judge import Judgment, judge_case
from evals.models import ExtractionCase


class DeterministicEvaluator(Evaluator[ExtractionCase, GenerationResult]):
    def __init__(self, store: ArtifactStore, variant: str) -> None:
        self.results: dict[str, CheckResult] = {}
        self.store, self.variant = store, variant

    def evaluate(self, ctx: EvaluatorContext[ExtractionCase, GenerationResult]):
        if ctx.output.raw is None or ctx.output.normalized is None:
            return {
                "deterministic_passed": EvaluationReason(False, "Generation failed.")
            }
        result = check_extraction(ctx.inputs, ctx.output.raw, ctx.output.normalized)
        self.results[ctx.inputs.id] = result
        self.store.write_json(
            f"attempts/{self.variant}/{ctx.inputs.id}/checks.json",
            result.model_dump(mode="json"),
        )
        return {
            "deterministic_passed": EvaluationReason(
                result.passed, "; ".join(result.reasons) or "All bounded checks passed."
            )
        }


class JudgeEvaluator(Evaluator[ExtractionCase, GenerationResult]):
    def __init__(
        self,
        agent: Agent[None, Judgment],
        budget: CallBudget,
        store: ArtifactStore,
        variant: str,
        telemetry,
    ) -> None:
        self.agent, self.budget, self.store = agent, budget, store
        self.variant, self.telemetry = variant, telemetry
        self.results: dict[str, dict[str, Any]] = {}

    async def evaluate(self, ctx: EvaluatorContext[ExtractionCase, GenerationResult]):
        if ctx.output.raw is None or ctx.output.normalized is None:
            return {
                "judge_execution_ok": EvaluationReason(
                    False, "Skipped after generation failure."
                )
            }
        with self.telemetry.span(
            "Evaluation judge", variant=self.variant, case_id=ctx.inputs.id
        ) as trace:
            outcome = await self._judge(ctx.inputs, ctx.output)
            outcome["trace"] = trace
        self.results[ctx.inputs.id] = outcome
        self.store.write_json(
            f"attempts/{self.variant}/{ctx.inputs.id}/judge.json", outcome
        )
        if outcome["status"] != "completed":
            return {
                "judge_execution_ok": EvaluationReason(False, outcome["error_category"])
            }
        judgment = Judgment.model_validate(outcome["judgment"])
        return {
            "judge_passed": EvaluationReason(
                judgment.passed,
                judgment.hard_failure_reason or "See retained dimension reasons.",
            ),
            **{
                name: getattr(judgment, name).value
                for name in ("correctness", "completeness", "evidence", "outcome")
            },
        }

    async def _judge(
        self, case: ExtractionCase, generated: GenerationResult
    ) -> dict[str, Any]:
        started = monotonic()
        captured: list[ModelMessage] = []
        try:
            self.budget.reserve("judge", case_id=case.id, variant=self.variant)
            assert generated.raw is not None and generated.normalized is not None
            with capture_run_messages() as captured:
                async with asyncio.timeout(60):
                    result = await judge_case(
                        case, generated.raw, generated.normalized, self.agent
                    )
                    require_complete_response(result)
            return {
                "status": "completed",
                "judgment": result.output.model_dump(mode="json"),
                **result_metadata(result),
                "duration_seconds": monotonic() - started,
            }
        except EXECUTION_ERRORS as error:
            return {
                "status": "execution_failed",
                "error_category": error_category(error),
                **captured_metadata(captured),
                "duration_seconds": monotonic() - started,
            }
        except BaseException as error:
            if not isinstance(error, Exception):
                self.budget.halt()
            raise
