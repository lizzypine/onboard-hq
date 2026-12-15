"""Offline export boundary for exercising the real telemetry configuration."""

from contextlib import asynccontextmanager

import pytest
from logfire.testing import SimpleSpanProcessor, TestExporter
from pydantic_ai.models.test import TestModel


class ReportedUsageModel(TestModel):
    """Simulate a provider reporting usage for its streamed structured response."""

    @asynccontextmanager
    async def request_stream(
        self, messages, model_settings, model_request_parameters, run_context=None
    ):
        async with super().request_stream(
            messages, model_settings, model_request_parameters, run_context
        ) as response:
            # Plain TestModel estimates no output tokens for streamed tool arguments.
            response.usage.output_tokens = 17
            yield response


@pytest.fixture
def offline_telemetry(monkeypatch):
    exporter = TestExporter()
    from app import telemetry_export

    def offline(**kwargs):
        return exporter

    def immediate(wrapped, **kwargs):
        return SimpleSpanProcessor(wrapped)

    monkeypatch.setenv("LOGFIRE_ENABLED", "true")
    monkeypatch.setenv("LOGFIRE_TOKEN", "synthetic-export-credential")
    monkeypatch.setattr(telemetry_export, "OTLPSpanExporter", offline)
    monkeypatch.setattr(telemetry_export, "BatchSpanProcessor", immediate)
    yield exporter
    from app.telemetry import shutdown_telemetry

    shutdown_telemetry()
