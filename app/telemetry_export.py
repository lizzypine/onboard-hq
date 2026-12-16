"""One fixed Logfire OTLP destination, after SDK scrubbing and final key redaction."""

import logging
from collections.abc import Callable, Sequence
from contextlib import suppress
from contextvars import ContextVar

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import Link, Status

from app.telemetry_scrubbing import CredentialRedactor

ENDPOINT = "https://logfire-us.pydantic.dev/v1/traces"
_exporting: ContextVar[bool] = ContextVar("ask_ai_exporting", default=False)


class _ExportLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if _exporting.get():
            record.msg = "Ask AI telemetry export unavailable."
            record.args = ()
            record.exc_info = record.exc_text = record.stack_info = None
        return True


class RedactingExporter(SpanExporter):
    """The final wire boundary must also sanitize JSON keys and SDK scrub notes."""

    def __init__(
        self,
        exporter: SpanExporter,
        redactor: CredentialRedactor,
        observer: Callable[[SpanExportResult], None] | None = None,
    ) -> None:
        self.exporter = exporter
        self.redactor = redactor
        self.observer = observer
        logger = logging.getLogger(
            "opentelemetry.exporter.otlp.proto.http.trace_exporter"
        )
        if not any(isinstance(item, _ExportLogFilter) for item in logger.filters):
            logger.addFilter(_ExportLogFilter())

    def _span(self, span: ReadableSpan) -> ReadableSpan:
        clean = self.redactor.sanitize
        attributes = {
            key: value
            for key, value in (span.attributes or {}).items()
            if not key.startswith("exception.") or key == "exception.type"
        }
        return ReadableSpan(
            name=self.redactor.text(span.name),
            context=span.context,
            parent=span.parent,
            resource=Resource(
                clean(span.resource.attributes), schema_url=span.resource.schema_url
            ),
            attributes=clean(attributes),
            events=[
                Event(
                    name=self.redactor.text(event.name),
                    attributes=clean(event.attributes or {}),
                    timestamp=event.timestamp,
                )
                for event in span.events
                if not event.name.startswith("exception")
            ],
            links=[
                Link(context=link.context, attributes=clean(link.attributes or {}))
                for link in span.links
            ],
            kind=span.kind,
            status=Status(span.status.status_code),
            start_time=span.start_time,
            end_time=span.end_time,
            instrumentation_scope=span.instrumentation_scope,
        )

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        token = _exporting.set(True)
        result = SpanExportResult.FAILURE
        try:
            with suppress(Exception):
                result = self.exporter.export([self._span(span) for span in spans])
            if self.observer is not None:
                with suppress(Exception):
                    self.observer(result)
            return result
        finally:
            _exporting.reset(token)

    def shutdown(self) -> None:
        with suppress(Exception):
            self.exporter.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        with suppress(Exception):
            return self.exporter.force_flush(timeout_millis)
        return False


def make_export_processor(
    token: str,
    redactor: CredentialRedactor,
    *,
    observer: Callable[[SpanExportResult], None] | None = None,
) -> BatchSpanProcessor:
    exporter = OTLPSpanExporter(
        endpoint=ENDPOINT, headers={"Authorization": token}, timeout=1
    )
    return BatchSpanProcessor(
        RedactingExporter(exporter, redactor, observer),
        max_queue_size=128,
        max_export_batch_size=16,
        schedule_delay_millis=500,
        export_timeout_millis=1000,
    )
