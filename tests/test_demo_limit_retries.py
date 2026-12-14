"""Already-saved identities reconcile before new-capacity and version checks."""

import pytest

from tests.demo_fixtures import (
    demo_client,
    demo_counts,
    fill_resource,
    selected_demo_provider,
)


@pytest.mark.parametrize(
    "resource,limit,field,changed",
    [
        ("providers", 10, "name", "Synthetic changed provider"),
        ("updates", 20, "update_text", "Synthetic changed administrative update."),
        ("comments", 100, "comment", "Synthetic changed comment."),
        ("edits", 100, "status", "Outstanding"),
        ("choices", 30, "label", "Synthetic changed choice"),
    ],
)
def test_matching_receipt_survives_full_quota_changed_receipt_conflicts(
    monkeypatch, db_url, seeded_provider, resource, limit, field, changed
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        path, body, saved = fill_resource(client, provider, resource, limit)
        workspace = client.get("/auth/session").json()["workspace_id"]
        before = demo_counts(db_url, workspace)
        response = client.post(path, json=body)
        assert response.status_code == (200 if resource == "updates" else 201), (
            response.text
        )
        assert response.json() == saved
        response = client.post(path, json={**body, field: changed})
        assert response.status_code == 409, response.text
        assert demo_counts(db_url, workspace) == before
