"""Run a frozen two-prompt comparison without database or application requests."""

import subprocess
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any, cast

from pydantic import Field, TypeAdapter, field_validator
from pydantic_ai import Agent
from pydantic_ai.capabilities import Instrumentation
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModelSettings
from pydantic_evals import Case, Dataset

from app.agent import INSTRUCTIONS, ExtractionResult
from app.telemetry_scrubbing import CredentialRedactor
from evals.artifacts import ArtifactStore, checksum, file_checksum
from evals.budget import CallBudget, CallBudgetExceeded
from evals.dataset import load_dataset
from evals.evaluators import DeterministicEvaluator, JudgeEvaluator
from evals.execution import GenerationResult, generate_case
from evals.judge import Judgment
from evals.models import EvaluationModel, ExtractionCase
from evals.prompts import JUDGE_RUBRIC, PROMPT_DELTA
from evals.telemetry import EvaluationTelemetry

__all__ = ["CallBudget", "CallBudgetExceeded", "EvaluationConfig", "run_comparison"]


class EvaluationConfig(EvaluationModel):
    dataset_path: Path
    output_dir: Path
    model_name: str
    settings: dict[str, Any] = Field(
        default_factory=lambda: {"max_tokens": 2048, "timeout": 60}
    )

    @field_validator("settings")
    @classmethod
    def bounded_settings(cls, value: dict[str, Any]) -> dict[str, Any]:
        settings = {"max_tokens": 2048, "timeout": 60, **value}
        if set(settings) - {"max_tokens", "timeout", "openai_reasoning_effort"}:
            raise ValueError("Unexpected evaluation model setting.")
        if settings["max_tokens"] != 2048 or settings["timeout"] != 60:
            raise ValueError(
                "The approved comparison uses 2048 output tokens and 60 seconds."
            )
        if settings.get("openai_reasoning_effort") not in {None, "none"}:
            raise ValueError("Unexpected evaluation reasoning setting.")
        return settings


def frozen_manifest(
    config: EvaluationConfig, snapshot, prompts: dict[str, str]
) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return {
        "schema_version": 1,
        "experiment_id": config.output_dir.name,
        "created_at": datetime.now(UTC).isoformat(),
        "app_commit": commit,
        "dataset_sha256": snapshot.sha256,
        "dataset_version": snapshot.version,
        "case_ids": [case.id for case in snapshot.cases],
        "blocked_ids": snapshot.blocked_ids,
        "repetitions": 1,
        "changed_factor": "extraction_instructions",
        "prompt_delta": PROMPT_DELTA,
        "prompts": prompts,
        "prompt_sha256": {name: checksum(text) for name, text in prompts.items()},
        "judge_rubric": JUDGE_RUBRIC,
        "judge_rubric_sha256": checksum(JUDGE_RUBRIC),
        "generation_model": config.model_name,
        "judge_model": config.model_name,
        "generation_settings": config.settings,
        "judge_settings": config.settings,
        "unspecified_settings": "Provider defaults; effective values not returned are unknown.",
        "sdk_retries": 0,
        "structured_output_retries": 0,
        "stage_deadline_seconds": 60,
        "model_call_limit": 60,
        "gateway_label": "existing configured gateway; credentials/URL excluded",
        "isolation": "Direct extraction and pure normalization; no database or HTTP application calls.",
        "dependencies": {
            name: version(name)
            for name in ("pydantic-ai-slim", "pydantic-evals", "pydantic", "logfire")
        },
        "cost_policy": "Retain provider/SDK-reported cost where available; unknown is not zero.",
    }


def case_record(
    case: ExtractionCase, generated: GenerationResult, checks, judge
) -> dict[str, Any]:
    failed_execution = (
        generated.status != "completed"
        or judge is None
        or judge["status"] != "completed"
    )
    judge_passed = bool(
        judge
        and judge.get("judgment")
        and Judgment.model_validate(judge["judgment"]).passed
    )
    passed = bool(checks and checks.passed and judge_passed)
    return {
        "case_id": case.id,
        "status": "execution_failed"
        if failed_execution
        else ("passed" if passed else "failed"),
        "generation": generated.model_dump(mode="json"),
        "judge": judge,
        "checks": checks.model_dump(mode="json") if checks is not None else None,
        "deterministic_passed": checks.passed if checks is not None else None,
        "judge_passed": judge_passed if not failed_execution else None,
    }


async def run_variant(
    config: EvaluationConfig,
    snapshot,
    store: ArtifactStore,
    budget: CallBudget,
    model: Model,
    judge_model: Model,
    prompt: str,
    variant: str,
    telemetry: EvaluationTelemetry,
) -> None:
    agent = Agent(
        model,
        output_type=ExtractionResult,
        instructions=prompt,
        model_settings=cast(OpenAIChatModelSettings, config.settings),
        retries=0,
        capabilities=[Instrumentation(telemetry.instrumentation)]
        if telemetry.enabled
        else [],
    )
    judge_agent = Agent(
        judge_model,
        output_type=Judgment,
        instructions=JUDGE_RUBRIC,
        model_settings=cast(OpenAIChatModelSettings, config.settings),
        retries=0,
        capabilities=[Instrumentation(telemetry.instrumentation)]
        if telemetry.enabled
        else [],
    )
    checks = DeterministicEvaluator()
    judge = JudgeEvaluator(judge_agent, budget, store, variant, telemetry)
    generated_results: dict[str, GenerationResult] = {}

    async def task(case: ExtractionCase) -> GenerationResult:
        with telemetry.span(
            "Evaluation extraction", variant=variant, case_id=case.id
        ) as trace:
            result = await generate_case(case, agent, budget, variant)
            result = result.model_copy(update={"trace": trace})
        generated_results[case.id] = result
        store.write_json(
            f"attempts/{variant}/{case.id}/generation.json",
            result.model_dump(mode="json"),
        )
        return result

    dataset = Dataset(
        name=f"extraction-{variant}",
        cases=[Case(name=case.id, inputs=case) for case in snapshot.cases],
        evaluators=[checks, judge],
    )
    report = await dataset.evaluate(
        task,
        name=f"{config.output_dir.name}-{variant}",
        max_concurrency=1,
        progress=False,
        repeat=1,
    )
    if report.failures or any(case.evaluator_failures for case in report.cases):
        raise ValueError(
            "Evaluation framework failure; inspect retained attempts before further action."
        )
    store.write_json(
        f"framework/{variant}.json",
        TypeAdapter(type(report)).dump_python(report, mode="json"),
    )
    for case in snapshot.cases:
        store.write_json(
            f"{variant}/{case.id}.json",
            case_record(
                case,
                generated_results[case.id],
                checks.results.get(case.id),
                judge.results.get(case.id),
            ),
        )


async def run_comparison(
    config: EvaluationConfig,
    generation_model: Model,
    judge_model: Model,
    telemetry: EvaluationTelemetry | None = None,
    redactor: CredentialRedactor | None = None,
) -> Path:
    snapshot = load_dataset(config.dataset_path)
    prompts = {"baseline": INSTRUCTIONS, "variant": INSTRUCTIONS + "\n" + PROMPT_DELTA}
    active = telemetry or EvaluationTelemetry()
    store = ArtifactStore(config.output_dir, redactor or CredentialRedactor())
    store.write_json("manifest.json", frozen_manifest(config, snapshot, prompts))
    store.write_text("dataset.json", snapshot.source_text)
    budget = CallBudget(
        on_reserve=lambda record: store.write_json(
            f"calls/{record['number']:05}.json", record
        )
    )
    with active.span(
        "Extraction evaluation comparison", experiment_id=config.output_dir.name
    ):
        for variant, prompt in prompts.items():
            await run_variant(
                config,
                snapshot,
                store,
                budget,
                generation_model,
                judge_model,
                prompt,
                variant,
                active,
            )
    store.write_json(
        "completion.json",
        {
            "completed_at": datetime.now(UTC).isoformat(),
            "reserved_calls": budget.used,
            "telemetry_flush_succeeded": active.flush(),
            "trace_ingestion_verified": False,
            "artifact_sha256": {
                str(path.relative_to(store.path)): file_checksum(path)
                for path in sorted(store.path.rglob("*.json"))
            },
        },
    )
    return store.path
