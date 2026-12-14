"""Synthetic demo setup shared by protection tests, never production bypasses."""

from contextlib import contextmanager
from uuid import uuid4

import psycopg
from pydantic_ai.models.test import TestModel

from app.agent import build_agent
from app.main import get_agent_factory
from tests.auth_fixtures import authenticated_client
from tests.database import configured_test_url


def demo_control_exists(conn):
    return (
        conn.execute("SELECT to_regclass('auth_demo_control')").fetchone()[0]
        is not None
    )


def enable_demo(url):
    # Let behavioral RED tests exercise the pre-feature implementation too.
    with psycopg.connect(url) as conn:
        if demo_control_exists(conn):
            conn.execute("UPDATE auth_demo_control SET enabled=true")


def disable_demo(url):
    with psycopg.connect(url) as conn:
        if demo_control_exists(conn):
            conn.execute(
                "UPDATE auth_demo_control SET enabled=false,generation=generation+1"
            )


def retained_demos(url):
    with psycopg.connect(url) as conn:
        return conn.execute(
            "SELECT count(*) FROM workspaces WHERE kind='demo'"
        ).fetchone()[0]


def fill_demos(conn, count):
    """Create real retained sessions, respecting the deferred workspace invariant."""
    modern = demo_control_exists(conn)
    columns = ",demo_generation" if modern else ""
    generation = ",(SELECT generation FROM auth_demo_control)" if modern else ""
    conn.execute(
        "WITH created AS (INSERT INTO workspaces(kind) SELECT 'demo' FROM generate_series(1,%s) RETURNING id) "
        "INSERT INTO auth_sessions(workspace_id,workspace_kind,token_digest,expires_at"
        + columns
        + ") "
        "SELECT id,'demo',sha256(convert_to(id::text,'UTF8')),clock_timestamp()+interval '8 hours'"
        + generation
        + " FROM created",
        (count,),
    )


@contextmanager
def demo_client(monkeypatch, url):
    with authenticated_client(monkeypatch, url) as client:
        client.headers.update({"X-Demo-Role": "manager"})
        model = TestModel(custom_output_args={"suggestions": [], "ambiguities": []})
        client.app.dependency_overrides[get_agent_factory] = lambda: (
            lambda: build_agent(model)
        )
        yield client


def provider_payload(client, name="Synthetic demo provider", additions=None):
    template = next(
        item
        for item in client.get("/provider-types").json()
        if item["name"] == "Dentist"
    )
    return {
        "creation_request_id": str(uuid4()),
        "name": name,
        "provider_type_id": template["id"],
        "checklist_template_id": template["checklist_template_id"],
        "template_fingerprint": template["template_fingerprint"],
        "additional_requirements": additions or [],
    }


def selected_demo_provider(client):
    provider_id = client.get("/providers").json()[0]["id"]
    return client.get(f"/providers/{provider_id}").json()


def resource_attempt(client, provider, resource, index):
    requirement = next(
        row for row in provider["requirements"] if row["name"] == "Drug screening"
    )
    prefix = f"/providers/{provider['id']}/requirements/{requirement['id']}"
    if resource == "providers":
        return (
            "/providers",
            provider_payload(client, f"Synthetic demo provider {index}"),
            201,
        )
    if resource == "updates":
        return (
            "/updates/analyze",
            {
                "provider_id": provider["id"],
                "request_id": str(uuid4()),
                "update_text": f"Synthetic administrative update {index}.",
            },
            200,
        )
    if resource == "comments":
        return (
            prefix + "/comments",
            {"operation_id": str(uuid4()), "comment": f"Synthetic comment {index}."},
            201,
        )
    if resource == "edits":
        return (
            prefix + "/edits",
            {
                "operation_id": str(uuid4()),
                "expected_version": index,
                "status": "Completed" if index % 2 == 0 else "Scheduled",
                "scheduled_date": None,
                "deadline": None,
                "comment": "Synthetic edit comment.",
            },
            201,
        )
    return (
        "/status-choices",
        {
            "operation_id": str(uuid4()),
            "scope": "global",
            "label": f"Synthetic choice {index}",
        },
        201,
    )


def fill_resource(client, provider, resource, limit):
    first = None
    for index in range(limit - int(resource == "providers")):
        if resource == "updates" and index and index % 5 == 0:
            # Model elapsed minutes in this storage-capacity scenario; keep the
            # lifetime allowance and every retained record/counter intact.
            workspace = client.get("/auth/session").json()["workspace_id"]
            with psycopg.connect(configured_test_url()) as conn:
                conn.execute(
                    "UPDATE demo_usage SET ai_minute_start=clock_timestamp()-interval '2 minutes' WHERE workspace_id=%s",
                    (workspace,),
                )
        path, body, status = resource_attempt(client, provider, resource, index)
        response = client.post(path, json=body)
        assert response.status_code == status, response.text
        if first is None:
            first = (path, body, response.json())
    return first


def demo_counts(url, workspace_id):
    """Actual retained effects plus counters, scoped to one synthetic workspace."""
    tables = [
        "providers",
        "updates",
        "requirement_comments",
        "checklist_edits",
        "status_choices",
        "requirement_definitions",
    ]
    with psycopg.connect(url) as conn:
        counts = {
            table: conn.execute(
                "SELECT count(*) FROM " + table + " WHERE workspace_id=%s",
                (workspace_id,),
            ).fetchone()[0]
            for table in tables
        }
        counts["requirements"] = conn.execute(
            "SELECT count(*) FROM requirements r JOIN providers p ON p.id=r.provider_id WHERE p.workspace_id=%s",
            (workspace_id,),
        ).fetchone()[0]
        counts["usage"] = conn.execute(
            "SELECT providers_count,updates_count,comments_count,edits_count,choices_count FROM demo_usage WHERE workspace_id=%s",
            (workspace_id,),
        ).fetchone()
        return counts
