"""Checked temporary answer streaming through the real read-only question boundary."""

import asyncio
import json
from datetime import date
from uuid import uuid4

import pytest
from pydantic_ai.models.test import TestModel

from app.assistant import ask_unified
from app.assistant_agent import build_progress_agent, build_question_planner
from app.database import create_pool
from app.qa_models import AskRequest
from app.repository.qa import QARepository
from tests.auth_fixtures import operator_access
from tests.knowledge_fixtures import SyntheticEmbeddings
from tests.test_qa import ask_body
from tests.test_question_retention import assert_no_question_records

HEADERS = {"Accept": "application/x-ndjson"}


def frames(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert response.headers["cache-control"] == "no-store"
    return [json.loads(line) for line in response.text.splitlines()]


def test_stream_overview_precedes_selection_without_held_connection(
    client, seeded_provider, db_url
):
    async def scenario():
        received = []
        pool = create_pool(db_url)
        async with pool:
            await pool.resize(0, 1)

            async def publish(answer):
                async with pool.connection(timeout=1) as conn:
                    assert await (await conn.execute("SELECT 1")).fetchone()
                assert answer.completed_at is None
                assert len(answer.claims) == 1
                assert answer.claims[0].progress_citations
                received.append(answer)

            def select():
                assert received, "Useful checked overview must precede selection."
                return build_progress_agent(TestModel(custom_output_args={}))

            request = AskRequest(
                request_id=uuid4(),
                provider_id=seeded_provider.id,
                question="What remains in onboarding?",
                mode="unified",
            )
            result = await ask_unified(
                QARepository(pool, operator_access(pool)),
                request,
                SyntheticEmbeddings(),
                lambda: pytest.fail("Progress does not need licensing generation"),
                lambda: build_question_planner(
                    TestModel(custom_output_args={"scope": "onboarding"})
                ),
                select,
                lambda: date(2026, 11, 11),
                publish=publish,
            )
            assert result.outcome == "supported" and result.completed_at
            assert result.claims[0] == received[0].claims[0]

    asyncio.run(scenario())
    assert_no_question_records(db_url)


def test_stream_correlates_sections_and_terminal_answer_without_storage(
    client, seeded_provider, db_url
):
    body = ask_body(seeded_provider, "What remains in onboarding?", mode="unified")
    events = frames(client.post("/qa/ask", json=body, headers=HEADERS))
    assert events[0]["type"] == "section"
    assert events[-1]["type"] == "complete"
    assert events[0]["answer"]["completed_at"] is None
    assert events[-1]["answer"]["completed_at"]
    assert all(
        event["request_id"] == body["request_id"]
        and event["provider_id"] == body["provider_id"]
        for event in events
    )
    assert events[-1]["answer"]["outcome"] == "supported"
    assert_no_question_records(db_url)


def test_failed_generation_terminates_stream_without_partial_success(
    client, seeded_provider, db_url
):
    from app.assistant_agent import get_progress_agent_factory
    from app.generation import AgentConfigurationError
    from app.main import app

    def broken():
        raise AgentConfigurationError("synthetic secret must not be exposed")

    app.dependency_overrides[get_progress_agent_factory] = lambda: broken
    events = frames(
        client.post(
            "/qa/ask",
            json=ask_body(
                seeded_provider, "What remains in onboarding?", mode="unified"
            ),
            headers=HEADERS,
        )
    )
    assert events[0]["type"] == "section"
    assert events[-1]["type"] == "complete"
    assert events[-1]["answer"]["outcome"] == "service_unavailable"
    assert events[-1]["answer"]["claims"] == []
    assert "synthetic secret" not in json.dumps(events)
    assert_no_question_records(db_url)


def test_stream_abstention_is_terminal_without_fake_sections(client, seeded_provider):
    events = frames(
        client.post("/qa/ask", json=ask_body(seeded_provider), headers=HEADERS)
    )
    assert [event["type"] for event in events] == ["complete"]
    assert events[0]["answer"]["outcome"] == "cannot_answer"


def test_stream_transport_cancels_producer_and_sanitizes_errors():
    from app.qa_stream import stream_answer

    request = AskRequest(request_id=uuid4(), provider_id=1, question="Synthetic")

    async def scenario():
        stopped = asyncio.Event()
        started = asyncio.Event()

        async def operation(publish):
            try:
                started.set()
                await asyncio.Future()
            finally:
                stopped.set()

        response = stream_answer(operation, request)
        pending = asyncio.create_task(anext(response.body_iterator))
        await started.wait()
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        assert stopped.is_set()

        async def broken(publish):
            raise RuntimeError("sensitive synthetic payload")

        response = stream_answer(broken, request)
        content = b"".join([part async for part in response.body_iterator])
        event = json.loads(content)
        assert event["type"] == "error"
        assert event["request_id"] == str(request.request_id)
        assert b"sensitive" not in content

    asyncio.run(scenario())


def test_progress_changed_after_stream_overview_warns_on_final_answer(
    client, seeded_provider, db_url
):
    import psycopg

    snapshots = []

    async def scenario():
        async with create_pool(db_url) as pool:

            async def publish(answer):
                snapshots.append(answer)
                with psycopg.connect(db_url) as conn:
                    conn.execute(
                        "UPDATE requirements SET status='Completed',version=version+1 WHERE id=%s",
                        (seeded_provider.requirements[0].id,),
                    )

            result = await ask_unified(
                QARepository(pool, operator_access(pool)),
                AskRequest(
                    request_id=uuid4(),
                    provider_id=seeded_provider.id,
                    question="What remains in onboarding?",
                    mode="unified",
                ),
                SyntheticEmbeddings(),
                lambda: pytest.fail("No policy generation"),
                lambda: build_question_planner(
                    TestModel(custom_output_args={"scope": "onboarding"})
                ),
                lambda: build_progress_agent(TestModel(custom_output_args={})),
                lambda: date(2026, 11, 11),
                publish=publish,
            )
            assert result.progress_outdated
            assert result.claims[0] == snapshots[0].claims[0]

    asyncio.run(scenario())
    assert_no_question_records(db_url)


def test_unexpected_stream_error_always_terminates_without_payload():
    from app.qa_stream import stream_answer

    async def scenario():
        async def broken(publish):
            raise TypeError("Synthetic secret question must not be logged")

        response = stream_answer(
            broken, AskRequest(request_id=uuid4(), provider_id=1, question="Synthetic")
        )
        async with asyncio.timeout(1):
            content = b"".join([part async for part in response.body_iterator])
        assert json.loads(content)["type"] == "error"
        assert b"secret" not in content

    asyncio.run(scenario())


@pytest.mark.parametrize("version", ["2.3", "2.4"])
@pytest.mark.parametrize("when", ["blocked_send", "idle_model"])
def test_asgi_disconnect_stops_producer_even_while_send_is_blocked(
    client, seeded_provider, version, when
):
    from app.qa_models import QuestionAnswer
    from app.qa_stream import stream_answer

    body = ask_body(seeded_provider, "What remains in onboarding?", mode="unified")
    saved = QuestionAnswer.model_validate(client.post("/qa/ask", json=body).json())

    async def scenario():
        started, blocked, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def operation(publish):
            try:
                started.set()
                if when == "blocked_send":
                    await publish(saved.model_copy(update={"completed_at": None}))
                await asyncio.Future()
            finally:
                stopped.set()

        async def send(message):
            if message["type"] == "http.response.body":
                blocked.set()
                await asyncio.Future()

        async def receive():
            await (blocked if when == "blocked_send" else started).wait()
            return {"type": "http.disconnect"}

        response = stream_answer(operation, AskRequest.model_validate(body))
        try:
            async with asyncio.timeout(1):
                await response(
                    {"type": "http", "asgi": {"spec_version": version}}, receive, send
                )
            assert stopped.is_set(), "The disconnected response left model work alive."
        finally:
            await response.body_iterator.aclose()

    asyncio.run(scenario())
