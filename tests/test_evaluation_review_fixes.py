"""Regressions from the independent safety review; no live requests or exports."""

import asyncio
import json
from pathlib import Path

import logfire
import pytest
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from pydantic_ai.models.test import TestModel

from evals.dataset import load_dataset
from evals.runner import EvaluationConfig, run_comparison

ROOT = Path(__file__).resolve().parents[1]
SCORE = {"value": 2, "reason": "Synthetic fixture only."}
JUDGMENT = {
    name: SCORE for name in ("correctness", "completeness", "evidence", "outcome")
} | {"hard_failure": False, "hard_failure_reason": ""}


def config(path):
    return EvaluationConfig(
        dataset_path=ROOT / "evals/extraction.json", output_dir=path, model_name="test"
    )


@pytest.mark.parametrize("judge_value", [2, 99])
def test_provider_urls_never_enter_retained_or_exported_messages(
    tmp_path, offline_telemetry, judge_value
):
    from evals.telemetry import configure_evaluation_telemetry

    class CredentialURLModel(TestModel):
        def _request(self, *args, **kwargs):
            response = super()._request(*args, **kwargs)
            response.provider_url = "https://user:independent-gateway-password@example.invalid/v1?key=independent-query-secret"
            return response

    telemetry, redactor = configure_evaluation_telemetry(tmp_path / "credentials.json")
    output = tmp_path / "experiment"
    judgment = JUDGMENT | {
        "correctness": {"value": judge_value, "reason": "Synthetic fixture only."}
    }
    try:
        asyncio.run(
            run_comparison(
                config(output),
                CredentialURLModel(
                    custom_output_args={"suggestions": [], "ambiguities": []}
                ),
                CredentialURLModel(custom_output_args=judgment),
                telemetry,
                redactor,
            )
        )
        telemetry.flush()
        evidence = "\n".join(path.read_text() for path in output.rglob("*.json"))
        evidence += json.dumps(
            offline_telemetry.exported_spans_as_dict(parse_json_attributes=True),
            default=str,
        )
        assert "independent-gateway-password" not in evidence
        assert "independent-query-secret" not in evidence
    finally:
        logfire.shutdown()


@pytest.mark.parametrize(
    "url",
    [
        "https://user:password@example.invalid/v1",
        "https://example.invalid/v1?api_key=secret",
        "https://example.invalid/v1#secret",
    ],
)
def test_credential_bearing_gateway_is_rejected_before_setup(url):
    from evals.live_profile import validate_gateway_url

    with pytest.raises(ValueError):
        validate_gateway_url(url)


def test_live_profile_pins_content_model_and_primary_retention(tmp_path):
    from evals.live_profile import validate_live_scope

    snapshot = load_dataset(ROOT / "evals/extraction.json")
    primary = tmp_path / "primary"
    target = primary / ".superpowers/evaluations/approved"
    settings = {"max_tokens": 2048, "timeout": 60, "openai_reasoning_effort": "none"}
    assert (
        validate_live_scope(snapshot, "gpt-6-luna", settings, target, primary)
        == target.resolve()
    )
    for model, output in [
        ("another-model", target),
        ("gpt-6-luna", primary / "docs/run"),
        ("gpt-6-luna", primary / ".superpowers/worktrees/temporary/run"),
    ]:
        with pytest.raises(ValueError):
            validate_live_scope(snapshot, model, settings, output, primary)
    changed = snapshot.model_copy(update={"blocked_ids": []})
    with pytest.raises(ValueError):
        validate_live_scope(changed, "gpt-6-luna", settings, target, primary)
    changed_case = snapshot.cases[0].model_copy(deep=True)
    changed_case.request.provider.name = "Different synthetic input"
    changed = snapshot.model_copy(update={"cases": [changed_case, *snapshot.cases[1:]]})
    with pytest.raises(ValueError):
        validate_live_scope(changed, "gpt-6-luna", settings, target, primary)


@pytest.mark.parametrize("stage", ["generation", "judge"])
def test_complete_looking_length_termination_is_an_execution_failure(tmp_path, stage):
    class TruncatedModel(TestModel):
        def _request(self, *args, **kwargs):
            response = super()._request(*args, **kwargs)
            response.finish_reason = "length"
            return response

    output = tmp_path / stage
    generate = (
        TruncatedModel(custom_output_args={"suggestions": [], "ambiguities": []})
        if stage == "generation"
        else TestModel(custom_output_args={"suggestions": [], "ambiguities": []})
    )
    judge = (
        TruncatedModel(custom_output_args=JUDGMENT)
        if stage == "judge"
        else TestModel(custom_output_args=JUDGMENT)
    )
    asyncio.run(run_comparison(config(output), generate, judge))
    record = json.loads(next((output / "baseline").glob("*.json")).read_text())
    assert record["status"] == "execution_failed"
    assert record[stage]["error_category"] == "truncated_model_output"
    assert record[stage]["messages"]
    if stage == "generation":
        assert record["judge"] is None
        assert (
            json.loads((output / "completion.json").read_text())["reserved_calls"] == 30
        )


def test_interrupted_run_recovers_completed_grades_without_replay(tmp_path):
    from evals.report import build_report

    calls = []

    class SimulatedStop(BaseException):
        pass

    class InterruptedModel(TestModel):
        def _request(self, *args, **kwargs):
            calls.append(1)
            if len(calls) == 3:
                raise SimulatedStop
            return super()._request(*args, **kwargs)

    output = tmp_path / "partial"
    with pytest.raises((SimulatedStop, BaseExceptionGroup)):
        asyncio.run(
            run_comparison(
                config(output),
                InterruptedModel(
                    custom_output_args={"suggestions": [], "ambiguities": []}
                ),
                TestModel(custom_output_args=JUDGMENT),
            )
        )
    summary = build_report(output).variants["baseline"]
    assert summary.failed == 2
    assert summary.execution_failed == 1
    assert summary.not_run == 12
    assert len(calls) == 3


def test_one_evaluator_failure_only_fails_its_case_and_excludes_native_payload(
    tmp_path, monkeypatch, offline_telemetry
):
    from evals.evaluators import DeterministicEvaluator
    from evals.report import build_report
    from evals.telemetry import configure_evaluation_telemetry

    original = DeterministicEvaluator.evaluate

    def sometimes_broken(self, ctx):
        if ctx.inputs.id == "update-license-received":
            raise ValueError("native-framework-body-canary")
        return original(self, ctx)

    monkeypatch.setattr(DeterministicEvaluator, "evaluate", sometimes_broken)
    output = tmp_path / "one-error"
    telemetry, redactor = configure_evaluation_telemetry(tmp_path / "credentials.json")
    try:
        asyncio.run(
            run_comparison(
                config(output),
                TestModel(custom_output_args={"suggestions": [], "ambiguities": []}),
                TestModel(custom_output_args=JUDGMENT),
                telemetry,
                redactor,
            )
        )
        for summary in build_report(output).variants.values():
            assert summary.execution_failed == 1
            assert summary.passed + summary.failed == 14
        telemetry.flush()
        evidence = "\n".join(path.read_text() for path in output.rglob("*.json"))
        evidence += json.dumps(
            offline_telemetry.exported_spans_as_dict(parse_json_attributes=True),
            default=str,
        )
        assert "native-framework-body-canary" not in evidence
    finally:
        logfire.shutdown()


@pytest.mark.parametrize(
    "mode",
    [
        "partial",
        "empty_mapping",
        "partial_mapping",
        "duplicate_mapping",
        "no_responses",
    ],
)
def test_human_sheet_requires_finalized_nonempty_coverage(tmp_path, mode):
    from evals.human_review import compare_human_labels, prepare_human_review

    class BrokenModel(TestModel):
        def _request(self, *args, **kwargs):
            raise ValueError("Synthetic failure")

    output = tmp_path / "experiment"
    asyncio.run(
        run_comparison(
            config(output),
            BrokenModel()
            if mode == "no_responses"
            else TestModel(custom_output_args={"suggestions": [], "ambiguities": []}),
            TestModel(custom_output_args=JUDGMENT),
        )
    )
    if mode in {"partial", "no_responses"}:
        if mode == "partial":
            (output / "completion.json").unlink()
        with pytest.raises(ValueError):
            prepare_human_review(output)
    else:
        sheet = prepare_human_review(output)
        mapping = json.loads((sheet / "mapping.json").read_text())
        keys = list(mapping["responses"])
        if mode == "empty_mapping":
            mapping["responses"] = {}
        elif mode == "partial_mapping":
            del mapping["responses"][keys[0]]
        else:
            mapping["responses"][keys[1]] = mapping["responses"][keys[0]]
        (sheet / "mapping.json").write_text(json.dumps(mapping))
        with pytest.raises(ValueError):
            compare_human_labels(
                output, sheet / "scores.csv", "Synthetic human fixture"
            )


def test_underlying_export_failure_is_not_a_successful_flush(tmp_path, monkeypatch):
    from app import telemetry_export
    from evals.telemetry import configure_evaluation_telemetry

    class FailedExporter(SpanExporter):
        def export(self, spans):
            return SpanExportResult.FAILURE

        def shutdown(self):
            pass

    monkeypatch.setenv("LOGFIRE_TOKEN", "synthetic-export-token")
    monkeypatch.setattr(
        telemetry_export, "OTLPSpanExporter", lambda **kwargs: FailedExporter()
    )
    telemetry, _ = configure_evaluation_telemetry(tmp_path / "credentials.json")
    try:
        with telemetry.span("Synthetic failing export"):
            pass
        assert telemetry.flush() is False
    finally:
        logfire.shutdown()


def test_live_cli_reports_export_failure_without_another_generation(tmp_path, capsys):
    from evals.__main__ import completed_run_exit

    (tmp_path / "completion.json").write_text(
        json.dumps({"telemetry_flush_succeeded": False})
    )
    assert completed_run_exit(tmp_path) == 1
    assert "Do not repeat generation" in capsys.readouterr().out
