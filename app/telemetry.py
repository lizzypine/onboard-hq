"""Opt-in Logfire lifecycle and settings for the three Ask AI agents only."""

import json
import logging
import os
import stat
from contextlib import suppress
from pathlib import Path
from typing import Literal

import logfire
from pydantic_ai.models.instrumented import InstrumentationSettings

from app.telemetry_export import make_export_processor
from app.telemetry_scrubbing import (
    CredentialRedactor,
    allow_domain_terms,
    omit_exception_payload,
)

logger = logging.getLogger(__name__)
_enabled = False
PROJECT_URL = "https://logfire-us.pydantic.dev/elizabethpine4/onboard-hq"
EXPORT_ENDPOINT_NAMES = (
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
    "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
)


def _write_token(credentials: Path) -> str | None:
    value = os.environ.get("LOGFIRE_TOKEN", "").strip()
    if not value:
        if credentials.parent.is_symlink() or credentials.is_symlink():
            return None
        try:
            info = credentials.stat()
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
            ):
                return None
            data = json.loads(credentials.read_text())
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or data.get("project_url") != PROJECT_URL:
            return None
        token = data.get("token")
        if not isinstance(token, str):
            return None
        value = token.strip()
    if not value or "," in value or any(char.isspace() for char in value):
        return None
    return value


def telemetry_enabled() -> bool:
    return (
        _enabled and os.environ.get("LOGFIRE_ENABLED", "").strip().casefold() == "true"
    )


def configure_telemetry() -> bool:
    """Fail open without exporting when explicitly disabled or unconfigured."""
    global _enabled
    _enabled = False
    if os.environ.get("LOGFIRE_ENABLED", "").strip().casefold() != "true":
        return False
    if any(os.environ.get(name, "").strip() for name in EXPORT_ENDPOINT_NAMES):
        logger.warning("Ask AI telemetry is disabled: unapproved export configuration.")
        return False
    credentials = Path(".logfire/logfire_credentials.json")
    token = _write_token(credentials)
    if token is None:
        logger.warning(
            "Ask AI telemetry is disabled: credential unavailable or ambiguous."
        )
        return False
    processor = None
    with suppress(Exception):
        redactor = CredentialRedactor((token,))
        processor = make_export_processor(token, redactor)
        logfire.configure(
            service_name="onboard-hq",
            token=token,
            api_key="",
            data_dir=credentials.parent.resolve(),
            fleet=False,
            environment=os.environ.get("APP_ENV", "development").strip().casefold(),
            send_to_logfire=False,
            additional_span_processors=[processor],
            console=False,
            metrics=False,
            inspect_arguments=False,
            add_baggage_to_attributes=False,
            distributed_tracing=False,
            scrubbing=logfire.ScrubbingOptions(
                transform_string=redactor.sdk_string,
                callback=allow_domain_terms,
            ),
            advanced=logfire.AdvancedOptions(
                base_url="https://logfire-us.pydantic.dev",
                pending_spans=False,
                emit_configuration_span=False,
                exception_callback=omit_exception_payload,
            ),
        )
        _enabled = True
        return True
    if processor is not None:
        with suppress(Exception):
            processor.shutdown()
    logger.warning("Ask AI telemetry is disabled: configuration unavailable.")
    return False


def ask_ai_instrumentation() -> InstrumentationSettings | Literal[False]:
    if not telemetry_enabled():
        return False
    return InstrumentationSettings(include_content=True, include_binary_content=False)


def shutdown_telemetry() -> None:
    global _enabled
    active, _enabled = _enabled, False
    if active:
        with suppress(Exception):
            logfire.shutdown(timeout_millis=1500, flush=True)


def flush_telemetry() -> None:
    """Export before Cloud Run can throttle CPU after the response finishes."""
    if telemetry_enabled():
        with suppress(Exception):
            logfire.force_flush(timeout_millis=1000)
