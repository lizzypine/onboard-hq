"""Generation checks reject revoked access even after a waiting RR snapshot."""

import asyncio

import psycopg
import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.repository.auth_accounts import OwnerAccountRepository
from app.repository.auth_sessions import SessionRepository
from app.repository.demo_control import set_demo_enabled
from app.repository.workspaces import scoped_connection
from app.rules.auth import AuthenticationRequired, SessionChanged
from tests.demo_fixtures import demo_control_exists, disable_demo, enable_demo
from tests.test_auth_sessions import no_baseline


def test_disabled_demo_refuses_new_login(db_url):
    disable_demo(db_url)
    async def scenario():
        async with create_pool(db_url) as pool:
            with pytest.raises(AuthenticationRequired):
                await SessionRepository(pool, initializer=no_baseline).replace(VerifiedLogin(kind="demo"), None, "anonymous")
    asyncio.run(scenario())


def test_disable_enable_never_revives_demo_and_preserves_owner(db_url):
    enable_demo(db_url)

    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool, initializer=no_baseline)
            owner = await OwnerAccountRepository(pool).create("synthetic.owner", "synthetic-hash")
            owner_session = await sessions.replace(VerifiedLogin(kind="permanent", owner_account_id=owner.id, credential_version=1, workspace_id=owner.workspace_id), None, "anonymous")
            demo = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(demo.token.get_secret_value())
            disable_demo(db_url)
            with pytest.raises(AuthenticationRequired):
                await sessions.resolve(demo.token.get_secret_value())
            with pytest.raises(AuthenticationRequired):
                async with scoped_connection(pool, access):
                    pytest.fail("Revoked demo reached business SQL")
            assert await sessions.resolve(owner_session.token.get_secret_value())
            enable_demo(db_url)
            with pytest.raises(AuthenticationRequired):
                await sessions.resolve(demo.token.get_secret_value())
            assert await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
    asyncio.run(scenario())


def test_revocation_wins_after_rr_snapshot_wait(db_url):
    enable_demo(db_url)
    with psycopg.connect(db_url) as conn:
        assert demo_control_exists(conn), "Generation control is missing"

    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool, initializer=no_baseline)
            demo = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(demo.token.get_secret_value())

            async def read():
                async with scoped_connection(pool, access, repeatable_read=True):
                    pytest.fail("Old RR snapshot entered business SQL")

            async with pool.connection() as blocker:
                await blocker.execute("SELECT pg_advisory_xact_lock(11004,0)")
                task = asyncio.create_task(read())
                async with asyncio.timeout(3):
                    while True:
                        async with pool.connection() as conn:
                            waiting = await (await conn.execute("SELECT EXISTS(SELECT FROM pg_locks WHERE locktype='advisory' AND classid=11004 AND objid=0 AND NOT granted) AS waiting")).fetchone()
                        if waiting["waiting"]:
                            break
                        await asyncio.sleep(0.01)
                await blocker.execute("UPDATE auth_demo_control SET enabled=false,generation=generation+1")
            with pytest.raises((AuthenticationRequired, SessionChanged)):
                await asyncio.wait_for(task, 3)
    asyncio.run(scenario())


def test_operator_control_changes_generation_without_reviving_old_sessions(db_url):
    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool, initializer=no_baseline)
            old = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            assert await set_demo_enabled(pool, enabled=False) == 2
            with pytest.raises(AuthenticationRequired):
                await sessions.resolve(old.token.get_secret_value())
            assert await set_demo_enabled(pool, enabled=True) == 2
            with pytest.raises(AuthenticationRequired):
                await sessions.resolve(old.token.get_secret_value())
            fresh = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            assert (await sessions.resolve(fresh.token.get_secret_value())).demo_generation == 2
    asyncio.run(scenario())
