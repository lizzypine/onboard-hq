"""Demo admission owns the actual streaming ASGI lifetime, including sends."""

import anyio
from starlette.responses import StreamingResponse
from starlette.types import Message, Receive, Scope, Send

from app.database import DatabasePool
from app.demo_ai import demo_ai_scope
from app.demo_models import DemoAiLease


class DemoAiStreamingResponse(StreamingResponse):
    def __init__(
        self, response: StreamingResponse, pool: DatabasePool, lease: DemoAiLease | None
    ):
        super().__init__(
            response.body_iterator,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
        )
        self.response, self.pool, self.lease = response, pool, lease

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = finished = False

        async def tracked_send(message: Message) -> None:
            nonlocal started, finished
            await send(message)
            if message["type"] == "http.response.start":
                started = True
            if message["type"] == "http.response.body" and not message.get(
                "more_body", False
            ):
                finished = True

        try:
            async with demo_ai_scope(self.pool, self.lease):
                await self.response(scope, receive, tracked_send)
        except TimeoutError:
            # No complete correlated frame: clients reject any partial answer.
            if started and not finished:
                with anyio.move_on_after(0.1, shield=True):
                    await send(
                        {"type": "http.response.body", "body": b"", "more_body": False}
                    )
        finally:
            close = getattr(self.response.body_iterator, "aclose", None)
            if close is not None:
                with anyio.move_on_after(0.1, shield=True):
                    await close()
