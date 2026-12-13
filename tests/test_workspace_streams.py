"""Revocation cancels idle stream work without retaining a connection."""

import asyncio
from uuid import uuid4

import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.qa_models import AskRequest, QuestionAnswer
from app.qa_stream import stream_answer
from app.repository.auth_sessions import SessionRepository
from app.repository.qa import QARepository


@pytest.mark.parametrize("blocked_send", [False, True])
def test_revoked_session_stops_idle_stream_producer(db_url, seeded_provider, blocked_send, client):
    from app.auth_stream import SessionStreamingResponse

    body = {"request_id": str(uuid4()), "provider_id": seeded_provider.id, "question": "What remains in onboarding?", "mode": "unified"}
    saved = QuestionAnswer.model_validate(client.post("/qa/ask", json=body).json())
    async def scenario():
        async with create_pool(db_url) as pool:
            await pool.resize(0, 1)
            sessions = SessionRepository(pool)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(issued.token.get_secret_value())
            started, stopped, sending = asyncio.Event(), asyncio.Event(), asyncio.Event()
            async def operation(publish):
                try:
                    started.set()
                    if blocked_send:
                        await publish(saved.model_copy(update={"completed_at": None}))
                    await asyncio.Future()
                finally:
                    stopped.set()
            async def send(message):
                if blocked_send and message["type"] == "http.response.body" and message.get("more_body"):
                    sending.set()
                    await asyncio.Future()
            async def receive():
                await asyncio.Future()
            request = AskRequest(request_id=uuid4(), provider_id=seeded_provider.id, question="Synthetic question")
            repo = QARepository(pool, access)
            response = SessionStreamingResponse(stream_answer(operation, request), repo.validate_access, interval_seconds=0.01)
            task = asyncio.create_task(response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send))
            await asyncio.wait_for(started.wait(), 3)
            if blocked_send:
                await asyncio.wait_for(sending.wait(), 3)
            await sessions.logout(access)
            await asyncio.wait_for(task, 3)
            assert stopped.is_set()
    asyncio.run(scenario())
