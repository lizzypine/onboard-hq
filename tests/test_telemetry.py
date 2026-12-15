"""Telemetry is opt-in, offline in tests, and excludes configured credentials."""

import asyncio
import json

import logfire
import pytest
from pydantic_ai.models.test import TestModel


def test_disabled_telemetry_emits_no_agent_spans(offline_telemetry, monkeypatch):
    from app.qa_agent import build_qa_agent
    from app.telemetry import configure_telemetry

    monkeypatch.setenv("LOGFIRE_ENABLED", "false")
    assert configure_telemetry() is False
    asyncio.run(build_qa_agent(TestModel()).run("Synthetic question"))
    assert offline_telemetry.exported_spans_as_dict() == []


def test_missing_credential_leaves_app_usable(monkeypatch, tmp_path):
    from app.telemetry import ask_ai_instrumentation, configure_telemetry

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOGFIRE_ENABLED", "true")
    monkeypatch.delenv("LOGFIRE_TOKEN", raising=False)
    assert configure_telemetry() is False
    assert ask_ai_instrumentation() is False


def test_configuration_failure_is_not_an_application_failure(monkeypatch):
    from app.telemetry import ask_ai_instrumentation, configure_telemetry

    def unavailable(**kwargs):
        raise RuntimeError("must not appear in ordinary logs")

    monkeypatch.setenv("LOGFIRE_ENABLED", "true")
    monkeypatch.setenv("LOGFIRE_TOKEN", "synthetic-export-credential")
    monkeypatch.setattr(logfire, "configure", unavailable)
    assert configure_telemetry() is False
    assert ask_ai_instrumentation() is False


def test_configured_credentials_are_scrubbed_everywhere(offline_telemetry, monkeypatch):
    from app.telemetry import configure_telemetry

    values = {
        "LLM_API_TOKEN": "opaque-model-credential-1234",
        "DEMO_PASSWORD": "opaque-login-credential-5678",
        "TURNSTILE_SECRET_KEY": "opaque-challenge-credential-9012",
        "DATABASE_URL": "postgresql://user:opaque-database-credential-3456@localhost/test",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    assert configure_telemetry() is True
    text = " | ".join([*values.values(), "opaque-database-credential-3456"])
    with (
        pytest.raises(RuntimeError),
        logfire.span("Synthetic response", output={"text": text}),
    ):
        raise RuntimeError(text)
    spans = offline_telemetry.exported_spans_as_dict(include_resources=True)
    serialized = json.dumps(spans)
    assert len(spans) == 1
    assert "onboard-hq" in serialized
    for value in [*values.values(), "opaque-database-credential-3456"]:
        assert value not in serialized
    assert "[REDACTED]" in serialized
    assert "RuntimeError" in serialized
    assert "Traceback" not in serialized


def test_shutdown_failure_is_bounded_and_does_not_escape(
    offline_telemetry, monkeypatch
):
    from app.telemetry import configure_telemetry, shutdown_telemetry

    assert configure_telemetry() is True

    def unavailable(timeout_millis, flush):
        assert timeout_millis <= 2000
        raise RuntimeError("synthetic exporter failure")

    monkeypatch.setattr(logfire, "shutdown", unavailable)
    shutdown_telemetry()


def test_request_flush_failure_does_not_escape(offline_telemetry, monkeypatch):
    from app.telemetry import configure_telemetry, flush_telemetry

    assert configure_telemetry()

    def unavailable(timeout_millis):
        assert timeout_millis <= 1000
        raise RuntimeError("synthetic flush failure")

    monkeypatch.setattr(logfire, "force_flush", unavailable)
    flush_telemetry()


def test_domain_vocabulary_survives_scrubbing_but_credentials_do_not(offline_telemetry):
    from app.telemetry import configure_telemetry

    assert configure_telemetry()
    with logfire.span(
        "Synthetic domain evidence",
        evidence={
            "name": "Credentialing",
            "quote": "Credentialing follows official authority.",
            "authority": "Synthetic public board",
            "credentials": "unknown-sensitive-credential-value",
            "authorization": "Bearer unknown-sensitive-auth-value",
        },
    ):
        pass
    serialized = json.dumps(offline_telemetry.exported_spans_as_dict())
    assert "Credentialing follows official authority." in serialized
    assert "Synthetic public board" in serialized
    assert "unknown-sensitive-credential-value" not in serialized
    assert "unknown-sensitive-auth-value" not in serialized
