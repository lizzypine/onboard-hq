"""Bounded, cancellation-aware HTTP framing for temporary checked answers."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Literal
from uuid import UUID

import anyio
from fastapi.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from app.knowledge_models import Contract
from app.qa_delivery import AnswerSink
from app.qa_diagnostics import log_failure
from app.qa_models import AskRequest, QuestionAnswer


class AnswerEvent(Contract):
    type: Literal["section", "complete", "error"]
    request_id: UUID
    provider_id: int
    answer: QuestionAnswer | None = None


Operation = Callable[[AnswerSink], Awaitable[QuestionAnswer]]


class AnswerStreamingResponse(StreamingResponse):
    """Listen for disconnect on every ASGI version and close suspended iterators."""

    def __init__(self, events: AsyncGenerator[bytes]):
        self.events = events
        super().__init__(
            events,
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            async with anyio.create_task_group() as group:

                async def emit() -> None:
                    try:
                        await self.stream_response(send)
                    finally:
                        group.cancel_scope.cancel()

                group.start_soon(emit)
                await self.listen_for_disconnect(receive)
                group.cancel_scope.cancel()
        finally:
            with anyio.CancelScope(shield=True):
                await self.events.aclose()


async def next_event(
    queue: asyncio.Queue[AnswerEvent], task: asyncio.Task[None], request: AskRequest
) -> AnswerEvent:
    pending = asyncio.create_task(queue.get())
    try:
        done, _ = await asyncio.wait(
            (pending, task), return_when=asyncio.FIRST_COMPLETED
        )
        if pending in done:
            return pending.result()
        error = task.exception()
        if error is None:
            return await pending
        log_failure("stream", error)
        return AnswerEvent(
            type="error", request_id=request.request_id, provider_id=request.provider_id
        )
    finally:
        with anyio.CancelScope(shield=True):
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)


def stream_answer(operation: Operation, request: AskRequest) -> StreamingResponse:
    async def events() -> AsyncGenerator[bytes]:
        queue: asyncio.Queue[AnswerEvent] = asyncio.Queue(maxsize=1)

        async def send(kind: Literal["section", "complete", "error"], answer=None):
            await queue.put(
                AnswerEvent(
                    type=kind,
                    request_id=request.request_id,
                    provider_id=request.provider_id,
                    answer=answer,
                )
            )

        async def publish(answer: QuestionAnswer) -> None:
            await send("section", answer)

        async def produce() -> None:
            await send("complete", await operation(publish))

        task = asyncio.create_task(produce())
        try:
            while True:
                event = await next_event(queue, task, request)
                yield (event.model_dump_json() + "\n").encode()
                if event.type != "section":
                    break
        finally:
            with anyio.CancelScope(shield=True):
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    return AnswerStreamingResponse(events())
