"""Explicit evaluation-only tracing through the existing fixed redacted exporter."""

import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock

import logfire
from opentelemetry.sdk.trace.export import SpanExportResult
from opentelemetry.trace import get_current_span
from pydantic_ai.models.instrumented import InstrumentationSettings

from app.telemetry import EXPORT_ENDPOINT_NAMES, _write_token
from app.telemetry_export import make_export_processor
from app.telemetry_scrubbing import (
    CredentialRedactor,
    allow_domain_terms,
    omit_exception_payload,
)


@dataclass
class ExportStatus:
    successful_batches: int = 0
    failed_batches: int = 0
    lock: Lock = field(default_factory=Lock)

    def observe(self, result: SpanExportResult) -> None:
        with self.lock:
            if result == SpanExportResult.SUCCESS:
                self.successful_batches += 1
            else:
                self.failed_batches += 1


@dataclass
class EvaluationTelemetry:
    enabled: bool = False
    status: ExportStatus = field(default_factory=ExportStatus)
    queue_flushed: bool = False

    @property
    def instrumentation(self):
        return (
            InstrumentationSettings(include_content=True, include_binary_content=False)
            if self.enabled
            else False
        )

    @contextmanager
    def span(self, name: str, **attributes):
        if not self.enabled:
            yield None
            return
        with logfire.span(name, **attributes):
            context = get_current_span().get_span_context()
            yield {
                "trace_id": format(context.trace_id, "032x"),
                "span_id": format(context.span_id, "016x"),
            }

    def flush(self) -> bool:
        self.queue_flushed = (
            bool(logfire.force_flush(timeout_millis=10000)) if self.enabled else False
        )
        return (
            self.queue_flushed
            and self.status.successful_batches > 0
            and self.status.failed_batches == 0
        )

    def export_summary(self) -> dict[str, int | bool]:
        return {
            "queue_flushed": self.queue_flushed,
            "successful_batches": self.status.successful_batches,
            "failed_batches": self.status.failed_batches,
        }


def configure_evaluation_telemetry(
    credentials: Path,
) -> tuple[EvaluationTelemetry, CredentialRedactor]:
    if any(os.environ.get(name, "").strip() for name in EXPORT_ENDPOINT_NAMES):
        raise ValueError("Evaluation telemetry rejects alternate export endpoints.")
    token = _write_token(credentials)
    if token is None:
        raise ValueError("Private evaluation Logfire credentials are unavailable.")
    redactor = CredentialRedactor((token,))
    status = ExportStatus()
    processor = make_export_processor(token, redactor, observer=status.observe)
    logfire.configure(
        service_name="onboard-hq-evaluations",
        token=token,
        api_key="",
        data_dir=credentials.parent.resolve(),
        fleet=False,
        environment="evaluation",
        send_to_logfire=False,
        additional_span_processors=[processor],
        console=False,
        metrics=False,
        inspect_arguments=False,
        add_baggage_to_attributes=False,
        distributed_tracing=False,
        scrubbing=logfire.ScrubbingOptions(
            transform_string=redactor.sdk_string, callback=allow_domain_terms
        ),
        advanced=logfire.AdvancedOptions(
            base_url="https://logfire-us.pydantic.dev",
            pending_spans=False,
            emit_configuration_span=False,
            exception_callback=omit_exception_payload,
        ),
    )
    return EvaluationTelemetry(True, status), redactor
