"""Bounded cleanup drains revoked/expired demos without starving later rows."""

import asyncio

import psycopg
import pytest

from app.database import create_pool
from tests.demo_fixtures import fill_demos


def expired_demos(url, count):
    with psycopg.connect(url) as conn:
        fill_demos(conn, count)
        conn.execute(
            "UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours',expires_at=clock_timestamp()-interval '1 hour' WHERE workspace_kind='demo'"
        )
        return [
            r[0]
            for r in conn.execute(
                "SELECT id FROM workspaces WHERE kind='demo' ORDER BY id"
            ).fetchall()
        ]


def permanent_counts(url):
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT (SELECT count(*) FROM providers WHERE workspace_id IN(SELECT id FROM workspaces WHERE kind='permanent')),(SELECT count(*) FROM requirement_definitions WHERE workspace_id IS NULL),(SELECT count(*) FROM knowledge_versions)"
        ).fetchone()


def test_locked_first_workspace_does_not_starve_later_expiry(db_url, seeded_provider):
    from app.session_cleanup import drain_cleanup

    ids = expired_demos(db_url, 2)
    before = permanent_counts(db_url)
    with psycopg.connect(db_url) as locked:
        locked.execute("SELECT pg_advisory_xact_lock(11002,%s)", (ids[0],))

        async def scenario():
            async with create_pool(db_url) as pool:
                return await drain_cleanup(pool)

        result = asyncio.run(scenario())
        assert result.skipped == 1
        assert result.deleted == 1
        assert result.attempted == 2
        assert result.remaining_expired == 1
    assert permanent_counts(db_url) == before


def test_drain_has_one_hundred_attempt_bound_even_for_legacy_backlog(
    db_url, seeded_provider
):
    from app.session_cleanup import drain_cleanup

    expired_demos(db_url, 110)

    async def scenario():
        async with create_pool(db_url) as pool:
            return await drain_cleanup(pool)

    result = asyncio.run(scenario())
    assert result.attempted == 100
    assert result.deleted == 100
    assert result.remaining_expired == 10
    assert result.skipped == 0


def test_two_invokers_safely_drain_revoked_generations_and_digests(
    db_url, seeded_provider
):
    from app.repository.demo_control import set_demo_enabled
    from app.session_cleanup import drain_cleanup

    with psycopg.connect(db_url) as conn:
        fill_demos(conn, 12)
        conn.execute(
            "INSERT INTO demo_challenge_claims(token_digest,expires_at) VALUES (%s,clock_timestamp()-interval '1 second')",
            (bytes(32),),
        )
    before = permanent_counts(db_url)

    async def scenario():
        async with create_pool(db_url) as one, create_pool(db_url) as two:
            await set_demo_enabled(one, enabled=False)
            return await asyncio.gather(drain_cleanup(one), drain_cleanup(two))

    outcomes = asyncio.run(scenario())
    assert sum(r.deleted for r in outcomes) == 12
    assert permanent_counts(db_url) == before
    with psycopg.connect(db_url) as conn:
        assert conn.execute(
            "SELECT count(*) FROM workspaces WHERE kind='demo'"
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM demo_challenge_claims"
        ).fetchone() == (0,)


def test_drain_preserves_live_current_generation_demos(db_url, seeded_provider):
    from app.session_cleanup import drain_cleanup

    with psycopg.connect(db_url) as conn:
        fill_demos(conn, 2)

    async def scenario():
        async with create_pool(db_url) as pool:
            return await drain_cleanup(pool)

    result = asyncio.run(scenario())
    assert result.attempted == result.deleted == result.skipped == 0
    assert result.remaining_expired == result.remaining_revoked == 0
    with psycopg.connect(db_url) as conn:
        assert conn.execute(
            "SELECT count(*) FROM workspaces WHERE kind='demo'"
        ).fetchone() == (2,)


def test_drain_stops_on_monotonic_sixty_second_budget(
    monkeypatch, db_url, seeded_provider
):
    from app import session_cleanup

    expired_demos(db_url, 30)
    ticks = iter(range(0, 10000, 10))
    monkeypatch.setattr(session_cleanup, "monotonic", lambda: next(ticks))

    async def scenario():
        async with create_pool(db_url) as pool:
            return await session_cleanup.drain_cleanup(pool)

    result = asyncio.run(scenario())
    assert result.attempted < 10
    assert result.remaining_expired > 0
    with psycopg.connect(db_url) as conn:
        remaining = conn.execute(
            "SELECT count(*) FROM workspaces WHERE kind='demo'"
        ).fetchone()[0]
    assert remaining == 30 - result.deleted


def test_drain_preserves_permanent_records_and_live_owner_session(
    db_url, seeded_provider, client
):
    from app.auth_models import VerifiedLogin
    from app.repository.auth_accounts import OwnerAccountRepository
    from app.repository.auth_sessions import SessionRepository
    from app.session_cleanup import drain_cleanup
    from tests.test_knowledge import create, internal_id

    create(client, internal_id(client))
    before = permanent_counts(db_url)
    assert before[2] > 0

    async def scenario():
        async with create_pool(db_url) as pool:
            owner = await OwnerAccountRepository(pool).create("owner", "synthetic-hash")
            sessions = SessionRepository(pool)
            candidate = VerifiedLogin(
                kind="permanent",
                owner_account_id=owner.id,
                workspace_id=owner.workspace_id,
                credential_version=owner.credential_version,
            )
            old = await sessions.replace(candidate, None, "anonymous")
            live = await sessions.replace(candidate, None, "anonymous")
            async with pool.connection() as conn:
                await conn.execute(
                    "UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours',expires_at=clock_timestamp()-interval '1 hour' WHERE context_id=%s",
                    (old.info.context_id,),
                )
            await drain_cleanup(pool)
            assert (
                await sessions.resolve(live.token.get_secret_value())
            ).workspace_id == owner.workspace_id
            with psycopg.connect(db_url) as conn:
                assert conn.execute(
                    "SELECT count(*) FROM auth_sessions WHERE context_id=%s",
                    (old.info.context_id,),
                ).fetchone() == (0,)

    asyncio.run(scenario())
    assert permanent_counts(db_url) == before


def test_revoked_cleanup_nulls_parent_but_preserves_live_slot_until_exact_release(
    db_url, seeded_provider
):
    from app.auth_models import VerifiedLogin
    from app.repository.auth_sessions import SessionRepository
    from app.repository.demo_admission import release_demo_ai, reserve_demo_ai
    from app.repository.demo_control import set_demo_enabled
    from app.repository.workspaces import scoped_connection
    from app.session_cleanup import drain_cleanup

    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool)
            issued = await sessions.replace(
                VerifiedLogin(kind="demo"), None, "anonymous"
            )
            access = await sessions.resolve(issued.token.get_secret_value())
            async with scoped_connection(pool, access, demo_write=True) as conn:
                lease = await reserve_demo_ai(conn, access)
            await set_demo_enabled(pool, enabled=False)
            result = await drain_cleanup(pool)
            assert result.deleted == 1
            async with pool.connection() as conn:
                row = await (
                    await conn.execute(
                        "SELECT workspace_id,leased_until>clock_timestamp() AS occupied FROM demo_ai_slots WHERE slot_id=%s",
                        (lease.slot_id,),
                    )
                ).fetchone()
                assert row == {"workspace_id": None, "occupied": True}
            assert await release_demo_ai(pool, lease) is True

    asyncio.run(scenario())


def test_sql_wait_cannot_exceed_cleanup_deadline(db_url, seeded_provider):
    import time

    import pytest

    from app.database import DatabaseUnavailable
    from app.session_cleanup import drain_cleanup

    expired_demos(db_url, 2)
    with psycopg.connect(db_url) as blocker:
        blocker.execute("SELECT singleton FROM auth_demo_control FOR UPDATE")
        started = time.monotonic()

        async def scenario():
            async with create_pool(db_url) as pool:
                with pytest.raises(DatabaseUnavailable):
                    await drain_cleanup(pool, deadline_seconds=0.05)

        asyncio.run(scenario())
        assert time.monotonic() - started < 2
    with psycopg.connect(db_url) as conn:
        assert conn.execute(
            "SELECT count(*) FROM workspaces WHERE kind='demo'"
        ).fetchone() == (2,)


@pytest.mark.parametrize(
    "attempts,seconds", [(0, 60), (101, 60), (100, 0), (100, 60.1)]
)
def test_drain_rejects_unbounded_policy_before_database_work(attempts, seconds):
    from app.session_cleanup import drain_cleanup

    async def scenario():
        with pytest.raises(ValueError):
            await drain_cleanup(None, max_attempts=attempts, deadline_seconds=seconds)

    asyncio.run(scenario())
