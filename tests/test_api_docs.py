"""Production removes public API documentation without changing the app routes."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.auth_fixtures import authenticated_client

DOC_PATHS = ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect")


@pytest.mark.parametrize(
    "environment", ["production", " PRODUCTION ", "staging", "", "typo"]
)
@pytest.mark.parametrize("path", DOC_PATHS)
def test_api_documentation_is_unavailable_outside_development(
    monkeypatch, environment, path, db_url, seeded_provider
):
    monkeypatch.setenv("APP_ENV", environment)
    with authenticated_client(monkeypatch, db_url) as client:
        assert client.get(path).status_code == 404


@pytest.mark.parametrize("environment", [None, "development", " DEVELOPMENT "])
def test_development_retains_documentation_and_api_schema(monkeypatch, environment):
    if environment is None:
        monkeypatch.delenv("APP_ENV", raising=False)
    else:
        monkeypatch.setenv("APP_ENV", environment)
    client = TestClient(create_app())
    assert all(client.get(path).status_code == 200 for path in DOC_PATHS)
    schema = client.get("/openapi.json").json()
    assert "/providers" in schema["paths"]
    assert "/qa/ask" in schema["paths"]


def test_production_keeps_dashboard_static_files_and_application_routes(monkeypatch, db_url, seeded_provider):
    monkeypatch.setenv("APP_ENV", "production")
    with authenticated_client(monkeypatch, db_url) as client:
        assert client.get("/").status_code == 200
        assert client.get("/static/favicon.svg").status_code == 200
        paths = client.app.openapi()["paths"]
        assert {"/providers", "/qa/ask"} <= paths.keys()
