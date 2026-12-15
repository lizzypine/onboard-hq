"""Independent-review regressions at native instrumentation and export boundaries."""

import asyncio
import json
import logging

import logfire
import pytest
from logfire.testing import TestExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from pydantic import ValidationError
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.models.test import TestModel

from app.assistant_agent import build_question_planner
from app.telemetry import configure_telemetry


@pytest.mark.parametrize("kind", ["validation", "json_exception"])
def test_native_exceptions_do_not_export_raw_payloads(
    offline_telemetry, monkeypatch, kind
):
    credential = "opaque-exception-key-9941"
    monkeypatch.setenv("LLM_API_TOKEN", credential)
    assert configure_telemetry()
    failure = (
        ValidationError.from_exception_data(
            "upstream",
            [
                {
                    "type": "string_type",
                    "loc": ("field_a",),
                    "input": {"unapproved_upstream_payload": 918273},
                }
            ],
        )
        if kind == "validation"
        else RuntimeError(
            json.dumps(
                {credential: 918273, "unapproved_upstream_payload": "opaque-value"}
            )
        )
    )

    class FailingModel(TestModel):
        async def request(self, messages, model_settings, model_request_parameters):
            raise failure

    with pytest.raises(type(failure)):
        asyncio.run(
            build_question_planner(FailingModel()).run("Synthetic planner request")
        )
    spans = offline_telemetry.exported_spans_as_dict()
    assert spans
    serialized = json.dumps(spans)
    assert "unapproved_upstream_payload" not in serialized
    assert "exception.logfire.data" not in serialized
    assert credential not in serialized
    assert type(failure).__name__ in serialized


@pytest.mark.parametrize(
    "endpoint",
    [
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
        "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
    ],
)
def test_ambient_exporters_cannot_add_a_destination(
    offline_telemetry, monkeypatch, endpoint
):
    foreign = []

    def exporter(cls, *args, **kwargs):
        result = TestExporter()
        foreign.append(result)
        return result

    # Replace only the actual network-export constructor, including SDK aliases.
    monkeypatch.setattr(OTLPSpanExporter, "__new__", staticmethod(exporter))
    monkeypatch.setenv(endpoint, "https://unapproved.example.invalid/v1/traces")
    assert configure_telemetry() is False
    assert foreign == []
    assert offline_telemetry.exported_spans_as_dict() == []


def test_multiple_write_tokens_are_refused(offline_telemetry, monkeypatch):
    monkeypatch.setenv("LOGFIRE_TOKEN", "synthetic-project-one,synthetic-project-two")
    assert configure_telemetry() is False
    asyncio.run(build_question_planner(TestModel()).run("Synthetic question"))
    assert offline_telemetry.exported_spans_as_dict() == []


def test_effective_credentials_are_redacted(offline_telemetry, monkeypatch):
    monkeypatch.setenv("LLM_API_TOKEN", "  opaque-normalized-value-4433  ")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user@localhost/test?password=opaque-query-value-8822",
    )
    assert configure_telemetry()
    with logfire.span(
        "Synthetic effective values",
        output={
            "first": "opaque-normalized-value-4433",
            "second": "opaque-query-value-8822",
        },
    ):
        pass
    serialized = json.dumps(offline_telemetry.exported_spans_as_dict())
    assert "opaque-normalized-value-4433" not in serialized
    assert "opaque-query-value-8822" not in serialized


@pytest.mark.parametrize(
    "credential", ["opaque-json-key-value-7766", "opaque-secret-key-value-7766"]
)
def test_configured_token_cannot_survive_as_a_native_output_key(
    offline_telemetry, monkeypatch, credential
):
    monkeypatch.setenv("LLM_API_TOKEN", credential)
    assert configure_telemetry()
    model = TestModel(
        custom_output_args={
            "scope": "invalid_scope",
            "responsibility_requested": False,
            credential: "synthetic output value",
        }
    )
    with pytest.raises(UnexpectedModelBehavior):
        asyncio.run(build_question_planner(model).run("Synthetic output-key test"))
    spans = offline_telemetry.exported_spans_as_dict()
    assert spans
    serialized = json.dumps(spans)
    assert credential not in serialized
    assert "invalid_scope" in serialized


def test_checked_local_project_overrides_ambient_data_directory(
    offline_telemetry, monkeypatch, tmp_path
):
    from app import telemetry_export

    local = tmp_path / ".logfire"
    local.mkdir()
    file = local / "logfire_credentials.json"
    file.write_text(
        json.dumps(
            {
                "project_url": "https://logfire-us.pydantic.dev/elizabethpine4/onboard-hq",
                "token": "synthetic-local-write-key",
            }
        )
    )
    file.chmod(0o600)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LOGFIRE_TOKEN")
    monkeypatch.setenv("LOGFIRE_DATA_DIR", str(tmp_path / "unapproved-project"))
    constructed = []
    original = telemetry_export.OTLPSpanExporter

    def inspect(**kwargs):
        constructed.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(telemetry_export, "OTLPSpanExporter", inspect)
    assert configure_telemetry()
    assert len(constructed) == 1
    assert constructed[0]["endpoint"] == "https://logfire-us.pydantic.dev/v1/traces"
    assert constructed[0]["headers"] == {"Authorization": "synthetic-local-write-key"}


def test_export_transport_errors_do_not_copy_response_bodies_to_logs(caplog):
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace.export import SpanExportResult

    from app.telemetry_export import RedactingExporter
    from app.telemetry_scrubbing import CredentialRedactor

    class TransportFailure(TestExporter):
        def export(self, spans):
            logging.getLogger(
                "opentelemetry.exporter.otlp.proto.http.trace_exporter"
            ).error("Failed export response: %s", "unapproved-transport-body-content")
            return SpanExportResult.FAILURE

    exporter = RedactingExporter(TransportFailure(), CredentialRedactor())
    assert (
        exporter.export([ReadableSpan("Synthetic export")]) == SpanExportResult.FAILURE
    )
    assert "unapproved-transport-body-content" not in caplog.text
    assert "telemetry export unavailable" in caplog.text


def test_malformed_model_json_remains_inspectable_with_credentials_redacted(
    offline_telemetry, monkeypatch
):
    from pydantic_ai.messages import ToolCallPart

    credential = "opaque-broken-key-value-4567"
    monkeypatch.setenv("LLM_API_TOKEN", credential)
    assert configure_telemetry()

    class BrokenJSONModel(TestModel):
        def _request(self, messages, model_settings, model_request_parameters):
            response = super()._request(
                messages, model_settings, model_request_parameters
            )
            part = response.parts[0]
            assert isinstance(part, ToolCallPart)
            part.args = (
                '{"scope":"licensing", "'
                + credential
                + '":"synthetic malformed response", '
            )
            return response

    with pytest.raises(UnexpectedModelBehavior):
        asyncio.run(
            build_question_planner(BrokenJSONModel()).run("Synthetic broken JSON")
        )
    serialized = json.dumps(offline_telemetry.exported_spans_as_dict())
    assert "synthetic malformed response" in serialized
    assert credential not in serialized
