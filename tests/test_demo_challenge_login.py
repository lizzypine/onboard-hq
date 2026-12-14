"""Challenge verification precedes passwords and atomic demo admission."""

import asyncio
import hashlib
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.database import create_pool
from app.main import create_app
from tests.demo_fixtures import retained_demos
from tests.test_demo_auth import ORIGIN, PASSWORD


def challenge_configuration(monkeypatch, url):
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("DEMO_AUTH_DISABLED", "false")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("TURNSTILE_DISABLED", "false")
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "synthetic-site-key")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "synthetic-verification-secret")
    monkeypatch.setenv("TURNSTILE_EXPECTED_HOSTNAME", "testserver")


def login(client, token=None, *, username="demo", password=PASSWORD):
    body = {"username": username, "password": password}
    if token is not None:
        body["turnstile_token"] = token
    return client.post(
        "/auth/login",
        json=body,
        headers={
            "Origin": ORIGIN,
            "X-Onboard-Request": "1",
            "X-Session-Context": "anonymous",
        },
    )


def mock_verification(monkeypatch, response=None):
    from app.turnstile import verify_turnstile

    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200,
            json=response
            or {"success": True, "hostname": "testserver", "action": "demo_login"},
        )

    async def mocked(token, settings):
        return await verify_turnstile(
            token, settings, transport=httpx.MockTransport(handler)
        )

    monkeypatch.setattr("app.auth.verify_turnstile", mocked)
    return calls


def test_direct_demo_login_requires_challenge(monkeypatch, db_url, seeded_provider):
    challenge_configuration(monkeypatch, db_url)
    before = retained_demos(db_url)
    with TestClient(create_app(), base_url=ORIGIN) as client:
        response = login(client)
        assert response.status_code == 400
        assert "set-cookie" not in response.headers
    assert retained_demos(db_url) == before


def test_success_stores_only_digest_and_replay_cannot_create_second_workspace(
    monkeypatch, db_url, seeded_provider
):
    challenge_configuration(monkeypatch, db_url)
    calls = mock_verification(monkeypatch)
    token = "synthetic-challenge-token"
    for expected in (200, 400):
        with TestClient(create_app(), base_url=ORIGIN) as client:
            response = login(client, token)
            assert response.status_code == expected, response.text
    assert len(calls) == 2
    assert retained_demos(db_url) == 1
    with psycopg.connect(db_url) as conn:
        assert conn.execute(
            "SELECT token_digest FROM demo_challenge_claims"
        ).fetchall() == [(hashlib.sha256(token.encode()).digest(),)]


@pytest.mark.parametrize(
    "result",
    [
        {"success": False, "error-codes": ["timeout-or-duplicate"]},
        {"success": True, "hostname": "wrong.invalid", "action": "demo_login"},
        {"success": True, "hostname": "testserver", "action": "other"},
    ],
)
def test_rejected_challenge_creates_no_session_or_usage(
    monkeypatch, db_url, seeded_provider, result, caplog
):
    challenge_configuration(monkeypatch, db_url)
    mock_verification(monkeypatch, result)
    token = "private-synthetic-challenge"
    with TestClient(create_app(), base_url=ORIGIN) as client:
        response = login(client, token)
        assert response.status_code == 400
        assert token not in response.text + caplog.text
    assert retained_demos(db_url) == 0
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT count(*) FROM demo_usage").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM auth_sessions").fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM demo_challenge_claims"
        ).fetchone() == (0,)


def test_two_clients_cannot_claim_same_verified_token(
    monkeypatch, db_url, seeded_provider
):
    challenge_configuration(monkeypatch, db_url)
    mock_verification(monkeypatch)
    with (
        TestClient(create_app(), base_url=ORIGIN) as one,
        TestClient(create_app(), base_url=ORIGIN) as two,
        ThreadPoolExecutor(max_workers=2) as workers,
    ):
        responses = list(
            workers.map(lambda c: login(c, "synthetic-same-token"), [one, two])
        )
    assert sorted(r.status_code for r in responses) == [200, 400]
    assert retained_demos(db_url) == 1


def test_shared_login_limit_precedes_verification(monkeypatch, db_url, seeded_provider):
    challenge_configuration(monkeypatch, db_url)
    calls = mock_verification(monkeypatch)
    with psycopg.connect(db_url) as conn:
        conn.execute(
            "INSERT INTO auth_login_windows(bucket,window_start,attempts) VALUES ('demo',date_trunc('minute',clock_timestamp()),30)"
        )
    with TestClient(create_app(), base_url=ORIGIN) as client:
        assert login(client, "synthetic-new-token").status_code == 429
    assert calls == []
    assert retained_demos(db_url) == 0


@pytest.mark.parametrize("environment", ["development", "production"])
def test_owner_login_never_loads_challenge_configuration_or_verifies(
    monkeypatch, db_url, seeded_provider, environment
):
    from app.passwords import hash_owner_password
    from app.repository.auth_accounts import OwnerAccountRepository

    async def prepare():
        async with create_pool(db_url) as pool:
            encoded = await hash_owner_password(SecretStr(PASSWORD))
            await OwnerAccountRepository(pool).create("owner", encoded)

    asyncio.run(prepare())
    challenge_configuration(monkeypatch, db_url)
    monkeypatch.delenv("TURNSTILE_SECRET_KEY")
    monkeypatch.setenv("APP_ENV", environment)

    async def forbidden(*args):
        raise AssertionError("Owner login cannot contact challenge service")

    monkeypatch.setattr("app.auth.verify_turnstile", forbidden)
    with TestClient(create_app(), base_url=ORIGIN) as client:
        response = login(client, username="owner")
        assert response.status_code == 200, response.text
        assert response.json()["kind"] == "permanent"
    assert retained_demos(db_url) == 0


def test_replay_digest_capacity_and_expired_pruning(
    monkeypatch, db_url, seeded_provider
):
    challenge_configuration(monkeypatch, db_url)
    mock_verification(monkeypatch)
    with psycopg.connect(db_url) as conn:
        conn.execute(
            "INSERT INTO demo_challenge_claims(token_digest,expires_at) SELECT sha256(convert_to(n::text,'UTF8')),clock_timestamp()+interval '5 minutes' FROM generate_series(1,180) n"
        )
    with TestClient(create_app(), base_url=ORIGIN) as client:
        assert login(client, "synthetic-capacity-token").status_code == 503
    assert retained_demos(db_url) == 0
    with psycopg.connect(db_url) as conn:
        conn.execute(
            "UPDATE demo_challenge_claims SET expires_at=clock_timestamp()-interval '1 second' WHERE token_digest=(SELECT token_digest FROM demo_challenge_claims LIMIT 1)"
        )
    with TestClient(create_app(), base_url=ORIGIN) as client:
        assert login(client, "synthetic-fresh-token").status_code == 200
    with psycopg.connect(db_url) as conn:
        assert conn.execute(
            "SELECT count(*) FROM demo_challenge_claims"
        ).fetchone() == (180,)


def test_failed_initialization_rolls_back_digest_workspace_and_usage(
    monkeypatch, db_url, seeded_provider
):
    challenge_configuration(monkeypatch, db_url)
    mock_verification(monkeypatch)

    async def broken(*args):
        raise RuntimeError("Synthetic initialization failure")

    monkeypatch.setattr(
        "app.repository.auth_sessions.SessionRepository._initialize", broken
    )
    with TestClient(
        create_app(), base_url=ORIGIN, raise_server_exceptions=False
    ) as client:
        assert login(client, "synthetic-rollback-token").status_code == 500
    assert retained_demos(db_url) == 0
    with psycopg.connect(db_url) as conn:
        assert conn.execute(
            "SELECT count(*) FROM demo_challenge_claims"
        ).fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM demo_usage").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM auth_sessions").fetchone() == (0,)


def test_invalid_challenge_precedes_password_comparison(
    monkeypatch, db_url, seeded_provider
):
    challenge_configuration(monkeypatch, db_url)
    mock_verification(monkeypatch, {"success": False})

    def forbidden(*args):
        raise AssertionError("Invalid challenges cannot start password comparison")

    monkeypatch.setattr("app.auth.secrets.compare_digest", forbidden)
    with TestClient(create_app(), base_url=ORIGIN) as client:
        assert login(client, "synthetic-invalid-token").status_code == 400


def test_oversized_token_is_generic_and_never_verified(
    monkeypatch, db_url, seeded_provider
):
    challenge_configuration(monkeypatch, db_url)
    calls = mock_verification(monkeypatch)
    token = "private-synthetic-token-" * 100
    with TestClient(create_app(), base_url=ORIGIN) as client:
        response = login(client, token)
        assert response.status_code == 422
        assert token not in response.text
    assert calls == []
    assert retained_demos(db_url) == 0
