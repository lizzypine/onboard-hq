"""Allowlisted credential-free authentication HTTP error responses."""

import logging

from fastapi import Request
from starlette.responses import JSONResponse

from app.auth_config import AuthConfigurationError
from app.demo_models import DemoCapacityUnavailable, DemoChallengeInvalid
from app.rules.auth import (
    AuthenticationRequired,
    AuthForbidden,
    LoginLimited,
    PasswordBusy,
    SessionChanged,
)

logger = logging.getLogger(__name__)


def auth_error(error: Exception) -> JSONResponse:
    label: str
    if isinstance(error, DemoCapacityUnavailable):
        code, label, message = 503, error.code, str(error)
        logger.info("Demo request denied code=%s", label)
    elif isinstance(error, DemoChallengeInvalid):
        code, label, message = (
            400,
            "demo_challenge_invalid",
            "Complete demo verification and try again.",
        )
    elif isinstance(error, AuthenticationRequired):
        code, label, message = (
            401,
            "authentication_required",
            "Authentication required.",
        )
    elif isinstance(error, SessionChanged):
        code, label, message = (
            409,
            "session_changed",
            "The session changed. Reload before continuing.",
        )
    elif isinstance(error, AuthForbidden):
        code, label, message = 403, "forbidden", "This action is not allowed."
    elif isinstance(error, LoginLimited):
        code, label, message = (
            429,
            "login_limited",
            "Too many login attempts. Please try again later.",
        )
    else:
        code, label, message = (
            503,
            "authentication_unavailable",
            "Authentication is unavailable. Please try again.",
        )
    headers = {"Cache-Control": "no-store"}
    if code == 429 or isinstance(error, DemoCapacityUnavailable):
        headers["Retry-After"] = "60"
    return JSONResponse(
        {"detail": message, "code": label}, status_code=code, headers=headers
    )


async def auth_http_error(_request: Request, error: Exception) -> JSONResponse:
    return auth_error(error)


AUTH_ERRORS = (
    AuthenticationRequired,
    SessionChanged,
    AuthForbidden,
    LoginLimited,
    PasswordBusy,
    AuthConfigurationError,
    DemoCapacityUnavailable,
    DemoChallengeInvalid,
)
