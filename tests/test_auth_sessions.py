"""Opaque sessions isolate retention and reject stale or revoked views."""

import asyncio
import hashlib
from uuid import uuid4

import psycopg
import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool


async def no_baseline(conn, workspace_id):
    return None


def test_demo_token_is_hashed_and_logout_removes_only_its_workspace(db_url):
    from app.repository.auth_sessions import SessionRepository
    from app.rules.auth import AuthenticationRequired

    async def scenario():
        async with create_pool(db_url) as pool:
            repo = SessionRepository(pool, initializer=no_baseline)
            a = await repo.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            b = await repo.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            token = a.token.get_secret_value()
            access = await repo.resolve(token)
            assert access.workspace_id != b.info.workspace_id
            async with pool.connection() as conn:
                row = await (
                    await conn.execute(
                        "SELECT token_digest FROM auth_sessions WHERE id=%s",
                        (access.session_id,),
                    )
                ).fetchone()
                assert (
                    bytes(row["token_digest"])
                    == hashlib.sha256(token.encode()).digest()
                )
            await repo.logout(access)
            with pytest.raises(AuthenticationRequired):
                await repo.resolve(token)
            assert (
                await repo.resolve(b.token.get_secret_value())
            ).workspace_id == b.info.workspace_id
            return a.info.workspace_id

    removed = asyncio.run(scenario())
    with psycopg.connect(db_url) as conn:
        assert (
            conn.execute("SELECT id FROM workspaces WHERE id=%s", (removed,)).fetchone()
            is None
        )


def test_owner_logout_keeps_workspace_and_other_sessions(db_url):
    from app.repository.auth_accounts import OwnerAccountRepository
    from app.repository.auth_sessions import SessionRepository
    from app.rules.auth import SessionChanged

    async def scenario():
        async with create_pool(db_url) as pool:
            owner = await OwnerAccountRepository(pool).create("owner", "hash")
            repo = SessionRepository(pool, initializer=no_baseline)
            candidate = VerifiedLogin(
                kind="permanent",
                owner_account_id=owner.id,
                workspace_id=owner.workspace_id,
                credential_version=1,
            )
            a = await repo.replace(candidate, None, "anonymous")
            b = await repo.replace(candidate, None, "anonymous")
            access = await repo.resolve(a.token.get_secret_value())
            with pytest.raises(SessionChanged):
                await repo.replace(candidate, access, str(uuid4()))
            await repo.logout(access)
            assert (
                await repo.resolve(b.token.get_secret_value())
            ).workspace_id == owner.workspace_id
            async with pool.connection() as conn:
                assert await (
                    await conn.execute(
                        "SELECT id FROM workspaces WHERE id=%s", (owner.workspace_id,)
                    )
                ).fetchone()

    asyncio.run(scenario())


def test_reset_invalidates_verified_login_candidate(db_url):
    from app.repository.auth_accounts import OwnerAccountRepository
    from app.repository.auth_sessions import SessionRepository
    from app.rules.auth import AuthenticationRequired

    async def scenario():
        async with create_pool(db_url) as pool:
            accounts = OwnerAccountRepository(pool)
            owner = await accounts.create("owner", "hash")
            candidate = VerifiedLogin(
                kind="permanent",
                owner_account_id=owner.id,
                workspace_id=owner.workspace_id,
                credential_version=1,
            )
            await accounts.reset_password("owner", "new-hash")
            with pytest.raises(AuthenticationRequired):
                await SessionRepository(pool).replace(candidate, None, "anonymous")

    asyncio.run(scenario())
