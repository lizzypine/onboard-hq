"""Private fixed-name provisioning cannot reset or replace shared owner data."""

import asyncio

import psycopg
import pytest

from app.database import create_pool
from app.repository.auth_accounts import OwnerAccountRepository
from app.rules.auth import normalize_owner_username

ADMIN = "demo-persistent-storage"


def test_persistent_administrator_requires_primary(db_url):
    async def scenario():
        async with create_pool(db_url) as pool:
            repo = OwnerAccountRepository(pool)
            with pytest.raises(ValueError, match="primary"):
                await repo.create_persistent_admin("synthetic-admin-hash")
            assert await repo.find(ADMIN) is None
    asyncio.run(scenario())
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT count(*) FROM owner_accounts").fetchone() == (0,)


def test_fixed_administrator_shares_primary_workspace_without_resetting_data(db_url, seeded_provider):
    with psycopg.connect(db_url) as conn:
        before = conn.execute("SELECT id,status,version FROM requirements ORDER BY id").fetchall()
    async def scenario():
        async with create_pool(db_url) as pool:
            repo = OwnerAccountRepository(pool)
            primary = await repo.create("lizzypine", "synthetic-primary-hash")
            admin = await repo.create_persistent_admin("synthetic-admin-hash")
            assert admin.username == ADMIN
            assert primary.id != admin.id
            assert primary.workspace_id == admin.workspace_id
            assert primary.password_hash.get_secret_value() == "synthetic-primary-hash"
            assert admin.password_hash.get_secret_value() == "synthetic-admin-hash"
            assert await repo.find("lizzypine") == primary
    asyncio.run(scenario())
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT id,status,version FROM requirements ORDER BY id").fetchall() == before
        assert conn.execute("SELECT id FROM providers").fetchall() == [(seeded_provider.id,)]
        assert conn.execute("SELECT account_kind,username FROM owner_accounts ORDER BY id").fetchall() == [
            ("primary", "lizzypine"), ("persistent_demo_admin", ADMIN),
        ]


def test_primary_creation_cannot_claim_reserved_admin_name(db_url):
    assert normalize_owner_username(" Demo-Persistent-Storage ") == ADMIN
    async def scenario():
        async with create_pool(db_url) as pool:
            repo = OwnerAccountRepository(pool)
            with pytest.raises(ValueError, match="reserved"):
                await repo.create(" Demo-Persistent-Storage ", "synthetic-hash")
    asyncio.run(scenario())
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT count(*) FROM owner_accounts").fetchone() == (0,)


def test_duplicate_and_concurrent_admin_creation_preserve_existing_credentials(db_url):
    async def scenario():
        async with create_pool(db_url) as pool:
            repo = OwnerAccountRepository(pool)
            primary = await repo.create("lizzypine", "primary-hash")
            outcomes = await asyncio.gather(
                repo.create_persistent_admin("admin-hash-a"),
                repo.create_persistent_admin("admin-hash-b"),
                return_exceptions=True,
            )
            successes = [item for item in outcomes if not isinstance(item, Exception)]
            assert len(successes) == 1
            assert sum(isinstance(item, ValueError) for item in outcomes) == 1
            saved = await repo.find(ADMIN)
            assert saved == successes[0]
            with pytest.raises(ValueError, match="already exists"):
                await repo.create_persistent_admin("replacement-hash")
            assert await repo.find(ADMIN) == saved
            assert await repo.find("lizzypine") == primary
    asyncio.run(scenario())
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT count(*) FROM owner_accounts").fetchone() == (2,)


def test_second_arbitrary_primary_is_still_rejected(db_url):
    async def scenario():
        async with create_pool(db_url) as pool:
            repo = OwnerAccountRepository(pool)
            primary = await repo.create("lizzypine", "primary-hash")
            await repo.create_persistent_admin("admin-hash")
            with pytest.raises(ValueError, match="already exists"):
                await repo.create("third", "third-hash")
            assert await repo.find("third") is None
            assert await repo.find("lizzypine") == primary
    asyncio.run(scenario())
