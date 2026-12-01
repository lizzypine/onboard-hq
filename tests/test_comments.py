"""Requirement comments retain reported activity without changing progress."""

from uuid import uuid4

import psycopg
import pytest

from tests.test_checklist_edits import edit_body, endpoint, requirement
from tests.test_reviews import post_suggestion

MANAGER = {"X-Demo-Role": "manager"}


def comment_path(provider_id, requirement_id):
    return f"/providers/{provider_id}/requirements/{requirement_id}/comments"


@pytest.mark.parametrize("role", ["manager", "proposer"])
def test_comment_only_is_durable_retryable_and_does_not_change_values(
    client, seeded_provider, role
):
    provider_id = seeded_provider.id
    row = requirement(client, provider_id)
    before = client.get(f"/providers/{provider_id}/dashboard").json()
    body = {
        "operation_id": str(uuid4()),
        "comment": "  Sent out to candidate\nWaiting for response.  ",
    }
    headers = {"X-Demo-Role": role}
    path = comment_path(provider_id, row["id"])
    result = client.post(path, headers=headers, json=body)
    assert result.status_code == 201, result.text
    event = result.json()
    assert event["comment"] == body["comment"].strip()
    assert event["author_role"] == role
    assert event["requirement_id"] == row["id"]
    assert event["requirement_name"] == row["name"]
    assert client.post(path, headers=headers, json=body).json() == event
    assert client.get(f"/providers/{provider_id}/comments").json() == [event]
    assert (
        client.get(f"/providers/{provider_id}/comments/{body['operation_id']}").json()
        == event
    )
    assert client.get(f"/providers/{provider_id}/dashboard").json() == before
    assert (
        client.post(
            path, headers=headers, json={**body, "comment": "Different"}
        ).status_code
        == 409
    )
    other_role = {"X-Demo-Role": "manager" if role == "proposer" else "proposer"}
    assert client.post(path, headers=other_role, json=body).status_code == 409


@pytest.mark.parametrize("comment", ["", " \n ", "x" * 2001, None, 42])
def test_invalid_standalone_comments_do_not_save(client, seeded_provider, comment):
    row = requirement(client, seeded_provider.id)
    response = client.post(
        comment_path(seeded_provider.id, row["id"]),
        json={"operation_id": str(uuid4()), "comment": comment},
    )
    assert response.status_code == 422
    assert client.get(f"/providers/{seeded_provider.id}/comments").json() == []


def test_comments_validate_role_scope_archived_state_and_immutability(
    client, seeded_provider, db_url
):
    provider_id = seeded_provider.id
    row = requirement(client, provider_id)
    body = {"operation_id": str(uuid4()), "comment": "Sent out to candidate"}
    path = comment_path(provider_id, row["id"])
    assert (
        client.post(path, headers={"X-Demo-Role": "admin"}, json=body).status_code
        == 422
    )
    assert client.post(comment_path(provider_id, 999999), json=body).status_code == 404
    assert client.post(path, json={**body, "status": "Completed"}).status_code == 422
    event = client.post(path, json=body).json()
    with psycopg.connect(db_url) as conn:
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute(
                "UPDATE requirement_comments SET comment='Changed' WHERE id=%s",
                (event["id"],),
            )
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("DELETE FROM requirement_comments WHERE id=%s", (event["id"],))
    assert (
        client.post(f"/providers/{provider_id}/archive", headers=MANAGER).status_code
        == 200
    )
    assert (
        client.post(path, json={**body, "operation_id": str(uuid4())}).status_code
        == 409
    )
    assert client.get(f"/providers/{provider_id}/comments").json() == [event]


def test_edit_comment_saved_with_change_and_compared_on_retry(client, seeded_provider):
    row = requirement(client, seeded_provider.id)
    body = {**edit_body(row), "comment": "  Confirmed by candidate  "}
    path = endpoint(seeded_provider.id, row["id"])
    response = client.post(path, headers=MANAGER, json=body)
    assert response.status_code == 201, response.text
    event = response.json()
    assert event["comment"] == "Confirmed by candidate"
    assert client.post(path, headers=MANAGER, json=body).json() == event
    assert (
        client.post(
            path, headers=MANAGER, json={**body, "comment": "Changed"}
        ).status_code
        == 409
    )
    assert (
        client.get(f"/providers/{seeded_provider.id}/checklist-edits").json()[0][
            "comment"
        ]
        == event["comment"]
    )


@pytest.mark.parametrize("action", ["approve", "correct", "reject"])
def test_review_comment_retained_on_terminal_decision(
    client, seeded_provider, extraction_model, action
):
    suggestion = post_suggestion(client, seeded_provider, extraction_model)
    body = {"action": action, "comment": "Sent out to candidate"}
    if action == "correct":
        body["corrected_status"] = "Incomplete"
    response = client.post(
        f"/suggestions/{suggestion['id']}/review", headers=MANAGER, json=body
    )
    assert response.status_code == 200, response.text
    assert response.json()["comment"] == body["comment"]
    history = client.get(f"/providers/{seeded_provider.id}/updates").json()
    assert history[0]["suggestions"][0]["decision"]["comment"] == body["comment"]


def test_comment_evidence_stays_outside_ai_capture(
    client, seeded_provider, extraction_model, db_url
):
    import asyncio

    from psycopg.rows import dict_row

    from app.repository.qa_progress import capture_progress
    from tests.test_qa_progress import AS_OF, new_run

    secret = "Comment-only sentence that must stay outside AI evidence."
    row = requirement(client, seeded_provider.id)
    assert (
        client.post(
            comment_path(seeded_provider.id, row["id"]),
            json={"operation_id": str(uuid4()), "comment": secret},
        ).status_code
        == 201
    )
    suggestion = post_suggestion(client, seeded_provider, extraction_model)
    assert (
        client.post(
            f"/suggestions/{suggestion['id']}/review",
            headers=MANAGER,
            json={"action": "reject", "comment": secret},
        ).status_code
        == 200
    )
    assert (
        client.post(
            endpoint(seeded_provider.id, row["id"]),
            headers=MANAGER,
            json={**edit_body(row), "comment": secret},
        ).status_code
        == 201
    )

    async def capture():
        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            run = await new_run(conn, seeded_provider)
            result = await capture_progress(conn, run, seeded_provider, AS_OF)
            assert secret not in result.model_dump_json()

    asyncio.run(capture())


def test_comment_sql_constraints_and_cross_provider_scope(
    client, seeded_provider, db_url
):
    # Create through the production API using the same configured template.
    from tests.fixtures.current_database import catalog_preview, provider_type_id

    preview = catalog_preview()
    other = client.post(
        "/providers",
        headers=MANAGER,
        json={
            "creation_request_id": str(uuid4()),
            "name": "Synthetic second provider",
            "provider_type_id": provider_type_id(),
            "checklist_template_id": preview["checklist_template_id"],
            "template_fingerprint": preview["template_fingerprint"],
        },
    ).json()
    row = requirement(client, seeded_provider.id)
    body = {"operation_id": str(uuid4()), "comment": "Sent out to candidate"}
    assert (
        client.post(comment_path(other["id"], row["id"]), json=body).status_code == 404
    )
    assert (
        client.post(comment_path(seeded_provider.id, row["id"]), json=body).status_code
        == 201
    )
    assert (
        client.get(
            f"/providers/{other['id']}/comments/{body['operation_id']}"
        ).status_code
        == 404
    )
    with psycopg.connect(db_url) as conn:
        for invalid in ("", "\n\t", "x" * 2001):
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(
                    "INSERT INTO requirement_comments(operation_id,provider_id,requirement_id,comment,author_role) VALUES (%s,%s,%s,%s,'proposer')",
                    (uuid4(), seeded_provider.id, row["id"], invalid),
                )
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute(
                "INSERT INTO requirement_comments(operation_id,provider_id,requirement_id,comment,author_role) VALUES (%s,%s,%s,'Synthetic note','proposer')",
                (uuid4(), other["id"], row["id"]),
            )


def test_concurrent_comment_retry_and_archive_serialize_without_progress(
    client, seeded_provider
):
    from concurrent.futures import ThreadPoolExecutor

    provider_id = seeded_provider.id
    row = requirement(client, provider_id)
    path = comment_path(provider_id, row["id"])
    body = {"operation_id": str(uuid4()), "comment": "Sent out to candidate"}
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(lambda _: client.post(path, json=body), range(2)))
    assert [response.status_code for response in responses] == [201, 201]
    assert responses[0].json() == responses[1].json()
    body = {"operation_id": str(uuid4()), "comment": "Candidate follow-up"}
    with ThreadPoolExecutor(max_workers=2) as workers:
        comment = workers.submit(lambda: client.post(path, json=body))
        archive = workers.submit(
            lambda: client.post(f"/providers/{provider_id}/archive", headers=MANAGER)
        )
        assert archive.result().status_code == 200
        outcome = comment.result()
    assert outcome.status_code in {201, 409}
    events = client.get(f"/providers/{provider_id}/comments").json()
    assert len(events) == (2 if outcome.status_code == 201 else 1)
    assert requirement(client, provider_id) == row
    assert (
        client.post(path, json={**body, "operation_id": str(uuid4())}).status_code
        == 409
    )


def test_noop_edit_still_rejected_and_comment_provider_cascade(
    client, seeded_provider, db_url
):
    provider_id = seeded_provider.id
    row = requirement(client, provider_id)
    unchanged = {
        "operation_id": str(uuid4()),
        "expected_version": row["version"],
        "status": row["status"],
        "scheduled_date": row["scheduled_date"],
        "deadline": row["deadline"],
        "comment": "A standalone comment",
    }
    assert (
        client.post(
            endpoint(provider_id, row["id"]), headers=MANAGER, json=unchanged
        ).status_code
        == 422
    )
    assert (
        client.post(
            comment_path(provider_id, row["id"]),
            json={"operation_id": str(uuid4()), "comment": "Standalone event"},
        ).status_code
        == 201
    )
    with psycopg.connect(db_url) as conn:
        conn.execute("DELETE FROM providers WHERE id=%s", (provider_id,))
        assert conn.execute(
            "SELECT count(*) FROM requirement_comments WHERE provider_id=%s",
            (provider_id,),
        ).fetchone() == (0,)


@pytest.mark.parametrize("invalid", ["\tBoundary text", "Boundary text\n"])
def test_database_rejects_comment_boundary_whitespace_on_all_events(
    client, seeded_provider, extraction_model, db_url, invalid
):
    row = requirement(client, seeded_provider.id)
    event = client.post(
        endpoint(seeded_provider.id, row["id"]), headers=MANAGER, json=edit_body(row)
    ).json()
    suggestion = post_suggestion(client, seeded_provider, extraction_model)
    with psycopg.connect(db_url) as conn:
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute(
                "INSERT INTO requirement_comments(operation_id,provider_id,requirement_id,comment,author_role) VALUES (%s,%s,%s,%s,'proposer')",
                (uuid4(), seeded_provider.id, row["id"], invalid),
            )
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute(
                """INSERT INTO checklist_edits(operation_id,provider_id,requirement_id,expected_version,resulting_version,previous_status,previous_scheduled_date,previous_deadline,applied_status,applied_scheduled_date,applied_deadline,reviewer_role,comment)
            SELECT %s,provider_id,requirement_id,expected_version,resulting_version,previous_status,previous_scheduled_date,previous_deadline,applied_status,applied_scheduled_date,applied_deadline,reviewer_role,%s FROM checklist_edits WHERE id=%s""",
                (uuid4(), invalid, event["id"]),
            )
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute(
                "INSERT INTO review_decisions(suggestion_id,outcome,previous_status,reviewer_role,comment) VALUES (%s,'rejected','Outstanding','manager',%s)",
                (suggestion["id"], invalid),
            )
