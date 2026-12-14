"""Workspace admission is shared, bounded, atomic, and independent of roles."""

import asyncio

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.main import create_app
from app.repository.auth_sessions import SessionRepository
from tests.demo_fixtures import (
    demo_control_exists,
    enable_demo,
    fill_demos,
    retained_demos,
)
from tests.test_auth_sessions import no_baseline
from tests.test_demo_auth import ORIGIN, PASSWORD, sign_in


def test_fiftieth_workspace_admitted_fifty_first_rejected(monkeypatch, db_url, seeded_provider):
    enable_demo(db_url)
    with psycopg.connect(db_url) as conn:
        fill_demos(conn, 49)
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("DEMO_AUTH_DISABLED", "false")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    with TestClient(create_app(), base_url=ORIGIN) as first:
        assert sign_in(first).status_code == 200
    with TestClient(create_app(), base_url=ORIGIN) as second:
        response = sign_in(second)
        assert response.status_code == 503
        assert response.json()["code"] == "demo_capacity"
        assert response.headers["Retry-After"] == "60"
        assert "set-cookie" not in response.headers
    assert retained_demos(db_url) == 50


def test_replacement_reuses_only_its_own_committed_slot(db_url):
    enable_demo(db_url)

    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool, initializer=no_baseline)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            prior = await sessions.resolve(issued.token.get_secret_value())
            with psycopg.connect(db_url) as conn:
                fill_demos(conn, 49)
            replacement = await sessions.replace(VerifiedLogin(kind="demo"), prior, str(prior.context_id))
            assert replacement.info.workspace_id != prior.workspace_id
            assert retained_demos(db_url) == 50
            async with pool.connection() as conn:
                assert await (await conn.execute("SELECT to_regclass('demo_usage') IS NOT NULL AS installed")).fetchone() == {"installed": True}
                assert await (await conn.execute("SELECT count(*) AS count FROM demo_usage WHERE workspace_id=%s", (prior.workspace_id,))).fetchone() == {"count": 0}
    asyncio.run(scenario())


def test_two_pools_cannot_exceed_shared_workspace_capacity(db_url):
    enable_demo(db_url)
    with psycopg.connect(db_url) as conn:
        fill_demos(conn, 49)

    async def scenario():
        async with create_pool(db_url) as one, create_pool(db_url) as two:
            outcomes = await asyncio.gather(*[SessionRepository(pool, initializer=no_baseline).replace(VerifiedLogin(kind="demo"), None, "anonymous") for pool in (one, two)], return_exceptions=True)
            assert sum(not isinstance(result, Exception) for result in outcomes) == 1
            assert retained_demos(db_url) == 50
    asyncio.run(scenario())


def test_failed_baseline_rolls_back_all_admission(db_url):
    enable_demo(db_url)

    async def broken(conn, workspace_id):
        raise RuntimeError("Synthetic baseline initialization failed")

    async def scenario():
        async with create_pool(db_url) as pool:
            with pytest.raises(RuntimeError, match="Synthetic baseline"):
                await SessionRepository(pool, initializer=broken).replace(VerifiedLogin(kind="demo"), None, "anonymous")
    asyncio.run(scenario())
    assert retained_demos(db_url) == 0
    with psycopg.connect(db_url) as conn:
        assert demo_control_exists(conn), "Admission control is missing"
        assert conn.execute("SELECT count(*) FROM demo_usage").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM auth_sessions").fetchone() == (0,)


def test_sample_provider_consumes_capacity_and_session_generation_is_immutable(db_url, seeded_provider):
    async def scenario():
        async with create_pool(db_url) as pool:
            return await SessionRepository(pool).replace(VerifiedLogin(kind="demo"), None, "anonymous")
    issued = asyncio.run(scenario())
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT providers_count FROM demo_usage WHERE workspace_id=%s", (issued.info.workspace_id,)).fetchone() == (1,)
        assert conn.execute("SELECT demo_generation FROM auth_sessions WHERE workspace_id=%s", (issued.info.workspace_id,)).fetchone() == (1,)
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("UPDATE auth_sessions SET demo_generation=2 WHERE workspace_id=%s", (issued.info.workspace_id,))
