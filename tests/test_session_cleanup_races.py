"""Concurrent and blocked cleanup never exceeds its bound or deletes live data."""

import asyncio

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.repository.auth_sessions import SessionRepository
from app.session_cleanup import cleanup_expired
from tests.test_auth_sessions import no_baseline


def test_cleanup_skips_locked_scope_and_concurrent_batches_delete_once(db_url):
    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool, initializer=no_baseline)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            async with pool.connection() as conn:
                await conn.execute("UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours',expires_at=clock_timestamp()-interval '1 hour'")
            async with pool.connection() as blocker:
                await blocker.execute("SELECT pg_advisory_xact_lock_shared(11002,%s)", (issued.info.workspace_id,))
                assert (await cleanup_expired(pool, batch_size=1)).demo_workspaces == 0
            results = await asyncio.gather(cleanup_expired(pool, batch_size=1), cleanup_expired(pool, batch_size=1))
            assert sum(r.demo_workspaces for r in results) == 1
            async with pool.connection() as conn:
                assert (await (await conn.execute("SELECT count(*) AS n FROM workspaces WHERE kind='permanent'")).fetchone())["n"] == 1
    asyncio.run(scenario())
