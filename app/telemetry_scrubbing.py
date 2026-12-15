"""Credential-value redaction and exception boundaries for Ask AI telemetry."""

import os
from collections.abc import Callable
from urllib.parse import unquote, urlsplit

from logfire.types import StringValue

SECRET_NAMES = (
    "LLM_API_TOKEN",
    "LOGFIRE_TOKEN",
    "LOGFIRE_API_KEY",
    "LOGFIRE_MCP_TOKEN",
    "DEMO_PASSWORD",
    "TURNSTILE_SECRET_KEY",
    "DATABASE_URL",
    "DATABASE_URL_UNPOOLED",
)


def credential_scrubber() -> Callable[[StringValue], str]:
    """Snapshot known credentials without adding their values to telemetry."""
    secrets = {os.environ[name] for name in SECRET_NAMES if os.environ.get(name)}
    for name in ("DATABASE_URL", "DATABASE_URL_UNPOOLED"):
        try:
            password = urlsplit(os.environ.get(name, "")).password
        except ValueError:
            continue
        if password:
            secrets.update((password, unquote(password)))
    ordered = sorted(secrets, key=len, reverse=True)

    def scrub(item: StringValue) -> str:
        if any(
            key in {"exception.message", "exception.stacktrace", "otel_status_message"}
            for key in item.path
        ):
            return "[details excluded]"
        value = item.value
        for secret in ordered:
            value = value.replace(secret, "[REDACTED]")
        return value

    return scrub
