"""Custom status administration, applicability and captured monitoring."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

from app.database import create_pool
from app.repository import RecordNotFound, lock_provider
from app.repository.status_choices import StatusChoiceRepository
from app.rules.monitoring import monitor_provider
from app.rules.provider_state import ProviderArchivedConflict
from app.status_choice_models import StatusChoiceRequest
from db.queries import fetch_provider
from tests.auth_fixtures import operator_access, workspace_id
from tests.test_catalog_races import wait_until_row_lock_blocks
from tests.test_checklist_edits import edit_body, endpoint, requirement
from tests.test_provider_additions import create, extra, reviewed_body
from tests.test_qa_progress import AS_OF, new_run

MANAGER = {"X-Demo-Role": "manager"}


def choice(label="Awaiting response", row=None):
    return {
        "operation_id": str(uuid4()),
        "label": label,
        "scope": "requirement" if row is not None else "global",
        "provider_id": row["provider_id"] if row is not None else None,
        "requirement_id": row["id"] if row is not None else None,
    }


def post_choice(client, body, headers=MANAGER):
    return client.post("/status-choices", json=body, headers=headers)


def add_choice(client, body):
    response = post_choice(client, body)
    assert response.status_code == 201, response.text
    return response.json()


def dashboard(client, provider_id):
    return client.get(f"/providers/{provider_id}/dashboard").json()


def options(data, row):
    return next(
        item
        for item in data["checklist_options"]
        if item["requirement_id"] == row["id"]
    )


@pytest.mark.parametrize("scoped", [False, True])
def test_only_manager_can_create_and_retry_choice(client, seeded_provider, scoped):
    row = requirement(client, seeded_provider.id)
    body = choice("  Awaiting response  ", row if scoped else None)
    saved_path = f"/status-choices/{body['operation_id']}"
    assert post_choice(client, body, {}).status_code == 403
    assert client.get(saved_path).status_code == 404
    saved = add_choice(client, body)
    assert saved["label"] == "Awaiting response"
    assert saved["scope"] == body["scope"]
    assert saved["provider_id"] == body["provider_id"]
    assert saved["requirement_id"] == body["requirement_id"]
    assert saved["reviewer_role"] == "manager"
    assert saved["created_at"]
    assert add_choice(client, body) == saved
    assert client.get(saved_path).json() == saved
    assert post_choice(client, body, {}).status_code == 403
    assert post_choice(client, {**body, "label": "New label"}).status_code == 409
    assert (
        post_choice(
            client, choice("awaiting response", row if scoped else None)
        ).status_code
        == 409
    )


@pytest.mark.parametrize(
    "label",
    [
        "",
        "  ",
        "x" * 81,
        "One\nTwo",
        "One\u2028Two",
        "A\x00B",
        " sEnT to Candidate ",
        "COMPLETED",
        "Signed",
    ],
)
def test_rejects_blank_multiline_overlong_and_reserved_labels(client, label):
    assert post_choice(client, choice(label)).status_code == 422


def test_scope_requires_exact_requirement_ownership(client, seeded_provider):
    row = requirement(client, seeded_provider.id)
    other = create(client, reviewed_body(client))
    body = choice(row=row)
    assert post_choice(client, {**body, "scope": "global"}).status_code == 422
    assert post_choice(client, {**body, "requirement_id": None}).status_code == 422
    assert post_choice(client, {**body, "provider_id": other["id"]}).status_code == 404
    assert post_choice(client, {**body, "requirement_id": 999999999}).status_code == 404


def test_scoped_choice_addition_does_not_save_and_only_applies_to_its_row(
    client, seeded_provider
):
    provider_id = seeded_provider.id
    row = requirement(client, provider_id)
    sibling = requirement(client, provider_id, "Offer letter")
    another = create(client, reviewed_body(client))
    before = dashboard(client, provider_id)
    saved = add_choice(client, choice("Awaiting candidate", row))
    after = dashboard(client, provider_id)
    assert after["provider"] == before["provider"]
    assert after["monitoring"] == before["monitoring"]
    assert "Sent to candidate" in options(after, row)["statuses"]
    assert "Awaiting candidate" in options(after, row)["statuses"]
    assert "Awaiting candidate" not in options(after, sibling)["statuses"]
    assert (
        "Awaiting candidate"
        not in options(
            dashboard(client, another["id"]), requirement(client, another["id"])
        )["statuses"]
    )
    assert client.get(f"/providers/{provider_id}/checklist-edits").json() == []
    for unaffected in (sibling, requirement(client, another["id"])):
        result = client.post(
            endpoint(unaffected["provider_id"], unaffected["id"]),
            json=edit_body(unaffected, status="Awaiting candidate"),
            headers=MANAGER,
        )
        assert result.status_code == 422, result.text
    result = client.post(
        endpoint(provider_id, row["id"]),
        json=edit_body(row, status="Awaiting candidate", deadline="2000-01-01"),
        headers=MANAGER,
    )
    assert result.status_code == 201, result.text
    changed = dashboard(client, provider_id)
    assert requirement(client, provider_id)["status_choice_id"] == saved["id"]
    assert options(changed, row)["status_tone"] == "progress"
    assert changed["monitoring"]["counts"] == {
        "total": 5,
        "finished": 2,
        "remaining": 3,
        "overdue": 1,
        "needs_review": 0,
    }


def test_global_choices_populate_creation_and_saved_options_and_keep_local_identity(
    client, seeded_provider
):
    row = requirement(client, seeded_provider.id)
    local = add_choice(client, choice("Waiting on candidate", row))
    broad = add_choice(client, choice("Waiting on Candidate"))
    assert broad["id"] != local["id"]
    before = dashboard(client, seeded_provider.id)
    choices = options(before, row)["statuses"]
    assert "Waiting on candidate" in choices and "Waiting on Candidate" not in choices
    assert (
        "Waiting on Candidate"
        in options(before, requirement(client, seeded_provider.id, "Offer letter"))[
            "statuses"
        ]
    )
    result = client.post(
        endpoint(seeded_provider.id, row["id"]),
        json=edit_body(row, status="Waiting on candidate"),
        headers=MANAGER,
    )
    assert result.status_code == 201, result.text
    assert requirement(client, seeded_provider.id)["status_choice_id"] == local["id"]
    template = client.get("/provider-types").json()[0]
    assert "Waiting on Candidate" in template["additional_statuses"]
    assert "Waiting on Candidate" in template["configured_statuses"]["offer letter"]
    payload = reviewed_body(client, [extra(status="Waiting on Candidate")])
    created = create(client, payload)
    addition = requirement(client, created["id"], "Orientation")
    assert addition["status_choice_id"] == broad["id"]
    assert (
        options(dashboard(client, created["id"]), addition)["status_tone"] == "progress"
    )


def test_archive_blocks_new_scoped_choices_but_allows_reconciliation_and_global(
    client, seeded_provider
):
    row = requirement(client, seeded_provider.id)
    body = choice(row=row)
    saved = add_choice(client, body)
    assert (
        client.post(
            f"/providers/{seeded_provider.id}/archive", headers=MANAGER
        ).status_code
        == 200
    )
    assert post_choice(client, choice("New choice", row)).status_code == 409
    assert add_choice(client, body) == saved
    assert client.get(f"/status-choices/{body['operation_id']}").json() == saved
    assert add_choice(client, choice())["provider_id"] is None


def test_concurrent_choices_serialize_duplicate_labels_and_retry_identity(client):
    body = choice()
    with ThreadPoolExecutor(max_workers=3) as workers:
        results = list(
            workers.map(
                lambda attempt: post_choice(client, attempt),
                [body, body, choice("aWAITING response")],
            )
        )
    # The duplicate label may win. Two same-UUID retries must agree in either order.
    assert results[0].status_code == results[1].status_code
    winners = [result.json() for result in results if result.status_code == 201]
    assert winners and all(result == winners[0] for result in winners)
    assert {result.status_code for result in results} == {201, 409}


def test_archive_committed_while_choice_waits_blocks_its_insert(
    db_url, seeded_provider
):
    async def check():
        request = StatusChoiceRequest(
            operation_id=uuid4(),
            label="Candidate has been contacted",
            scope="requirement",
            provider_id=seeded_provider.id,
            requirement_id=seeded_provider.requirements[0].id,
        )
        async with create_pool(db_url) as pool:
            repository = StatusChoiceRepository(pool, operator_access(pool))
            async with pool.connection() as archiver:
                await lock_provider(archiver, seeded_provider.id, workspace_id=await workspace_id(archiver))
                pending = asyncio.create_task(repository.add(request, "manager"))
                try:
                    await wait_until_row_lock_blocks(archiver)
                    await archiver.execute(
                        "UPDATE providers SET archived_at=now() WHERE id=%s",
                        (seeded_provider.id,),
                    )
                    await archiver.commit()
                    with pytest.raises(ProviderArchivedConflict):
                        await asyncio.wait_for(pending, 5)
                finally:
                    if not pending.done():
                        pending.cancel()
                        await asyncio.gather(pending, return_exceptions=True)
            with pytest.raises(RecordNotFound):
                await repository.get(request.operation_id)

    asyncio.run(check())


def test_global_duplicate_labels_use_unicode_case_folding(client):
    saved = add_choice(client, choice("Straße"))
    assert saved["label"] == "Straße"
    assert post_choice(client, choice("STRASSE")).status_code == 409


def test_catalog_rows_are_immutable_and_scoped_rows_follow_provider_deletion(
    client, seeded_provider, db_url
):
    item = requirement(client, seeded_provider.id)
    saved = add_choice(client, choice(row=item))
    with psycopg.connect(db_url) as conn:
        for operation in (
            "UPDATE status_choices SET label='Different' WHERE id=%s",
            "DELETE FROM status_choices WHERE id=%s",
        ):
            with pytest.raises(psycopg.errors.RaiseException), conn.transaction():
                conn.execute(operation, (saved["id"],))
        for label in ("SIGNED", "One\nTwo", "One\u2028Two", "A\u009fB", "x" * 81):
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(
                    """INSERT INTO status_choices(operation_id,label,scope,reviewer_role,workspace_id)
                    VALUES (%s,%s,'global','manager',(SELECT id FROM workspaces WHERE kind='permanent'))""",
                    (uuid4(), label),
                )
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute(
                """INSERT INTO status_choices(operation_id,label,scope,reviewer_role,provider_id,requirement_id,workspace_id)
                VALUES (%s,'Different owner','requirement','manager',%s,%s,(SELECT id FROM workspaces WHERE kind='permanent'))""",
                (uuid4(), seeded_provider.id + 1, item["id"]),
            )
        conn.execute("DELETE FROM providers WHERE id=%s", (seeded_provider.id,))
        assert conn.execute(
            "SELECT count(*) FROM status_choices WHERE id=%s", (saved["id"],)
        ).fetchone() == (0,)


def test_captured_progress_keeps_custom_identity_after_later_scoped_override(
    client, seeded_provider, db_url
):
    item = requirement(client, seeded_provider.id)
    global_choice = add_choice(client, choice())
    result = client.post(
        endpoint(seeded_provider.id, item["id"]),
        json=edit_body(item, status=global_choice["label"]),
        headers=MANAGER,
    )
    assert result.status_code == 201, result.text

    async def capture(expected_id):
        from app.repository.qa_progress import capture_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            await lock_provider(conn, seeded_provider.id, workspace_id=await workspace_id(conn))
            run = await new_run(conn, seeded_provider)
            provider = await fetch_provider(conn, seeded_provider.id, workspace_id=await workspace_id(conn))
            assert all(r.status_choice_id is None for r in provider.requirements)
            progress = await capture_progress(conn, run, provider, AS_OF)
            selected = next(
                r for r in progress.provider.requirements if r.id == item["id"]
            )
            assert selected.status_choice_id == expected_id
            assert (
                monitor_provider(
                    progress.provider, as_of_date=AS_OF
                ).counts.needs_review
                == 0
            )
            return run

    run = asyncio.run(capture(global_choice["id"]))
    local_choice = add_choice(client, choice(global_choice["label"], item))
    assert (
        requirement(client, seeded_provider.id)["status_choice_id"]
        == local_choice["id"]
    )

    local_run = asyncio.run(capture(local_choice["id"]))

    async def read():
        from app.repository.qa_progress import load_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            progress = await load_progress(conn, run, AS_OF, workspace_id=await workspace_id(conn))
            assert progress.outdated
            selected = next(
                r for r in progress.provider.requirements if r.id == item["id"]
            )
            assert selected.status_choice_id == global_choice["id"]
            assert (
                monitor_provider(
                    progress.provider, as_of_date=AS_OF
                ).counts.needs_review
                == 0
            )

            await conn.execute(
                "DELETE FROM providers WHERE id=%s", (seeded_provider.id,)
            )
            assert await load_progress(conn, local_run, AS_OF, workspace_id=await workspace_id(conn)) is None

    asyncio.run(read())


def test_legacy_sent_to_candidate_capture_keeps_old_counts_and_is_outdated(
    client, seeded_provider, db_url
):
    with psycopg.connect(db_url) as conn:
        conn.execute(
            "UPDATE requirements SET status='Sent to candidate' WHERE provider_id=%s AND requirement_definition_id IN (SELECT id FROM requirement_definitions WHERE name='Drug screening')",
            (seeded_provider.id,),
        )

    async def check():
        from app.repository.qa_progress import capture_progress, load_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            await lock_provider(conn, seeded_provider.id, workspace_id=await workspace_id(conn))
            await conn.execute(
                "ALTER TABLE qa_progress_snapshots ALTER COLUMN monitoring_rules_version SET DEFAULT '1'"
            )
            provider = await fetch_provider(conn, seeded_provider.id, workspace_id=await workspace_id(conn))
            run = await new_run(conn, provider)
            await capture_progress(conn, run, provider, AS_OF)
            await conn.execute(
                "ALTER TABLE qa_progress_snapshots ALTER COLUMN monitoring_rules_version SET DEFAULT '2'"
            )
            old = await load_progress(conn, run, AS_OF, workspace_id=await workspace_id(conn))
            assert old.monitoring_rules_version == "1"
            assert old.outdated
            assert (
                monitor_provider(
                    old.provider,
                    as_of_date=AS_OF,
                    monitoring_rules_version=old.monitoring_rules_version,
                ).counts.needs_review
                == 1
            )
            assert monitor_provider(provider, as_of_date=AS_OF).counts.needs_review == 0

    asyncio.run(check())
