"""Bound demo request transport and translate allowlisted limit outcomes."""

import logging

from fastapi import Request
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.types import Message, Receive, Scope

from app.auth_models import SessionAccess
from app.demo_models import (
    DEMO_LIMITS,
    DemoCapacityUnavailable,
    DemoInputInvalid,
    DemoLimitExceeded,
)

logger = logging.getLogger(__name__)


class DemoBodyTooLarge(ValueError):
    """Actual received demo bytes exceeded 64 KiB before decoding."""


async def buffer_demo_body(scope: Scope, receive: Receive) -> Receive:
    raw = bytearray()
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise ClientDisconnect()
        body = message.get("body", b"")
        if len(raw) + len(body) > DEMO_LIMITS.max_request_bytes:
            raise DemoBodyTooLarge()
        raw.extend(body)
        if not message.get("more_body", False):
            break
    buffered: Message | None = {
        "type": "http.request",
        "body": bytes(raw),
        "more_body": False,
    }

    async def replay() -> Message:
        nonlocal buffered
        if buffered is not None:
            result, buffered = buffered, None
            return result
        return await receive()

    return replay


async def prepare_demo_receive(scope: Scope, receive: Receive) -> Receive:
    access = scope.get("state", {}).get("access")
    if (
        isinstance(access, SessionAccess)
        and access.kind == "demo"
        and scope["method"] not in {"GET", "HEAD", "OPTIONS"}
    ):
        return await buffer_demo_body(scope, receive)
    return receive


def demo_http_error(
    error: DemoLimitExceeded | DemoInputInvalid | DemoBodyTooLarge,
) -> JSONResponse:
    code: str
    headers = {"Cache-Control": "no-store"}
    if isinstance(error, DemoLimitExceeded):
        status, code, message = (
            503 if isinstance(error, DemoCapacityUnavailable) else 429,
            error.code,
            str(error),
        )
        if error.retry_after is not None:
            headers["Retry-After"] = str(error.retry_after)
    elif isinstance(error, DemoBodyTooLarge):
        status, code, message = (
            413,
            "demo_body_limit",
            f"Demo requests are limited to {DEMO_LIMITS.max_request_bytes // 1024} KiB.",
        )
    else:
        status, code, message = 422, "demo_input_limit", str(error)
    logger.info("Demo request denied code=%s", code)
    return JSONResponse(
        {"detail": message, "code": code}, status_code=status, headers=headers
    )


async def demo_exception_handler(_request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, (DemoLimitExceeded, DemoInputInvalid, DemoBodyTooLarge)):
        raise error
    return demo_http_error(error)
