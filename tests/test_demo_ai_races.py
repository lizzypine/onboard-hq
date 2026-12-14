"""Leases serialize pools, survive crashes, and own actual transport lifetime."""

import asyncio
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.demo_models import DemoLimitExceeded
from app.repository.auth_sessions import SessionRepository
from app.repository.workspaces import scoped_connection


async def new_access(pool):
    sessions = SessionRepository(pool)
    issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
    return await sessions.resolve(issued.token.get_secret_value())


async def reserve(pool, access):
    from app.repository.demo_admission import reserve_demo_ai

    async with scoped_connection(pool, access, demo_write=True) as conn:
        return await reserve_demo_ai(conn, access)


def test_one_workspace_and_four_global_leases(db_url, seeded_provider):
    from app.repository.demo_admission import release_demo_ai

    async def scenario():
        async with create_pool(db_url) as one, create_pool(db_url) as two:
            accesses = [await new_access(one) for _ in range(5)]
            results = await asyncio.gather(
                *(reserve(p, a) for p, a in zip([one, two, one, two, one], accesses)),
                return_exceptions=True,
            )
            leases = [r for r in results if not isinstance(r, BaseException)]
            assert len(leases) == 4
            denied = [r for r in results if isinstance(r, DemoLimitExceeded)]
            assert len(denied) == 1 and denied[0].code == "demo_ai_busy"
            assert 100 <= denied[0].retry_after <= 120
            with pytest.raises(DemoLimitExceeded, match="already"):
                await reserve(
                    two,
                    next(
                        a for a in accesses if a.workspace_id == leases[0].workspace_id
                    ),
                )
            for lease in leases:
                assert await release_demo_ai(one, lease)

    asyncio.run(scenario())


def test_old_finally_cannot_release_reused_slot(db_url, seeded_provider):
    from app.repository.demo_admission import release_demo_ai

    async def scenario():
        async with create_pool(db_url) as pool:
            access = await new_access(pool)
            old = await reserve(pool, access)
            with psycopg.connect(db_url) as conn:
                conn.execute(
                    "UPDATE demo_ai_slots SET leased_until=clock_timestamp()-interval '1 second' WHERE slot_id=%s",
                    (old.slot_id,),
                )
            new = await reserve(pool, access)
            assert new.slot_id == old.slot_id
            assert new.generation > old.generation
            assert await release_demo_ai(pool, old) is False
            assert await release_demo_ai(pool, new) is True

    asyncio.run(scenario())


def test_deleted_workspace_keeps_tombstone_busy_until_exact_release(
    db_url, seeded_provider
):
    from app.repository.demo_admission import release_demo_ai

    async def scenario():
        async with create_pool(db_url) as pool:
            access = await new_access(pool)
            old = await reserve(pool, access)
            await SessionRepository(pool).logout(access)
            second = await new_access(pool)
            new = await reserve(pool, second)
            assert new.slot_id != old.slot_id
            assert await release_demo_ai(pool, old) is True
            assert await release_demo_ai(pool, new) is True

    asyncio.run(scenario())


def test_deadline_cancels_idle_work_and_releases_without_connection_held(
    db_url, seeded_provider
):
    from app.demo_ai import demo_ai_scope
    from app.repository.demo_admission import release_demo_ai

    async def scenario():
        async with create_pool(db_url) as pool:
            await pool.resize(0, 1)
            access = await new_access(pool)
            lease = await reserve(pool, access)
            lease = lease.model_copy(
                update={
                    "operation_deadline": datetime.now(UTC) + timedelta(seconds=0.05)
                }
            )
            with pytest.raises(TimeoutError):
                async with demo_ai_scope(pool, lease):
                    assert pool.get_stats()["pool_available"] == 1
                    await asyncio.Future()
            assert await release_demo_ai(pool, lease) is False

    asyncio.run(scenario())


@pytest.mark.parametrize("blocked_send", [False, True])
def test_stream_deadline_owns_idle_and_blocked_send_lifetime(
    db_url, seeded_provider, blocked_send
):
    from fastapi.responses import StreamingResponse

    from app.demo_ai_stream import DemoAiStreamingResponse
    from app.repository.demo_admission import release_demo_ai

    async def scenario():
        async with create_pool(db_url) as pool:
            access = await new_access(pool)
            lease = await reserve(pool, access)
            lease = lease.model_copy(
                update={
                    "operation_deadline": datetime.now(UTC) + timedelta(seconds=0.05)
                }
            )
            stopped = asyncio.Event()

            async def body():
                try:
                    if blocked_send:
                        yield b"synthetic"
                    await asyncio.Future()
                finally:
                    stopped.set()

            async def receive():
                await asyncio.Future()

            async def send(message):
                if blocked_send and message["type"] == "http.response.body":
                    await asyncio.Future()

            response = DemoAiStreamingResponse(StreamingResponse(body()), pool, lease)
            await asyncio.wait_for(
                response(
                    {"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send
                ),
                2,
            )
            assert stopped.is_set()
            assert await release_demo_ai(pool, lease) is False

    asyncio.run(scenario())


def test_same_workspace_two_pools_admit_only_once(db_url, seeded_provider):
    from app.repository.demo_admission import release_demo_ai

    async def scenario():
        async with create_pool(db_url) as one, create_pool(db_url) as two:
            access = await new_access(one)
            results = await asyncio.gather(
                reserve(one, access), reserve(two, access), return_exceptions=True
            )
            leases = [r for r in results if not isinstance(r, BaseException)]
            assert len(leases) == 1
            assert len([r for r in results if isinstance(r, DemoLimitExceeded)]) == 1
            with psycopg.connect(db_url) as conn:
                assert conn.execute(
                    "SELECT ai_submissions FROM demo_usage WHERE workspace_id=%s",
                    (access.workspace_id,),
                ).fetchone() == (1,)
            assert await release_demo_ai(one, leases[0])

    asyncio.run(scenario())


@pytest.mark.parametrize("blocked_send", [False, True])
def test_revocation_releases_admission_for_idle_and_blocked_stream(
    db_url, seeded_provider, client, blocked_send
):
    from uuid import uuid4

    from app.auth_stream import SessionStreamingResponse
    from app.demo_ai_stream import DemoAiStreamingResponse
    from app.qa_models import AskRequest, QuestionAnswer
    from app.qa_stream import stream_answer
    from app.repository.demo_control import set_demo_enabled
    from app.repository.qa import QARepository

    saved = QuestionAnswer.model_validate(
        client.post(
            "/qa/ask",
            json={
                "request_id": str(uuid4()),
                "provider_id": seeded_provider.id,
                "question": "What remains?",
                "mode": "unified",
            },
        ).json()
    )

    async def scenario():
        async with create_pool(db_url) as pool:
            await pool.resize(0, 1)
            access = await new_access(pool)
            lease = await reserve(pool, access)
            started, stopped, sending = (
                asyncio.Event(),
                asyncio.Event(),
                asyncio.Event(),
            )

            async def operation(publish):
                try:
                    started.set()
                    if blocked_send:
                        await publish(saved.model_copy(update={"completed_at": None}))
                    await asyncio.Future()
                finally:
                    stopped.set()

            async def send(message):
                if (
                    blocked_send
                    and message["type"] == "http.response.body"
                    and message.get("more_body")
                ):
                    sending.set()
                    await asyncio.Future()

            async def receive():
                await asyncio.Future()

            request = AskRequest(
                request_id=uuid4(),
                provider_id=seeded_provider.id,
                question="Synthetic question",
            )
            protected = SessionStreamingResponse(
                stream_answer(operation, request),
                QARepository(pool, access).validate_access,
                interval_seconds=0.01,
            )
            response = DemoAiStreamingResponse(protected, pool, lease)
            task = asyncio.create_task(
                response(
                    {"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send
                )
            )
            await asyncio.wait_for(started.wait(), 2)
            if blocked_send:
                await asyncio.wait_for(sending.wait(), 2)
            await set_demo_enabled(pool, enabled=False)
            await asyncio.wait_for(task, 2)
            assert stopped.is_set()
            with psycopg.connect(db_url) as conn:
                assert conn.execute(
                    "SELECT count(*) FROM demo_ai_slots WHERE workspace_id IS NOT NULL"
                ).fetchone() == (0,)

    asyncio.run(scenario())
