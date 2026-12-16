"""Evaluation exports retain synthetic content while excluding secrets/errors."""

import json
from pathlib import Path

import logfire
import pytest


def test_explicit_evaluation_telemetry_uses_redacted_in_memory_sink(
    offline_telemetry, tmp_path, monkeypatch
):
    from evals.telemetry import configure_evaluation_telemetry

    monkeypatch.setenv("LLM_API_TOKEN", "synthetic-model-secret")
    telemetry, _ = configure_evaluation_telemetry(tmp_path / "credentials.json")
    try:
        with telemetry.span(
            "Synthetic evaluation preflight",
            experiment_id="offline-test",
            secret="synthetic-model-secret",
        ) as trace:
            logfire.info(
                "Synthetic evidence {evidence}",
                evidence="Hawaii dental license received.",
            )
        assert trace and len(trace["trace_id"]) == 32
        telemetry.flush()
        spans = json.dumps(
            offline_telemetry.exported_spans_as_dict(parse_json_attributes=True),
            default=str,
        )
        assert "Hawaii dental license received." in spans
        assert "synthetic-model-secret" not in spans
        assert "synthetic-export-credential" not in spans
    finally:
        logfire.shutdown()


def test_alternate_telemetry_destination_fails_before_any_export(monkeypatch):
    from evals.telemetry import configure_evaluation_telemetry

    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://example.invalid")
    with pytest.raises(ValueError, match="alternate"):
        configure_evaluation_telemetry(Path("unused"))


def test_missing_credentials_cannot_silently_run_without_traces(tmp_path, monkeypatch):
    from evals.telemetry import configure_evaluation_telemetry

    monkeypatch.delenv("LOGFIRE_TOKEN", raising=False)
    with pytest.raises(ValueError, match="credentials"):
        configure_evaluation_telemetry(tmp_path / "missing.json")


def test_native_model_exception_body_is_excluded(offline_telemetry, tmp_path):
    import asyncio

    from pydantic_ai import Agent
    from pydantic_ai.capabilities import Instrumentation
    from pydantic_ai.models.test import TestModel

    from app.agent import ExtractionResult
    from evals.budget import CallBudget
    from evals.dataset import load_cases
    from evals.execution import generate_case
    from evals.telemetry import configure_evaluation_telemetry

    class BrokenModel(TestModel):
        def _request(self, *args, **kwargs):
            raise ValueError("native-payload-must-not-export")

    telemetry, _ = configure_evaluation_telemetry(tmp_path / "credentials.json")
    try:
        agent = Agent(
            BrokenModel(),
            output_type=ExtractionResult,
            retries=0,
            capabilities=[Instrumentation(telemetry.instrumentation)],
        )
        case = load_cases(
            Path(__file__).resolve().parents[1] / "evals/extraction.json"
        )[0]
        generated = asyncio.run(generate_case(case, agent, CallBudget()))
        assert generated.status == "execution_failed"
        telemetry.flush()
        spans = json.dumps(
            offline_telemetry.exported_spans_as_dict(parse_json_attributes=True),
            default=str,
        )
        assert "native-payload-must-not-export" not in spans
    finally:
        logfire.shutdown()
