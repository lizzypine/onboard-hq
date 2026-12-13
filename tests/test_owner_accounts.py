"""Private account creation and recovery preserve permanent data."""

import asyncio
from uuid import uuid4

import psycopg
import pytest
from pydantic import SecretStr

from app.database import create_pool


def test_private_create_binds_existing_data_and_rejects_second_owner(db_url):
    from app.passwords import hash_owner_password, verify_owner_password
    from app.repository.auth_accounts import OwnerAccountRepository

    async def scenario():
        async with create_pool(db_url) as pool:
            repo = OwnerAccountRepository(pool)
            encoded = await hash_owner_password(SecretStr("synthetic owner password"))
            owner = await repo.create("Owner.Name", encoded)
            assert owner.username == "owner.name"
            assert await verify_owner_password(
                SecretStr("synthetic owner password"),
                owner.password_hash.get_secret_value(),
            )
            with pytest.raises(ValueError):
                await repo.create("second", encoded)
            assert (await repo.find("owner.name")).id == owner.id

    asyncio.run(scenario())


def test_reset_revokes_all_owner_sessions_without_deleting_data(db_url):
    from app.repository.auth_accounts import OwnerAccountRepository

    async def scenario():
        async with create_pool(db_url) as pool:
            repo = OwnerAccountRepository(pool)
            owner = await repo.create("owner", "synthetic-first-hash")
            async with pool.connection() as conn:
                for _ in range(2):
                    await conn.execute(
                        """INSERT INTO auth_sessions(workspace_id,workspace_kind,owner_account_id,
                        credential_version,token_digest,expires_at)
                        VALUES (%s,'permanent',%s,1,%s,clock_timestamp()+interval '1 hour')""",
                        (owner.workspace_id, owner.id, uuid4().bytes + uuid4().bytes),
                    )
            await repo.reset_password("owner", "synthetic-second-hash")
            current = await repo.find("owner")
            assert current.credential_version == 2
            assert current.workspace_id == owner.workspace_id
            assert current.password_hash.get_secret_value() == "synthetic-second-hash"

    asyncio.run(scenario())
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT count(*) FROM auth_sessions").fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM workspaces WHERE kind='permanent'"
        ).fetchone() == (1,)


def test_concurrent_private_create_commits_one_owner(db_url):
    from app.repository.auth_accounts import OwnerAccountRepository

    async def scenario():
        async with create_pool(db_url) as pool:
            repo = OwnerAccountRepository(pool)
            results = await asyncio.gather(
                repo.create("first", "hash"),
                repo.create("second", "hash"),
                return_exceptions=True,
            )
            assert sum(not isinstance(item, Exception) for item in results) == 1
            assert sum(isinstance(item, ValueError) for item in results) == 1

    asyncio.run(scenario())
