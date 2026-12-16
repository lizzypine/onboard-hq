"""Two permanent administrators share records, not session revocation."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.database import create_pool
from app.main import create_app
from app.repository.auth_accounts import OwnerAccountRepository
from app.repository.auth_sessions import SessionRepository
from app.repository.providers import ProviderRepository
from app.rules.auth import AuthenticationRequired
from app.session_cleanup import cleanup_expired
from tests.persistent_admin_fixtures import (
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
    PRIMARY_PASSWORD,
    PRIMARY_USERNAME,
    create_shared_admins,
    issue_permanent,
)
from tests.test_checklist_edits import edit_body, endpoint
from tests.test_login_http import ORIGIN, login, login_headers


@pytest.fixture
def permanent_client(db_url, seeded_provider, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("DEMO_AUTH_DISABLED", "false")
    with TestClient(create_app(), base_url=ORIGIN, follow_redirects=False) as client:
        yield client


def setup_accounts(url):
    async def scenario():
        async with create_pool(url) as pool:
            return await create_shared_admins(pool)
    return asyncio.run(scenario())


@pytest.mark.parametrize("username,password", [
    (PRIMARY_USERNAME, PRIMARY_PASSWORD), (ADMIN_USERNAME, ADMIN_PASSWORD),
])
def test_both_accounts_login_as_permanent_and_can_manage_sources(permanent_client, db_url, username, password):
    owners = setup_accounts(db_url)
    response = permanent_client.post("/auth/login", json={"username": username, "password": password}, headers=login_headers())
    assert response.status_code == 200, response.text
    info = response.json()
    assert info["kind"] == "permanent" and info["can_manage_sources"]
    assert info["workspace_id"] == owners[0].workspace_id == owners[1].workspace_id
    headers = {"X-Session-Context": info["context_id"], "X-Demo-Role": "manager"}
    assert permanent_client.get("/knowledge/review-options", headers=headers).status_code == 200
    assert permanent_client.get("/knowledge/review-options", headers=headers | {"X-Demo-Role": "proposer"}).status_code == 403


@pytest.mark.parametrize("selected", [0, 1])
def test_reset_revokes_only_selected_admin_and_preserves_shared_records(db_url, seeded_provider, selected):
    async def scenario():
        async with create_pool(db_url) as pool:
            owners = await create_shared_admins(pool)
            sessions = SessionRepository(pool)
            issued = [await issue_permanent(sessions, owner) for owner in owners]
            other = 1 - selected
            before = await ProviderRepository(pool, await sessions.resolve(issued[other].token.get_secret_value())).get_provider(seeded_provider.id)
            await OwnerAccountRepository(pool).reset_password(owners[selected].username, "synthetic-replacement-hash")
            with pytest.raises(AuthenticationRequired):
                await sessions.resolve(issued[selected].token.get_secret_value())
            live = await sessions.resolve(issued[other].token.get_secret_value())
            assert await ProviderRepository(pool, live).get_provider(seeded_provider.id) == before
            await sessions.logout(live)
            again = await issue_permanent(sessions, owners[other])
            assert await ProviderRepository(pool, await sessions.resolve(again.token.get_secret_value())).get_provider(seeded_provider.id) == before
    asyncio.run(scenario())


@pytest.mark.parametrize("selected", [0, 1])
def test_expiry_removes_session_without_deleting_shared_progress(db_url, seeded_provider, selected):
    async def scenario():
        async with create_pool(db_url) as pool:
            owners = await create_shared_admins(pool)
            sessions = SessionRepository(pool)
            issued = [await issue_permanent(sessions, owner) for owner in owners]
            async with pool.connection() as conn:
                await conn.execute(
                    """UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours',
                    expires_at=clock_timestamp()-interval '1 hour' WHERE context_id=%s""",
                    (issued[selected].info.context_id,),
                )
            result = await cleanup_expired(pool)
            assert result.owner_sessions == 1 and result.demo_workspaces == 0
            with pytest.raises(AuthenticationRequired):
                await sessions.resolve(issued[selected].token.get_secret_value())
            access = await sessions.resolve(issued[1-selected].token.get_secret_value())
            assert (await ProviderRepository(pool, access).get_provider(seeded_provider.id)).id == seeded_provider.id
            for owner in owners:
                assert await OwnerAccountRepository(pool).find(owner.username) == owner
    asyncio.run(scenario())


def test_same_workspace_account_switch_rejects_stale_context(permanent_client, db_url, seeded_provider):
    setup_accounts(db_url)
    primary = login(permanent_client, PRIMARY_USERNAME, PRIMARY_PASSWORD).json()
    headers = {"X-Session-Context": primary["context_id"]}
    before = permanent_client.get(f"/providers/{seeded_provider.id}", headers=headers).json()
    requirement = next(row for row in before["requirements"] if row["name"] == "Drug screening")
    frozen = edit_body(requirement)
    current = login(permanent_client, ADMIN_USERNAME, ADMIN_PASSWORD, primary["context_id"])
    assert current.status_code == 200
    admin = current.json()
    assert admin["workspace_id"] == primary["workspace_id"]
    assert admin["context_id"] != primary["context_id"]
    stale = permanent_client.post(
        endpoint(seeded_provider.id, requirement["id"]), json=frozen,
        headers=login_headers(primary["context_id"]) | {"X-Demo-Role": "manager"},
    )
    assert stale.status_code == 409
    assert permanent_client.get(f"/providers/{seeded_provider.id}", headers={"X-Session-Context": admin["context_id"]}).json() == before
    assert permanent_client.get("/auth/session").json()["context_id"] == admin["context_id"]
