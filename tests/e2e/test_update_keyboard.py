"""Return uses the existing update lifecycle without losing drafts or duplicating writes."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_checklist_edits import MANAGER, load
from tests.e2e.test_input_ai_feedback import hold_response


def watch_updates(page):
    requests = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith("/updates/analyze")
            else None
        ),
    )
    return requests


@pytest.mark.parametrize("role", ["manager", "proposer"])
def test_return_analyzes_exact_multiline_update(page, app_server, seeded_provider, role):
    load(page, app_server, role=role)
    field = page.get_by_label("Original update", exact=True)
    requests = watch_updates(page)
    field.fill("Drug screening completed.")
    field.press("Shift+Enter")
    field.press_sequentially("Insurance credentialing is still pending.")
    wording = "Drug screening completed.\nInsurance credentialing is still pending."
    expect(field).to_have_value(wording)
    assert requests == []
    field.press("Enter")
    expect(page.locator("#request-status")).to_contain_text("Update and suggestions saved")
    expect(field).to_have_value("")
    assert len(requests) == 1
    assert requests[0]["update_text"] == wording
    saved = page.request.get(
        app_server.url + f"/providers/{seeded_provider.id}/updates"
    ).json()
    assert len(saved) == 1
    assert saved[0]["update_text"] == wording


def test_return_ignores_blank_composition_repeats_and_modifiers(page, app_server):
    load(page, app_server)
    field = page.get_by_label("Original update", exact=True)
    requests = watch_updates(page)
    for wording in ("", "   "):
        field.fill(wording)
        field.press("Enter")
        expect(field).to_have_value(wording)
    field.fill("Drug screening completed.")
    for options in (
        {"isComposing": True}, {"keyCode": 229}, {"repeat": True},
        {"altKey": True}, {"ctrlKey": True}, {"metaKey": True},
    ):
        field.dispatch_event("keydown", {"key": "Enter", "bubbles": True, **options})
    page.evaluate(
        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
    )
    assert requests == []
    field.press("Enter")
    expect(page.locator("#request-status")).to_contain_text("Update and suggestions saved")
    assert len(requests) == 1


def test_return_while_analyzing_preserves_newer_draft_and_sends_once(page, app_server):
    load(page, app_server)
    field = page.get_by_label("Original update", exact=True)
    requests = watch_updates(page)
    release = hold_response(page, "/updates/analyze")
    try:
        field.fill("Drug screening completed.")
        field.press("Enter")
        expect(page.locator("#request-status")).to_have_text("Analyzing update…")
        field.fill("A newer fictional update.")
        field.press("Enter")
        field.press("Enter")
        expect(field).to_have_value("A newer fictional update.")
        assert len(requests) == 1
    finally:
        release.evaluate("release => release()")
    expect(page.locator("#request-status")).to_contain_text("Update and suggestions saved")
    expect(field).to_have_value("A newer fictional update.")
    assert len(requests) == 1


def test_return_does_not_analyze_archived_provider(page, app_server, seeded_provider):
    response = page.request.post(
        app_server.url + f"/providers/{seeded_provider.id}/archive", headers=MANAGER
    )
    assert response.ok
    load(page, app_server)
    page.locator("#provider-state").select_option("archived")
    expect(page.get_by_role("button", name="Analyze update", exact=True)).to_be_disabled()
    field = page.get_by_label("Original update", exact=True)
    requests = watch_updates(page)
    field.fill("Drug screening completed.")
    field.press("Enter")
    expect(field).to_have_value("Drug screening completed.")
    assert requests == []
