"""Demo-only challenge settings; personal authentication stays independent."""

import os
import re
from urllib.parse import urlsplit

from pydantic import SecretStr

from app.auth_config import AuthConfigurationError, load_auth_settings
from app.auth_models import FrozenAuth


class DemoSettings(FrozenAuth):
    site_key: str | None = None
    secret_key: SecretStr | None = None
    expected_hostname: str
    disabled: bool = False


def load_demo_settings() -> DemoSettings:
    development = (
        os.environ.get("APP_ENV", "development").strip().casefold() == "development"
    )
    flag = os.environ.get("TURNSTILE_DISABLED", "false").strip().casefold()
    hostname = urlsplit(load_auth_settings().origin).hostname or ""
    if flag not in {"true", "false"} or (flag == "true" and not development):
        raise AuthConfigurationError("Demo verification is unavailable.")
    if flag == "true":
        return DemoSettings(expected_hostname=hostname, disabled=True)
    site_key = os.environ.get("TURNSTILE_SITE_KEY", "")
    secret_key = os.environ.get("TURNSTILE_SECRET_KEY", "")
    expected = os.environ.get("TURNSTILE_EXPECTED_HOSTNAME", "")
    if not (
        re.fullmatch(r"[A-Za-z0-9_-]{1,128}", site_key)
        and 1 <= len(secret_key) <= 256
        and secret_key == secret_key.strip()
        and re.fullmatch(r"[a-z0-9.-]{1,253}", expected)
        and expected == hostname
    ):
        raise AuthConfigurationError("Demo verification is unavailable.")
    return DemoSettings(
        site_key=site_key, secret_key=SecretStr(secret_key), expected_hostname=expected
    )
