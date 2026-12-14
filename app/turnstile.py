"""Bounded Cloudflare Siteverify adapter; never stores tokens or visitor IPs."""

import asyncio
import hashlib
import logging

import httpx
from pydantic import BaseModel, Field, SecretStr, StrictBool, ValidationError

from app.auth_config import AuthConfigurationError
from app.demo_config import DemoSettings
from app.demo_models import DemoChallengeInvalid, VerifiedChallenge

VERIFY_SECONDS = 5
SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
logger = logging.getLogger(__name__)


class DemoChallengeUnavailable(AuthConfigurationError):
    """Verification dependency cannot provide a validated response."""


class SiteverifyResult(BaseModel):
    success: StrictBool
    hostname: str | None = Field(default=None, max_length=253)
    action: str | None = Field(default=None, max_length=32)


async def _siteverify(
    token: str, settings: DemoSettings, transport: httpx.AsyncBaseTransport | None
) -> SiteverifyResult:
    if settings.secret_key is None:
        raise DemoChallengeUnavailable("Demo verification is unavailable.")
    async with (
        asyncio.timeout(VERIFY_SECONDS),
        httpx.AsyncClient(
            timeout=VERIFY_SECONDS,
            transport=transport or httpx.AsyncHTTPTransport(retries=0),
            trust_env=False,
            follow_redirects=False,
        ) as client,
        client.stream(
            "POST",
            SITEVERIFY_URL,
            data={"secret": settings.secret_key.get_secret_value(), "response": token},
        ) as response,
    ):
        response.raise_for_status()
        raw = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=1024):
            if len(raw) + len(chunk) > 8192:
                raise DemoChallengeUnavailable("Demo verification is unavailable.")
            raw.extend(chunk)
        return SiteverifyResult.model_validate_json(raw)


async def verify_turnstile(
    token: SecretStr | None,
    settings: DemoSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> VerifiedChallenge | None:
    if settings.disabled:
        return None
    value = token.get_secret_value() if token else ""
    if not 1 <= len(value) <= 2048:
        raise DemoChallengeInvalid("Complete demo verification and try again.")
    try:
        result = await _siteverify(value, settings, transport)
    except (httpx.HTTPError, TimeoutError, ValidationError, DemoChallengeUnavailable):
        logger.warning("Demo verification unavailable.")
        raise DemoChallengeUnavailable("Demo verification is unavailable.") from None
    if (
        not result.success
        or result.hostname != settings.expected_hostname
        or result.action != "demo_login"
    ):
        logger.info("Demo verification denied.")
        raise DemoChallengeInvalid("Complete demo verification and try again.")
    return VerifiedChallenge(token_digest=hashlib.sha256(value.encode()).digest())
