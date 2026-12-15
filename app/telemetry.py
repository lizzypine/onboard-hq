"""Opt-in Logfire lifecycle and settings for the three Ask AI agents only."""

import logging
import os
from contextlib import suppress
from pathlib import Path
from typing import Literal

import logfire
from pydantic_ai.models.instrumented import InstrumentationSettings

from app.telemetry_scrubbing import credential_scrubber

logger = logging.getLogger(__name__)
_enabled = False


def telemetry_enabled() -> bool:
    return _enabled and os.environ.get("LOGFIRE_ENABLED", "").strip().casefold() == "true"


def configure_telemetry() -> bool:
    """Fail open without exporting when explicitly disabled or unconfigured."""
    global _enabled
    _enabled = False
    if os.environ.get("LOGFIRE_ENABLED", "").strip().casefold() != "true":
        return False
    credentials = Path(".logfire/logfire_credentials.json")
    local = (
        not credentials.parent.is_symlink()
        and not credentials.is_symlink()
        and credentials.is_file()
    )
    if not os.environ.get("LOGFIRE_TOKEN", "").strip() and not local:
        logger.warning("Ask AI telemetry is disabled: credential unavailable.")
        return False
    with suppress(Exception):
        logfire.configure(
            service_name="onboard-hq",
            environment=os.environ.get("APP_ENV", "development").strip().casefold(),
            send_to_logfire="if-token-present",
            console=False,
            metrics=False,
            inspect_arguments=False,
            add_baggage_to_attributes=False,
            distributed_tracing=False,
            scrubbing=logfire.ScrubbingOptions(transform_string=credential_scrubber()),
            advanced=logfire.AdvancedOptions(
                base_url="https://logfire-us.pydantic.dev",
                pending_spans=False,
                emit_configuration_span=False,
            ),
        )
        _enabled = True
        return True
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
