"""Session-bound delivery and cancellation separate from answer framing."""

import asyncio
from collections.abc import Awaitable, Callable

import anyio
from starlette.responses import StreamingResponse
from starlette.types import Message, Receive, Scope, Send

from app.database import DatabaseUnavailable
from app.qa_delivery import AnswerSink
from app.qa_models import QuestionAnswer
from app.repository.qa import QARepository
from app.rules.auth import AuthenticationRequired, SessionChanged


def scoped_sink(repo: QARepository, publish: AnswerSink | None) -> AnswerSink | None:
    if publish is None:
        return None
    async def checked(answer: QuestionAnswer) -> None:
        await repo.validate_access()
        await publish(answer)
    return checked


class SessionStreamingResponse(StreamingResponse):
    """Cancel idle generation and blocked sends when their session is revoked."""

    def __init__(self, response: StreamingResponse, validate: Callable[[], Awaitable[None]], *, interval_seconds: float = 1) -> None:
        super().__init__(response.body_iterator, status_code=response.status_code, headers=dict(response.headers), media_type=response.media_type)
        self.response = response
        self.validate = validate
        self.interval_seconds = interval_seconds

    async def _is_valid(self) -> bool:
        try:
            await self.validate()
        except (AuthenticationRequired, SessionChanged, DatabaseUnavailable):
            return False
        return True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = revoked = finished = False
        async def tracked_send(message: Message) -> None:
            nonlocal started, revoked, finished
            if message["type"] == "http.response.body" and not await self._is_valid():
                revoked = True
                group.cancel_scope.cancel()
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                finished = True
        async with anyio.create_task_group() as group:
            async def deliver() -> None:
                try:
                    await self.response(scope, receive, tracked_send)
                finally:
                    group.cancel_scope.cancel()
            async def watch() -> None:
                nonlocal revoked
                while True:
                    await asyncio.sleep(self.interval_seconds)
                    if not await self._is_valid():
                        revoked = True
                        group.cancel_scope.cancel()
                        return
            group.start_soon(deliver)
            group.start_soon(watch)
        if revoked and started and not finished:
            with anyio.move_on_after(0.1, shield=True):
                await send({"type": "http.response.body", "body": b"", "more_body": False})
