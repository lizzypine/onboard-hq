"""Environment-only origin and cookie settings with fail-closed deployment rules."""

import os
from urllib.parse import urlsplit

from pydantic import SecretStr

from app.auth_models import FrozenAuth


class AuthConfigurationError(ValueError):
    """Authentication configuration is missing or invalid."""


class AuthSettings(FrozenAuth):
    origin: str
    secure_cookie: bool
    cookie_name: str
    disabled: bool
    demo_password: SecretStr


def load_auth_settings() -> AuthSettings:
    development = (
        os.environ.get("APP_ENV", "development").strip().casefold() == "development"
    )
    origin = os.environ.get(
        "APP_ORIGIN", "http://127.0.0.1:8000" if development else ""
    ).rstrip("/")
    try:
        parsed = urlsplit(origin)
        loopback = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        insecure = development and loopback and parsed.scheme == "http"
        if (
            not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.port == 0
            or parsed.scheme not in {"https", "http"}
            or (parsed.scheme != "https" and not insecure)
        ):
            raise ValueError
    except ValueError:
        raise AuthConfigurationError("Authentication is unavailable.") from None
    return AuthSettings(
        origin=origin,
        secure_cookie=not insecure,
        cookie_name="onboard_session" if insecure else "__Host-onboard_session",
        disabled=development
        and os.environ.get("DEMO_AUTH_DISABLED", "").strip().casefold() == "true",
        demo_password=SecretStr(os.environ.get("DEMO_PASSWORD", "")),
    )
