"""Snapshot and concurrent replacement races fail before business SQL."""

import asyncio

import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.repository.auth_sessions import SessionRepository
from app.repository.workspaces import delete_demo_workspace, scoped_connection
from app.rules.auth import AuthenticationRequired, SessionChanged
from tests.test_auth_sessions import no_baseline


def test_snapshot_before_workspace_wait_cannot_read_deleted_session(db_url):
    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool, initializer=no_baseline)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(issued.token.get_secret_value())
            async def read():
                async with scoped_connection(pool, access, repeatable_read=True):
                    pytest.fail("Stale snapshot entered business SQL")
            async with pool.connection() as blocker:
                await blocker.execute("SELECT pg_advisory_xact_lock(11002,%s)", (access.workspace_id,))
                task = asyncio.create_task(read())
                async with asyncio.timeout(3):
                    while True:
                        async with pool.connection() as conn:
                            row = await (await conn.execute("SELECT EXISTS(SELECT FROM pg_locks WHERE locktype='advisory' AND classid=11002 AND objid=%s AND NOT granted) AS waiting", (access.workspace_id,))).fetchone()
                        if row["waiting"]:
                            break
                        await asyncio.sleep(0.01)
                await delete_demo_workspace(blocker, access.workspace_id)
            with pytest.raises((AuthenticationRequired, SessionChanged)):
                await asyncio.wait_for(task, 3)
    asyncio.run(scenario())


def test_concurrent_replacement_cannot_delete_the_winning_session(db_url):
    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool, initializer=no_baseline)
            first = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            prior = await sessions.resolve(first.token.get_secret_value())
            results = await asyncio.gather(*[
                sessions.replace(VerifiedLogin(kind="demo"), prior, str(prior.context_id)) for _ in range(2)
            ], return_exceptions=True)
            successes = [result for result in results if not isinstance(result, Exception)]
            assert len(successes) == 1
            assert any(isinstance(result, SessionChanged) for result in results)
            assert await sessions.resolve(successes[0].token.get_secret_value())
    asyncio.run(scenario())
