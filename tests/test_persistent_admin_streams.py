"""Reset cancels only the selected permanent account's actual ASGI stream."""

import asyncio
import json
from uuid import uuid4

import pytest

from app.auth_stream import SessionStreamingResponse
from app.database import create_pool
from app.qa_models import AskRequest, QuestionAnswer
from app.qa_stream import stream_answer
from app.repository.auth_accounts import OwnerAccountRepository
from app.repository.auth_sessions import SessionRepository
from app.repository.qa import QARepository
from tests.persistent_admin_fixtures import create_shared_admins, issue_permanent


@pytest.mark.parametrize("selected", [0, 1])
@pytest.mark.parametrize("blocked_send", [False, True])
def test_reset_cancels_selected_stream_while_other_admin_can_complete(
    db_url, seeded_provider, client, selected, blocked_send
):
    saved = QuestionAnswer.model_validate(client.post("/qa/ask", json={
        "request_id": str(uuid4()), "provider_id": seeded_provider.id,
        "question": "What is outstanding?", "mode": "unified",
    }).json())

    async def scenario():
        async with create_pool(db_url) as pool:
            owners = await create_shared_admins(pool)
            sessions = SessionRepository(pool)
            issued = [await issue_permanent(sessions, owner) for owner in owners]
            accesses = [await sessions.resolve(item.token.get_secret_value()) for item in issued]
            await pool.resize(0, 1)
            started = [asyncio.Event(), asyncio.Event()]
            stopped = [asyncio.Event(), asyncio.Event()]
            sending = [asyncio.Event(), asyncio.Event()]
            finish = [asyncio.Event(), asyncio.Event()]
            unblock = [asyncio.Event(), asyncio.Event()]
            sent = [[], []]

            def response_for(index):
                request = AskRequest(request_id=uuid4(), provider_id=seeded_provider.id, question="Synthetic progress question")
                answer = saved.model_copy(update={"request_id": request.request_id})

                async def operation(publish):
                    try:
                        started[index].set()
                        if blocked_send:
                            await publish(answer.model_copy(update={"completed_at": None}))
                        await finish[index].wait()
                        return answer
                    finally:
                        stopped[index].set()

                async def send(message):
                    if blocked_send and message["type"] == "http.response.body" and message.get("more_body"):
                        sending[index].set()
                        await unblock[index].wait()
                    sent[index].append(message)

                async def receive():
                    await asyncio.Future()

                repo = QARepository(pool, accesses[index])
                response = SessionStreamingResponse(stream_answer(operation, request), repo.validate_access, interval_seconds=0.01)
                return response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)

            tasks = [asyncio.create_task(response_for(index)) for index in range(2)]
            try:
                await asyncio.wait_for(asyncio.gather(*(event.wait() for event in started)), 3)
                if blocked_send:
                    await asyncio.wait_for(asyncio.gather(*(event.wait() for event in sending)), 3)
                await OwnerAccountRepository(pool).reset_password(owners[selected].username, "synthetic-replacement-hash")
                await asyncio.wait_for(tasks[selected], 3)
                assert stopped[selected].is_set()
                other = 1 - selected
                assert not tasks[other].done()
                assert not stopped[other].is_set()
                finish[other].set()
                unblock[other].set()
                await asyncio.wait_for(tasks[other], 3)
                assert stopped[other].is_set()
                outcomes = [
                    [json.loads(line)["type"] for line in b"".join(message.get("body", b"") for message in messages).splitlines() if line]
                    for messages in sent
                ]
                assert "complete" not in outcomes[selected]
                assert outcomes[other][-1] == "complete"
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(scenario())
