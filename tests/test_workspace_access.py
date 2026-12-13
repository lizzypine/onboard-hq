"""Every business transaction checks current session ownership and validity."""

import asyncio

import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool
from tests.test_auth_sessions import no_baseline


def test_revoked_session_cannot_enter_scoped_transaction(db_url):
    from app.repository.auth_sessions import SessionRepository
    from app.repository.workspaces import scoped_connection
    from app.rules.auth import AuthenticationRequired

    async def scenario():
        async with create_pool(db_url) as pool:
            repo = SessionRepository(pool, initializer=no_baseline)
            issued = await repo.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await repo.resolve(issued.token.get_secret_value())
            await repo.logout(access)
            with pytest.raises(AuthenticationRequired):
                async with scoped_connection(pool, access):
                    pytest.fail("A revoked context entered business SQL")

    asyncio.run(scenario())


def test_single_connection_snapshot_checks_context_and_expiry(db_url):
    from app.repository.auth_sessions import SessionRepository
    from app.repository.workspaces import scoped_connection
    from app.rules.auth import AuthenticationRequired, SessionChanged

    async def scenario():
        async with create_pool(db_url) as pool:
            await pool.resize(0, 1)
            repo = SessionRepository(pool, initializer=no_baseline)
            issued = await repo.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await repo.resolve(issued.token.get_secret_value())
            async with scoped_connection(pool, access, repeatable_read=True) as conn:
                assert (await (await conn.execute("SELECT 42 AS value")).fetchone())[
                    "value"
                ] == 42
            async with pool.connection() as conn:
                await conn.execute(
                    "UPDATE auth_sessions SET created_at=clock_timestamp()-interval '2 hours',expires_at=clock_timestamp()-interval '1 hour' WHERE id=%s",
                    (access.session_id,),
                )
            with pytest.raises((AuthenticationRequired, SessionChanged)):
                async with scoped_connection(pool, access, repeatable_read=True):
                    pytest.fail("Expired context entered business SQL")

    asyncio.run(scenario())
