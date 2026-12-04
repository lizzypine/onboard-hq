"""The shared demo gate protects routing, static files, and model entry points."""

import base64
import secrets

import pytest
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "synthetic-classroom-password"


@pytest.fixture
def protected_client(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("DEMO_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    return TestClient(create_app())


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/"),
        ("GET", "/static/onboarding.js"),
        ("GET", "/static/favicon.svg"),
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
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith('Basic realm="')
    assert PASSWORD not in response.text


@pytest.mark.parametrize(
    "credentials",
    [("other", PASSWORD), ("demo", "wrong"), ("", ""), ("DEMO", PASSWORD)],
)
def test_incorrect_credentials_are_challenged(protected_client, credentials, caplog):
    response = protected_client.get("/", auth=credentials)
    assert response.status_code == 401
    assert "Basic" in response.headers["www-authenticate"]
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
    response = protected_client.get("/", headers={"Authorization": authorization})
    assert response.status_code == 401
    assert "Basic" in response.headers["www-authenticate"]


def test_correct_credentials_reach_frontend_static_and_api(protected_client):
    protected_client.auth = ("demo", PASSWORD)
    assert protected_client.get("/").status_code == 200
    assert protected_client.get("/static/favicon.svg").status_code == 200
    assert protected_client.get("/openapi.json").status_code == 200
    response = protected_client.post("/qa/ask", json={})
    assert response.status_code == 503
    assert response.json()["detail"] == "Database is not configured."


@pytest.mark.parametrize("password", [None, "", "   "])
@pytest.mark.parametrize("environment", ["production", "staging", "", "development"])
def test_unconfigured_password_blocks_access(monkeypatch, password, environment):
    monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.delenv("DEMO_AUTH_DISABLED", raising=False)
    if password is None:
        monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("DEMO_PASSWORD", password)
    response = TestClient(create_app()).get("/", auth=("demo", ""))
    assert response.status_code == 503
    assert response.json() == {"detail": "Service unavailable."}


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
    assert TestClient(create_app()).get("/").status_code == 401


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


def test_password_is_exact_and_supports_utf8_and_colons(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("DEMO_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("DEMO_PASSWORD", " demo:pássword ")
    client = TestClient(create_app())
    encoded = base64.b64encode("demo: demo:pássword ".encode()).decode()
    assert (
        client.get("/", headers={"Authorization": f"Basic {encoded}"}).status_code
        == 200
    )
    assert client.get("/", auth=("demo", "demo:password")).status_code == 401


def test_authenticated_streaming_response_is_preserved(protected_client):
    async def chunks():
        yield b"first\n"
        yield b"second\n"

    protected_client.app.add_api_route(
        "/test-stream", lambda: StreamingResponse(chunks())
    )
    response = protected_client.get("/test-stream", auth=("demo", PASSWORD))
    assert response.status_code == 200
    assert response.content == b"first\nsecond\n"


def test_both_credentials_use_constant_time_comparison(protected_client, monkeypatch):
    original = secrets.compare_digest
    comparisons = []

    def observe(left, right):
        comparisons.append((left, right))
        return original(left, right)

    monkeypatch.setattr(secrets, "compare_digest", observe)
    assert protected_client.get("/", auth=("other", PASSWORD)).status_code == 401
    assert comparisons == [(b"other", b"demo"), (PASSWORD.encode(), PASSWORD.encode())]


def test_basic_header_accepts_multiple_separator_spaces(protected_client):
    token = base64.b64encode(f"demo:{PASSWORD}".encode()).decode()
    response = protected_client.get("/", headers={"Authorization": f"bAsIc  {token}"})
    assert response.status_code == 200
