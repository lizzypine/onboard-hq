"""Application-wide shared Basic authentication for the temporary demo."""

import base64
import binascii
import os
import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


def credentials_match(authorization: str, password: str) -> bool:
    """Decode strictly and compare both credentials without logging their values."""
    scheme, _, token = authorization.partition(" ")
    if scheme.casefold() != "basic":
        return False
    try:
        decoded = base64.b64decode(token.lstrip(" "), validate=True).decode("utf-8")
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return False
    username, separator, supplied_password = decoded.partition(":")
    username_matches = secrets.compare_digest(username.encode("utf-8"), b"demo")
    password_matches = secrets.compare_digest(
        supplied_password.encode("utf-8"), password.encode("utf-8")
    )
    return bool(separator) and username_matches and password_matches


class DemoBasicAuthMiddleware:
    """Gate all HTTP surfaces without buffering request or response streams."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        development = (
            os.environ.get("APP_ENV", "development").strip().casefold() == "development"
        )
        self.disabled = development and (
            os.environ.get("DEMO_AUTH_DISABLED", "").strip().casefold() == "true"
        )
        self.password = os.environ.get("DEMO_PASSWORD", "")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self.disabled:
            await self.app(scope, receive, send)
            return
        if scope["path"] == "/healthz" and scope["method"] in {"GET", "HEAD"}:
            await self.app(scope, receive, send)
            return
        if not self.password.strip():
            response = JSONResponse({"detail": "Service unavailable."}, status_code=503)
        elif not credentials_match(
            Headers(scope=scope).get("authorization", ""), self.password
        ):
            response = JSONResponse(
                {"detail": "Authentication required."},
                status_code=401,
                headers={
                    "WWW-Authenticate": 'Basic realm="Classroom demo", charset="UTF-8"'
                },
            )
        else:
            await self.app(scope, receive, send)
            return
        await response(scope, receive, send)
