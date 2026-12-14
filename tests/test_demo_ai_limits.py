"""Demo AI admission bounds outbound work without retaining questions."""

from uuid import uuid4

import psycopg

from tests.demo_fixtures import demo_client, selected_demo_provider


def question(provider):
    return {
        "request_id": str(uuid4()),
        "provider_id": provider["id"],
        "question": "What licensing guidance applies?",
    }


def usage(url, workspace):
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT ai_submissions,ai_minute_count,updates_count FROM demo_usage WHERE workspace_id=%s",
            (workspace,),
        ).fetchone()


def next_minute(url, workspace):
    with psycopg.connect(url) as conn:
        conn.execute(
            "UPDATE demo_usage SET ai_minute_start=clock_timestamp()-interval '2 minutes' WHERE workspace_id=%s",
            (workspace,),
        )


def test_twentieth_combined_submission_allowed_twenty_first_denied(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        for index in range(20):
            if index % 5 == 0:
                next_minute(db_url, workspace)
            if index % 2:
                path = "/updates/analyze"
                body = {
                    "request_id": str(uuid4()),
                    "provider_id": provider["id"],
                    "update_text": "Synthetic administrative update.",
                }
            else:
                path, body = "/qa/ask", question(provider)
            response = client.post(path, json=body)
            assert response.status_code == 200, response.text
        assert usage(db_url, workspace)[0] == 20

        async def forbidden(*args, **kwargs):
            raise AssertionError("Denied requests must not start answer or model work")

        monkeypatch.setattr("app.qa_routes.ask_question", forbidden)
        for accept in ("application/json", "application/x-ndjson"):
            denied = client.post(
                "/qa/ask", json=question(provider), headers={"Accept": accept}
            )
            assert denied.status_code == 429
            assert denied.json()["code"] == "demo_ai_allowance"
            assert "Retry-After" not in denied.headers
            assert "application/json" in denied.headers["Content-Type"]
        denied = client.post(
            "/updates/analyze",
            json={
                "request_id": str(uuid4()),
                "provider_id": provider["id"],
                "update_text": "Synthetic administrative update.",
            },
        )
        assert denied.status_code == 429
        assert usage(db_url, workspace)[0] == 20
        assert usage(db_url, workspace)[2] == 10


def test_sixth_minute_admission_denied_without_charge(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        for _ in range(5):
            assert client.post("/qa/ask", json=question(provider)).status_code == 200
        denied = client.post("/qa/ask", json=question(provider))
        assert denied.status_code == 429
        assert denied.json()["code"] == "demo_ai_rate"
        assert 1 <= int(denied.headers["Retry-After"]) <= 60
        assert usage(db_url, workspace) == (5, 5, 0)


def test_invalid_provider_scope_never_charges(monkeypatch, db_url, seeded_provider):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        body = question(provider)
        body["provider_id"] = seeded_provider.id
        assert client.post("/qa/ask", json=body).status_code == 404
        body["provider_id"] = provider["id"]
        body["requirement_id"] = 999999
        assert client.post("/qa/ask", json=body).status_code == 422
        assert usage(db_url, workspace) == (0, 0, 0)


def test_failed_model_consumes_one_matching_update_retry_consumes_zero(
    monkeypatch, db_url, seeded_provider
):
    import importlib

    updates = importlib.import_module("app.updates")
    calls = []

    async def fail(*args):
        calls.append(1)
        raise TimeoutError("private synthetic payload")

    monkeypatch.setattr(updates, "extract_update", fail)
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        body = {
            "request_id": str(uuid4()),
            "provider_id": provider["id"],
            "update_text": "Synthetic administrative update.",
        }
        assert client.post("/updates/analyze", json=body).status_code == 504
        assert client.post("/updates/analyze", json=body).status_code == 504
        assert len(calls) == 1
        assert usage(db_url, workspace) == (1, 1, 1)
        with psycopg.connect(db_url) as conn:
            assert conn.execute(
                "SELECT count(*) FROM demo_ai_slots WHERE workspace_id IS NOT NULL"
            ).fetchone() == (0,)


def test_invalid_generated_output_is_saved_as_failure_without_partial_suggestions(
    monkeypatch, db_url, seeded_provider
):
    from pydantic_ai.models.test import TestModel

    from app.agent import build_agent
    from app.main import get_agent_factory

    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        output = {
            "suggestions": [
                {
                    "requirement": "Drug screening",
                    "proposed_status": "Completed",
                    "supporting_text": "Synthetic",
                }
            ]
            * 2
        }
        client.app.dependency_overrides[get_agent_factory] = lambda: (
            lambda: build_agent(TestModel(custom_output_args=output))
        )
        response = client.post(
            "/updates/analyze",
            json={
                "request_id": str(uuid4()),
                "provider_id": provider["id"],
                "update_text": "Synthetic administrative update.",
            },
        )
        assert response.status_code == 502
        saved = client.get(f"/providers/{provider['id']}/updates").json()[0]
        assert saved["processing_state"] == "failed"
        assert saved["failure_category"] == "model"
        assert saved["suggestions"] == []
        assert client.get(f"/providers/{provider['id']}").json() == provider


def test_usage_exception_is_bounded_model_failure(monkeypatch, db_url, seeded_provider):
    import importlib

    from pydantic_ai.exceptions import UsageLimitExceeded

    async def fail(*args):
        raise UsageLimitExceeded("private synthetic payload")

    monkeypatch.setattr(importlib.import_module("app.updates"), "extract_update", fail)
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        response = client.post(
            "/updates/analyze",
            json={
                "request_id": str(uuid4()),
                "provider_id": provider["id"],
                "update_text": "Synthetic administrative update.",
            },
        )
        assert response.status_code == 502
        assert "private synthetic payload" not in response.text
