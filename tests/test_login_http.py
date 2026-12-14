"""Actual cookie login, stale-view, cross-site and retention boundaries."""

import asyncio
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.database import create_pool
from app.main import create_app
from tests.auth_fixtures import mocked_login_challenge

ORIGIN = "https://testserver"
DEMO_PASSWORD = "synthetic-demo-password"


def login_headers(context="anonymous"):
    return {"Origin": ORIGIN, "X-Onboard-Request": "1", "X-Session-Context": context}


@pytest.fixture
def protected(db_url, seeded_provider, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("DEMO_AUTH_DISABLED", "false")
    monkeypatch.setenv("DEMO_PASSWORD", DEMO_PASSWORD)
    mocked_login_challenge(monkeypatch)
    with TestClient(create_app(), base_url=ORIGIN, follow_redirects=False) as client:
        yield client


def login(client, username="demo", password=DEMO_PASSWORD, context="anonymous"):
    return client.post("/auth/login", json={"username": username, "password": password, "turnstile_token": "synthetic-login-" + str(uuid4())}, headers=login_headers(context))


def create_owner(url):
    from app.passwords import hash_owner_password
    from app.repository.auth_accounts import OwnerAccountRepository

    async def scenario():
        async with create_pool(url) as pool:
            await OwnerAccountRepository(pool).create("personal", await hash_owner_password(SecretStr("synthetic personal password")))
    asyncio.run(scenario())


def test_shared_login_and_demo_cookie_protect_private_data(protected, seeded_provider):
    assert protected.get("/login").status_code == 200
    assert protected.get("/").status_code == 303
    assert protected.get("/providers").status_code == 401
    assert protected.get("/providers", auth=("demo", DEMO_PASSWORD)).status_code == 401
    response = login(protected)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["kind"] == "demo" and not data["can_manage_sources"]
    assert DEMO_PASSWORD not in response.text
    assert "Secure" in response.headers["set-cookie"] and "HttpOnly" in response.headers["set-cookie"]
    assert protected.get("/providers").status_code == 409
    headers = {"X-Session-Context": data["context_id"]}
    records = protected.get("/providers", headers=headers).json()
    assert len(records) == 1 and records[0]["id"] != seeded_provider.id
    assert protected.get(f"/providers/{seeded_provider.id}", headers=headers).status_code == 404
    assert protected.get("/").headers["cache-control"] == "no-store"


def test_demo_to_owner_switch_rejects_stale_view_and_keeps_owner_records(protected, db_url, seeded_provider):
    create_owner(db_url)
    demo = login(protected).json()
    owner = login(protected, "personal", "synthetic personal password", demo["context_id"])
    assert owner.status_code == 200, owner.text
    current = owner.json()
    assert current["kind"] == "permanent" and current["can_manage_sources"]
    assert protected.get("/providers", headers={"X-Session-Context": demo["context_id"]}).status_code == 409
    assert protected.post("/auth/logout", json={}, headers=login_headers(demo["context_id"])).status_code == 409
    assert protected.get("/auth/session").json()["context_id"] == current["context_id"]
    assert protected.post("/auth/logout", json={}, headers=login_headers(current["context_id"])).status_code == 200
    assert login(protected, "personal", "synthetic personal password").status_code == 200
    current = protected.get("/auth/session").json()
    records = protected.get("/providers", headers={"X-Session-Context": current["context_id"]}).json()
    assert [p["id"] for p in records] == [seeded_provider.id]


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://foreign.test", "X-Onboard-Request": "1", "X-Session-Context": "anonymous"}])
def test_cross_site_login_is_rejected_without_cookie(protected, headers):
    response = protected.post("/auth/login", json={"username": "demo", "password": DEMO_PASSWORD}, headers=headers)
    assert response.status_code == 403 and "set-cookie" not in response.headers


def test_credential_validation_never_echoes_input(protected):
    response = protected.post("/auth/login", json={"username": "demo", "password": {"secret": "synthetic-never-echo"}}, headers=login_headers())
    assert response.status_code == 422
    assert "synthetic-never-echo" not in response.text


def test_demo_manager_cannot_use_source_admin_routes(protected):
    context = login(protected).json()["context_id"]
    headers = {"X-Session-Context": context, "X-Demo-Role": "manager"}
    assert protected.get("/knowledge/review-options", headers=headers).status_code == 403
    assert protected.get("/knowledge/documents", headers=headers).status_code == 200


def test_owner_remains_available_without_configured_demo_password(protected, db_url, monkeypatch):
    create_owner(db_url)
    monkeypatch.delenv("DEMO_PASSWORD")
    assert login(protected, "personal", "synthetic personal password").status_code == 200
