"""Offline export boundary for exercising the real telemetry configuration."""

import logfire
import pytest
from logfire.testing import SimpleSpanProcessor, TestExporter


@pytest.fixture
def offline_telemetry(monkeypatch):
    exporter = TestExporter()
    configure = logfire.configure

    def offline(**kwargs):
        kwargs["send_to_logfire"] = False
        kwargs["additional_span_processors"] = [SimpleSpanProcessor(exporter)]
        return configure(**kwargs)

    monkeypatch.setenv("LOGFIRE_ENABLED", "true")
    monkeypatch.setenv("LOGFIRE_TOKEN", "synthetic-export-credential")
    monkeypatch.setattr(logfire, "configure", offline)
    yield exporter
    from app.telemetry import shutdown_telemetry

    shutdown_telemetry()
