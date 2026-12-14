"""Actual demo writes stop at their shared limits without partial effects."""

import asyncio
from uuid import uuid4

import pytest
from pydantic_ai.models.test import TestModel

from app.agent import build_agent
from app.auth_config import load_auth_settings
from app.comment_models import CommentRequest
from app.database import create_pool
from app.demo_models import DemoLimitExceeded
from app.main import get_agent_factory
from app.repository.auth_sessions import SessionRepository
from app.repository.catalog import CatalogRepository
from app.repository.comments import CommentRepository
from tests.demo_fixtures import (
    demo_client,
    demo_counts,
    fill_resource,
    provider_payload,
    resource_attempt,
    selected_demo_provider,
)


@pytest.mark.parametrize(
    "resource,limit",
    [
        ("providers", 10),
        ("updates", 20),
        ("comments", 100),
        ("edits", 100),
        ("choices", 30),
    ],
)
def test_new_write_at_capacity_is_atomic(
    monkeypatch, db_url, seeded_provider, resource, limit
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        first = fill_resource(client, provider, resource, limit)
        if resource == "providers":
            assert (
                client.post(f"/providers/{first[2]['id']}/archive", json={}).status_code
                == 200
            )
        workspace = client.get("/auth/session").json()["workspace_id"]
        before = demo_counts(db_url, workspace)
        path, body, _ = resource_attempt(client, provider, resource, limit)
        response = client.post(path, json=body)
        assert response.status_code == 429
        assert response.json()["code"] == "demo_storage_limit"
        assert "Retry-After" not in response.headers
        assert demo_counts(db_url, workspace) == before
        if resource in {"comments", "choices"}:
            assert client.get(f"/providers/{provider['id']}").json() == provider
        if resource == "edits":
            assert before["requirement_comments"] == 0


@pytest.mark.parametrize("count,status", [(10, 201), (11, 422)])
def test_provider_only_addition_limit_preserves_atomic_creation(
    monkeypatch, db_url, seeded_provider, count, status
):
    with demo_client(monkeypatch, db_url) as client:
        workspace = client.get("/auth/session").json()["workspace_id"]
        before = demo_counts(db_url, workspace)
        additions = [
            {"name": f"Synthetic extra {n}", "status": "Outstanding"}
            for n in range(count)
        ]
        response = client.post(
            "/providers", json=provider_payload(client, additions=additions)
        )
        assert response.status_code == status, response.text
        if status == 422:
            assert demo_counts(db_url, workspace) == before
        else:
            assert len(response.json()["requirements"]) == 15


@pytest.mark.parametrize("standard,status", [(40, 201), (41, 422)])
def test_total_checklist_limit_does_not_trim_or_change_template(
    monkeypatch, db_url, seeded_provider, standard, status
):
    async def configure():
        async with create_pool(db_url) as pool:
            await CatalogRepository(pool).ensure_version(
                "Dentist",
                [f"Synthetic standard {n}" for n in range(standard)],
                template_version=2,
            )

    asyncio.run(configure())
    with demo_client(monkeypatch, db_url) as client:
        template_before = client.get("/provider-types").json()
        additions = [
            {"name": f"Synthetic extra {n}", "status": "Outstanding"} for n in range(10)
        ]
        response = client.post(
            "/providers", json=provider_payload(client, additions=additions)
        )
        assert response.status_code == status, response.text
        assert client.get("/provider-types").json() == template_before
        if status == 201:
            assert len(response.json()["requirements"]) == 50


@pytest.mark.parametrize("length,status", [(150, 201), (151, 422)])
def test_demo_name_limit_counts_unicode_characters(
    monkeypatch, db_url, seeded_provider, length, status
):
    with demo_client(monkeypatch, db_url) as client:
        response = client.post(
            "/providers", json=provider_payload(client, name="🌺" * length)
        )
        assert response.status_code == status, response.text


@pytest.mark.parametrize("length,status", [(4000, 200), (4001, 422)])
def test_demo_update_input_bound_precedes_saved_claim(
    monkeypatch, db_url, seeded_provider, length, status
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        path, body, _ = resource_attempt(client, provider, "updates", 0)
        body["update_text"] = "x" * length
        response = client.post(path, json=body)
        assert response.status_code == status, response.text
        counts = demo_counts(db_url, client.get("/auth/session").json()["workspace_id"])
        assert counts["updates"] == int(status == 200)


def test_comment_cap_is_shared_across_providers_and_independent_pools(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        first = selected_demo_provider(client)
        other = client.post("/providers", json=provider_payload(client)).json()
        fill_resource(client, first, "comments", 99)
        token = client.cookies.get(load_auth_settings().cookie_name)

        async def scenario():
            async with create_pool(db_url) as one, create_pool(db_url) as two:
                access = await SessionRepository(one).resolve(token)
                outcomes = await asyncio.gather(
                    *[
                        CommentRepository(pool, access).add(
                            provider["id"],
                            provider["requirements"][0]["id"],
                            CommentRequest(
                                operation_id=uuid4(),
                                comment="Synthetic concurrent comment.",
                            ),
                            "manager",
                        )
                        for pool, provider in [(one, first), (two, other)]
                    ],
                    return_exceptions=True,
                )
                assert sum(not isinstance(value, Exception) for value in outcomes) == 1
                assert (
                    sum(isinstance(value, DemoLimitExceeded) for value in outcomes) == 1
                )

        asyncio.run(scenario())


def test_permanent_names_retain_existing_contract(client, seeded_provider):
    response = client.post(
        "/providers",
        headers={"X-Demo-Role": "manager"},
        json=provider_payload(client, name="x" * 151),
    )
    assert response.status_code == 201, response.text


@pytest.mark.parametrize("length,status", [(100, 200), (101, 422)])
def test_review_corrections_obey_demo_status_bound(
    monkeypatch, db_url, seeded_provider, length, status
):
    with demo_client(monkeypatch, db_url) as client:
        model = TestModel(
            custom_output_args={
                "suggestions": [
                    {
                        "requirement": "Drug screening",
                        "proposed_status": "Completed",
                        "supporting_text": "Drug screening completed.",
                    }
                ],
                "ambiguities": [],
            }
        )
        client.app.dependency_overrides[get_agent_factory] = lambda: (
            lambda: build_agent(model)
        )
        provider = selected_demo_provider(client)
        response = client.post(
            "/updates/analyze",
            json={
                "provider_id": provider["id"],
                "request_id": str(uuid4()),
                "update_text": "Drug screening completed.",
            },
        )
        assert response.status_code == 200, response.text
        path = f"/suggestions/{response.json()['suggestions'][0]['id']}/review"
        response = client.post(
            path, json={"action": "correct", "corrected_status": "x" * length}
        )
        assert response.status_code == status, response.text
        if status == 422:
            assert client.get(f"/providers/{provider['id']}").json() == provider
            assert client.post(path, json={"action": "reject"}).status_code == 200
        assert (
            client.post(
                path, json={"action": "correct", "corrected_status": "x" * 101}
            ).status_code
            == 409
        )


def test_scoped_and_global_choices_share_the_same_limit(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        fill_resource(client, provider, "choices", 29)
        body = {
            "operation_id": str(uuid4()),
            "scope": "requirement",
            "provider_id": provider["id"],
            "requirement_id": provider["requirements"][0]["id"],
            "label": "Synthetic scoped choice",
        }
        assert client.post("/status-choices", json=body).status_code == 201
        path, body, _ = resource_attempt(client, provider, "choices", 30)
        assert client.post(path, json=body).status_code == 429
        assert client.get(f"/providers/{provider['id']}").json() == provider


def test_non_manager_comments_share_the_manager_allowance(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        fill_resource(client, provider, "comments", 99)
        path, body, _ = resource_attempt(client, provider, "comments", 99)
        response = client.post(path, headers={"X-Demo-Role": "proposer"}, json=body)
        assert response.status_code == 201
        assert response.json()["author_role"] == "proposer"
        path, body, _ = resource_attempt(client, provider, "comments", 100)
        assert client.post(path, json=body).status_code == 429


def test_invalid_manual_edits_do_not_consume_demo_capacity(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        before = demo_counts(db_url, workspace)
        path, body, _ = resource_attempt(client, provider, "edits", 0)
        assert (
            client.post(path, json={**body, "expected_version": 99}).status_code == 409
        )
        assert (
            client.post(
                path, json={**body, "status": "Scheduled", "comment": None}
            ).status_code
            == 422
        )
        assert (
            client.post(
                path, headers={"X-Demo-Role": "proposer"}, json=body
            ).status_code
            == 403
        )
        assert demo_counts(db_url, workspace) == before


@pytest.mark.parametrize("length,status", [(150, 201), (151, 422)])
def test_additional_name_bound_prevents_partial_definitions(
    monkeypatch, db_url, seeded_provider, length, status
):
    with demo_client(monkeypatch, db_url) as client:
        workspace = client.get("/auth/session").json()["workspace_id"]
        before = demo_counts(db_url, workspace)
        payload = provider_payload(
            client, additions=[{"name": "🌺" * length, "status": "Outstanding"}]
        )
        response = client.post("/providers", json=payload)
        assert response.status_code == status
        if status == 422:
            assert demo_counts(db_url, workspace) == before


@pytest.mark.parametrize("length,status", [(150, 201), (151, 422)])
def test_standard_name_limit_declines_creation_without_changing_template(
    monkeypatch, db_url, seeded_provider, length, status
):
    async def configure():
        async with create_pool(db_url) as pool:
            await CatalogRepository(pool).ensure_version(
                "Dentist", ["x" * length], template_version=2
            )

    asyncio.run(configure())
    with demo_client(monkeypatch, db_url) as client:
        catalog = client.get("/provider-types").json()
        workspace = client.get("/auth/session").json()["workspace_id"]
        before = demo_counts(db_url, workspace)
        response = client.post("/providers", json=provider_payload(client))
        assert response.status_code == status, response.text
        assert client.get("/provider-types").json() == catalog
        if status == 422:
            assert demo_counts(db_url, workspace) == before
