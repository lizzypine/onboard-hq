"""Each login copies the reviewed fixture, never mutable owner/provider data."""

import asyncio

import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.repository.catalog import CatalogRepository
from app.repository.providers import ProviderRepository
from db.seed import INITIAL_STATUSES


def test_demo_baselines_have_identical_values_and_independent_identity(db_url):
    from app.repository.auth_sessions import SessionRepository

    async def scenario():
        async with create_pool(db_url) as pool:
            await CatalogRepository(pool).ensure_version(
                "Dentist", list(INITIAL_STATUSES), template_version=1
            )
            sessions = SessionRepository(pool)
            a = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            b = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            records = []
            for issued in (a, b):
                access = await sessions.resolve(issued.token.get_secret_value())
                repo = ProviderRepository(pool, access)
                records.append(
                    await repo.get_provider((await repo.list_providers())[0].id)
                )
            assert records[0].id != records[1].id
            assert records[0].name == records[1].name == "Dr. Kekoa Ejemplo"
            assert {r.name: r.status for r in records[0].requirements} == {
                "Offer letter": "Signed",
                "Hawaii dental license": "Received",
                "Drug screening": "Scheduled",
                "State NED license": "Outstanding",
                "Insurance credentialing": "Pending",
            }

    asyncio.run(scenario())


@pytest.mark.parametrize("incompatible", [False, True])
def test_unconfigured_demo_catalog_rolls_back_every_login_row(db_url, incompatible):
    from app.auth_config import AuthConfigurationError
    from app.repository.auth_sessions import SessionRepository

    async def scenario():
        async with create_pool(db_url) as pool:
            if incompatible:
                await CatalogRepository(pool).ensure_version("Dentist", ["Synthetic incompatible item"], template_version=1)
            async with pool.connection() as conn:
                before = await (await conn.execute("SELECT count(*) AS n FROM workspaces")).fetchone()
            with pytest.raises(AuthConfigurationError):
                await SessionRepository(pool).replace(VerifiedLogin(kind="demo"), None, "anonymous")
            async with pool.connection() as conn:
                after = await (await conn.execute("SELECT count(*) AS n FROM workspaces")).fetchone()
                sessions = await (await conn.execute("SELECT count(*) AS n FROM auth_sessions")).fetchone()
                assert after == before and sessions["n"] == 0
    asyncio.run(scenario())
