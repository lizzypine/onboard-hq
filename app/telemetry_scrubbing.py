"""Credential-value redaction and exception boundaries for Ask AI telemetry."""

import json
import os
import re
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import unquote, urlsplit

from logfire import ScrubMatch
from logfire.types import ExceptionCallbackHelper, StringValue
from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict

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
DOMAIN_WORD = re.compile(
    r"\b(?:credentialing|authority|authoritative)\b", re.IGNORECASE
)


def omit_exception_payload(helper: ExceptionCallbackHelper) -> None:
    """Native SDK exceptions may carry original upstream inputs, not just text."""
    helper.span.set_attribute("error.type", type(helper.exception).__name__)
    helper.no_record_exception()


def allow_domain_terms(match: ScrubMatch) -> object | None:
    """Permit exact domain words, preserving every other SDK scrubbing match."""
    if not isinstance(match.value, str):
        return None
    found = match.pattern_match
    if found.group(0).casefold() not in {"credential", "auth"}:
        return None
    if found.string == match.value and DOMAIN_WORD.match(found.string, found.start()):
        return match.value
    # This prompt field is the public source publisher, not authentication data.
    if match.path[-1:] == ("authority",) and found.string == "authority":
        return match.value
    return None


def _known_secrets(extra: Sequence[str]) -> list[str]:
    secrets = {os.environ[name] for name in SECRET_NAMES if os.environ.get(name)}
    secrets.update(extra)
    secrets.update(value.strip() for value in tuple(secrets))
    for name in ("DATABASE_URL", "DATABASE_URL_UNPOOLED"):
        value = os.environ.get(name, "").strip()
        try:
            password = urlsplit(value).password
            effective = conninfo_to_dict(value).get("password") if value else None
        except ValueError:
            continue
        except ProgrammingError:
            continue
        if password:
            secrets.update((password, unquote(password)))
        if isinstance(effective, str) and effective:
            secrets.add(effective)
    variants = {value for value in secrets if value}
    for value in tuple(variants):
        variants.update(
            (json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1])
        )
    return sorted(variants, key=len, reverse=True)


class CredentialRedactor:
    """Sanitize SDK strings and final structured payload keys without changing app data."""

    def __init__(self, extra: Sequence[str] = ()) -> None:
        self.secrets = _known_secrets(extra)

    def text(self, value: str) -> str:
        for secret in self.secrets:
            value = value.replace(secret, "[REDACTED]")
        return value

    def sdk_string(self, item: StringValue) -> str:
        if any(
            key in {"exception.message", "exception.stacktrace", "otel_status_message"}
            for key in item.path
        ):
            return "[details excluded]"
        return self.text(item.value)

    def sanitize(self, value: Any, depth: int = 0) -> Any:
        if depth > 20:
            return "[REDACTED: content depth]"
        if isinstance(value, str):
            return self._string(value, depth)
        if isinstance(value, Mapping):
            return {
                self.text(str(key)): self.sanitize(item, depth + 1)
                for key, item in value.items()
            }
        if isinstance(value, (bytes, bytearray, memoryview)):
            return self.text(bytes(value).decode("utf-8", errors="replace"))
        if isinstance(value, Sequence):
            return [self.sanitize(item, depth + 1) for item in value]
        return value

    def _string(self, value: str, depth: int) -> str:
        if value.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(value)
                sanitized = self.sanitize(parsed, depth + 1)
                if sanitized != parsed:
                    return json.dumps(sanitized, ensure_ascii=False)
            except ValueError:
                # Malformed model JSON is itself useful diagnostic content.
                return self.text(value)
            except RecursionError:
                return "[REDACTED: content depth]"
        return self.text(value)
