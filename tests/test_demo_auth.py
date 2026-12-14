"""The shared demo gate protects routing, static files, and model entry points."""

import base64
import secrets

import pytest
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "synthetic-classroom-password"
ORIGIN = "https://testserver"

def sign_in(client, username="demo", password=PASSWORD, *, turnstile_token=None):
    body = {"username": username, "password": password}
    if turnstile_token is not None:
        body["turnstile_token"] = turnstile_token
    return client.post("/auth/login", json=body,
        headers={"Origin": ORIGIN, "X-Onboard-Request": "1", "X-Session-Context": "anonymous"})



@pytest.fixture
def protected_client(monkeypatch, db_url, seeded_provider):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("DEMO_AUTH_DISABLED", "false")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    with TestClient(create_app(), base_url=ORIGIN, follow_redirects=False) as client:
        yield client


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/"),
        ("GET", "/static/onboarding.js"),
        ("GET", "/static/favicon.svg/private"),
        ("GET", "/providers"),
        ("GET", "/docs"),
        ("GET", "/openapi.json"),
        ("POST", "/updates/analyze"),
        ("POST", "/qa/ask"),
        ("POST", "/providers"),
        ("GET", "/unknown"),
        ("OPTIONS", "/providers"),
    ],
)
def test_missing_credentials_block_every_application_surface(
    protected_client, method, path
):
    response = protected_client.request(method, path, content=b"invalid JSON")
    assert response.status_code == (303 if path == "/" else 401)
    assert "www-authenticate" not in response.headers
    assert PASSWORD not in response.text


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_login_favicon_is_public_without_exposing_private_assets(protected_client, method):
    response = protected_client.request(method, "/static/favicon.svg?v=plumeria-1")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert protected_client.get("/static/onboarding.js").status_code == 401
    assert protected_client.get("/static/other.svg").status_code == 401


@pytest.mark.parametrize(
    "credentials",
    [("other", PASSWORD), ("demo", "wrong"), ("", ""), ("DEMO", PASSWORD)],
)
def test_incorrect_credentials_are_challenged(protected_client, credentials, caplog):
    response = sign_in(protected_client, *credentials)
    assert response.status_code == 401
    assert "www-authenticate" not in response.headers
    assert PASSWORD not in response.text + caplog.text
    token = base64.b64encode(f"{credentials[0]}:{credentials[1]}".encode()).decode()
    assert token not in response.text + caplog.text


@pytest.mark.parametrize(
    "authorization",
    [
        "Bearer token",
        "Basic !!!",
        "Basic ZGVtbw==",
        "Basic /w==",
        "Basic",
        "Basic ZGVtbzo=extra",
    ],
)
def test_malformed_credentials_are_challenged(protected_client, authorization):
    response = protected_client.get("/providers", headers={"Authorization": authorization})
    assert response.status_code == 401
    assert "www-authenticate" not in response.headers


def test_correct_credentials_reach_frontend_static_and_api(protected_client):
    result = sign_in(protected_client)
    assert result.status_code == 200
    assert protected_client.get("/").status_code == 200
    assert protected_client.get("/static/favicon.svg").status_code == 200
    assert protected_client.get("/openapi.json").status_code == 200
    response = protected_client.post("/qa/ask", json={}, headers={"Origin": ORIGIN,
        "X-Onboard-Request": "1", "X-Session-Context": result.json()["context_id"]})
    assert response.status_code == 422


@pytest.mark.parametrize("password", [None, "", "   "])
@pytest.mark.parametrize("environment", ["production", "staging", "", "development"])
def test_unconfigured_password_disables_demo_login(protected_client, monkeypatch, password, environment):
    monkeypatch.setenv("APP_ENV", environment)
    if password is None:
        monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("DEMO_PASSWORD", password)
    response = sign_in(protected_client, password="")
    assert response.status_code == 503
    assert PASSWORD not in response.text


@pytest.mark.parametrize("environment", [None, "development", " DEVELOPMENT "])
def test_explicit_development_opt_out(monkeypatch, environment):
    if environment is None:
        monkeypatch.delenv("APP_ENV", raising=False)
    else:
        monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.setenv("DEMO_AUTH_DISABLED", " TRUE ")
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    assert TestClient(create_app()).get("/").status_code == 200


@pytest.mark.parametrize(
    "environment", ["production", " PRODUCTION ", "staging", "", "typo"]
)
def test_development_opt_out_cannot_disable_production_auth(monkeypatch, environment):
    monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.setenv("DEMO_AUTH_DISABLED", "true")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    assert TestClient(create_app()).get("/providers").status_code == 401


def test_public_health_check_is_minimal_even_without_password(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    client = TestClient(create_app())
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "www-authenticate" not in response.headers
    assert client.head("/healthz").status_code == 200


@pytest.mark.parametrize(
    "method,path",
    [("POST", "/healthz"), ("GET", "/healthz/"), ("GET", "/healthz/providers")],
)
def test_health_exception_does_not_cover_other_paths_or_methods(
    protected_client, method, path
):
    assert protected_client.request(method, path).status_code == 401


def test_password_is_exact_and_supports_utf8_and_colons(protected_client, monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", " demo:pássword ")
    assert sign_in(protected_client, password=" demo:pássword ").status_code == 200
    protected_client.cookies.clear()
    assert sign_in(protected_client, password="demo:password").status_code == 401


def test_authenticated_streaming_response_is_preserved(protected_client):
    async def chunks():
        yield b"first\n"
        yield b"second\n"

    protected_client.app.add_api_route(
        "/test-stream", lambda: StreamingResponse(chunks())
    )
    assert sign_in(protected_client).status_code == 200
    response = protected_client.get("/test-stream")
    assert response.status_code == 200
    assert response.content == b"first\nsecond\n"


def test_both_credentials_use_constant_time_comparison(protected_client, monkeypatch):
    original = secrets.compare_digest
    comparisons = []
    def observe(left, right):
        comparisons.append((left, right))
        return original(left, right)
    monkeypatch.setattr(secrets, "compare_digest", observe)
    assert sign_in(protected_client, password="wrong").status_code == 401
    assert (b"demo", b"demo") in comparisons
    assert (b"wrong", PASSWORD.encode()) in comparisons


def test_basic_header_with_multiple_separator_spaces_cannot_bypass_login(protected_client):
    token = base64.b64encode(f"demo:{PASSWORD}".encode()).decode()
    assert protected_client.get("/providers", headers={"Authorization": f"bAsIc  {token}"}).status_code == 401
