"""Flush accepted Ask AI traces after delivery, outside the demo operation deadline."""

import asyncio
from contextlib import suppress

import anyio
from starlette.types import ASGIApp, Receive, Scope, Send

from app.telemetry import flush_telemetry, telemetry_enabled

TRACE_STARTED = "onboard.ask_ai_trace_started"


class AskAiTelemetryMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("path") != "/qa/ask"
            or not telemetry_enabled()
        ):
            await self.app(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            if scope.get(TRACE_STARTED):
                with anyio.CancelScope(shield=True), suppress(Exception):
                    async with asyncio.timeout(1.2):
                        await asyncio.to_thread(flush_telemetry)
