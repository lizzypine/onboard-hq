"""Run actual Pydantic Evals with guarded synthetic models and no persistence."""

import asyncio
import json
from pathlib import Path

import psycopg
import pytest
from pydantic_ai.models.test import TestModel

ROOT = Path(__file__).resolve().parents[1]
SCORE = {"value": 2, "reason": "Synthetic engineering fixture, not a quality result."}
JUDGMENT = {
    name: SCORE for name in ("correctness", "completeness", "evidence", "outcome")
} | {"hard_failure": False, "hard_failure_reason": ""}


def config_for(path):
    from evals.runner import EvaluationConfig

    return EvaluationConfig(
        dataset_path=ROOT / "evals/extraction.json",
        output_dir=path,
        model_name="test",
        settings={"max_tokens": 2048},
    )


def no_database(*args, **kwargs):
    raise AssertionError("Evaluation must not access a database.")


def test_comparison_retains_both_runs_with_one_changed_factor(tmp_path, monkeypatch):
    from evals.runner import run_comparison

    monkeypatch.setattr(psycopg, "connect", no_database)
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", no_database)
    output = tmp_path / "experiment"
    asyncio.run(
        run_comparison(
            config_for(output),
            TestModel(custom_output_args={"suggestions": [], "ambiguities": []}),
            TestModel(custom_output_args=JUDGMENT),
        )
    )
    frozen = json.loads((output / "manifest.json").read_text())
    completion = json.loads((output / "completion.json").read_text())
    assert frozen["changed_factor"] == "extraction_instructions"
    assert frozen["prompts"]["baseline"] != frozen["prompts"]["variant"]
    assert (output / "dataset.json").read_bytes() == (
        ROOT / "evals/extraction.json"
    ).read_bytes()
    assert completion["reserved_calls"] == 60
    assert len(list((output / "calls").glob("*.json"))) == 60
    for variant in ("baseline", "variant"):
        records = list((output / variant).glob("*.json"))
        assert len(records) == 15
        record = json.loads(records[0].read_text())
        assert record["status"] in {"passed", "failed"}
        assert record["generation"]["usage"]["requests"] == 1
        assert "expected_suggestions" not in json.dumps(
            record["generation"]["messages"]
        )
        assert record["judge"]["usage"]["requests"] == 1
    assert output.stat().st_mode & 0o077 == 0
    assert (output / "manifest.json").stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        asyncio.run(run_comparison(config_for(output), TestModel(), TestModel()))


def test_generation_failure_skips_judge_and_redacts_native_error(tmp_path):
    from evals.runner import run_comparison

    class BrokenModel(TestModel):
        def _request(self, *args, **kwargs):
            raise ValueError("private-token-canary native error body")

    output = tmp_path / "failed-experiment"
    asyncio.run(
        run_comparison(
            config_for(output), BrokenModel(), TestModel(custom_output_args=JUDGMENT)
        )
    )
    completion = json.loads((output / "completion.json").read_text())
    assert completion["reserved_calls"] == 30
    for path in output.rglob("*.json"):
        assert "private-token-canary" not in path.read_text()
    record = json.loads(next((output / "baseline").glob("*.json")).read_text())
    assert record["status"] == "execution_failed"
    assert record["judge"] is None


def test_budget_never_reserves_more_than_sixty():
    from evals.runner import CallBudget, CallBudgetExceeded

    budget = CallBudget(60)
    for _ in range(60):
        budget.reserve("generation")
    with pytest.raises(CallBudgetExceeded):
        budget.reserve("judge")
    assert budget.used == 60
    with pytest.raises(ValueError):
        CallBudget(61)


def test_store_redacts_credentials_and_refuses_overwrite(tmp_path):
    from app.telemetry_scrubbing import CredentialRedactor
    from evals.artifacts import ArtifactStore

    store = ArtifactStore(
        tmp_path / "records", CredentialRedactor(("synthetic-secret-token",))
    )
    store.write_json("response.json", {"model_output": "synthetic-secret-token"})
    assert "synthetic-secret-token" not in (store.path / "response.json").read_text()
    with pytest.raises(FileExistsError):
        store.write_json("response.json", {})
    with pytest.raises(ValueError):
        store.write_json("../outside.json", {})


def test_invalid_judge_output_is_execution_failure_without_retries(tmp_path):
    from evals.runner import run_comparison

    requests = []

    class InvalidJudge(TestModel):
        def _request(self, *args, **kwargs):
            requests.append(1)
            return super()._request(*args, **kwargs)

    output = tmp_path / "invalid-judge"
    invalid = JUDGMENT | {"correctness": {"value": 99, "reason": "Invalid score."}}
    asyncio.run(
        run_comparison(
            config_for(output),
            TestModel(custom_output_args={"suggestions": [], "ambiguities": []}),
            InvalidJudge(custom_output_args=invalid),
        )
    )
    assert len(requests) == 30
    record = json.loads(next((output / "baseline").glob("*.json")).read_text())
    assert record["generation"]["status"] == "completed"
    assert record["status"] == "execution_failed"
    assert record["judge"]["error_category"] == "invalid_model_output"
    assert '"value": 99' in json.dumps(record["judge"]["messages"])


def test_invalid_extraction_retains_the_actual_model_response():
    from pydantic_ai import Agent

    from app.agent import ExtractionResult
    from evals.budget import CallBudget
    from evals.dataset import load_cases
    from evals.execution import generate_case

    case = load_cases(ROOT / "evals/extraction.json")[0]
    invalid = {
        "suggestions": [
            {
                "requirement": "Hawaii dental license",
                "proposed_status": "",
                "supporting_text": "Invalid fixture",
            }
        ]
    }
    result = asyncio.run(
        generate_case(
            case,
            Agent(
                TestModel(custom_output_args=invalid),
                output_type=ExtractionResult,
                retries=0,
            ),
            CallBudget(),
        )
    )
    assert result.status == "execution_failed"
    assert "Invalid fixture" in json.dumps(result.messages)


def test_call_intent_survives_aborted_generation(tmp_path):
    from pydantic_ai import Agent

    from app.agent import ExtractionResult
    from app.telemetry_scrubbing import CredentialRedactor
    from evals.artifacts import ArtifactStore
    from evals.budget import CallBudget
    from evals.dataset import load_cases
    from evals.execution import generate_case

    class Abort(BaseException):
        pass

    class InterruptedModel(TestModel):
        def _request(self, *args, **kwargs):
            raise Abort

    store = ArtifactStore(tmp_path / "partial", CredentialRedactor())
    budget = CallBudget(
        on_reserve=lambda record: store.write_json(
            f"calls/{record['number']:05}.json", record
        )
    )
    case = load_cases(ROOT / "evals/extraction.json")[0]
    with pytest.raises(Abort):
        asyncio.run(
            generate_case(
                case, Agent(InterruptedModel(), output_type=ExtractionResult), budget
            )
        )
    receipt = json.loads((store.path / "calls/00001.json").read_text())
    assert receipt["stage"] == "generation"
    assert receipt["case_id"] == case.id
    assert budget.used == 1


def test_slow_generation_is_cancelled_and_recorded_as_execution_failure(monkeypatch):
    from pydantic_ai import Agent

    from app.agent import ExtractionResult
    from evals import execution
    from evals.budget import CallBudget
    from evals.dataset import load_cases

    requests = []
    cancelled = []
    original_timeout = asyncio.timeout
    monkeypatch.setattr(asyncio, "timeout", lambda _: original_timeout(0.2))

    class SlowModel(TestModel):
        async def request(self, *args, **kwargs):
            requests.append(1)
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.append(1)

    case = load_cases(ROOT / "evals/extraction.json")[0]
    result = asyncio.run(
        execution.generate_case(
            case, Agent(SlowModel(), output_type=ExtractionResult), CallBudget()
        )
    )
    assert result.status == "execution_failed"
    assert result.error_category == "timeout"
    assert requests == [1] and cancelled == [1]
