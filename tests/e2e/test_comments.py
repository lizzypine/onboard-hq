"""Real-browser comments with immutable history and unchanged progress."""

import pytest
from playwright.sync_api import expect

from tests.e2e.requirement_ui import close_requirement, expand_history
from tests.e2e.test_checklist_edits import load, open_editor, read_provider, row
from tests.e2e.test_requirement_history import open_item_history, submit


def comments(page, server, provider_id):
    return page.request.get(server.url + f"/providers/{provider_id}/comments").json()


def open_composer(page, name="Drug screening"):
    dialog = open_item_history(page, name)
    group = dialog.get_by_role("group", name="Edit " + name, exact=True)
    if group.is_visible():
        group.get_by_label("Add a comment (optional)", exact=True).focus()
    else:
        dialog.get_by_role("button", name="Add comment", exact=True).click()
        group = dialog.get_by_role("group", name="Add a comment", exact=True)
    expect(group).to_be_visible()
    return dialog, group


@pytest.mark.parametrize("role", ["proposer", "manager"])
def test_comment_only_retains_values_history_and_safe_multiline_text(
    page, app_server, seeded_provider, role
):
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option(role)
    before = read_provider(page, app_server, seeded_provider.id)
    dialog, group = open_composer(page)
    field = group.get_by_label("Add a comment (optional)", exact=True)
    expect(field).to_be_focused()
    expect(group.locator("button.primary")).to_be_disabled()
    note = "Sent out to candidate\n<script>window.commentExecuted = true</script>"
    field.fill(note)
    group.get_by_role("button", name="Save comment", exact=True).click()
    card = dialog.get_by_role("article", name="Comment: Drug screening", exact=True)
    expect(card).to_contain_text(note)
    assert read_provider(page, app_server, seeded_provider.id) == before
    assert page.evaluate("window.commentExecuted") is None
    assert len(comments(page, app_server, seeded_provider.id)) == 1
    page.reload()
    dialog = open_item_history(page)
    expect(
        dialog.get_by_role("article", name="Comment: Drug screening")
    ).to_contain_text(note)
    other = next(
        r for r in seeded_provider.requirements if r.name == "Hawaii dental license"
    )
    dialog.get_by_label("Requirement", exact=True).select_option(str(other.id))
    expand_history(dialog)
    expect(dialog.get_by_role("article", name="Comment: Drug screening")).to_have_count(
        0
    )


def test_comment_draft_survives_declined_close_and_filter_and_can_cancel(
    page, app_server, seeded_provider
):
    load(page, app_server)
    dialog, group = open_composer(page)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Sent out to candidate"
    )
    page.once("dialog", lambda prompt: prompt.dismiss())
    page.keyboard.press("Escape")
    expect(dialog).to_be_visible()
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        "Sent out to candidate"
    )
    other = next(
        r for r in seeded_provider.requirements if r.name == "Hawaii dental license"
    )
    selected = dialog.get_by_label("Requirement", exact=True).input_value()
    page.once("dialog", lambda prompt: prompt.dismiss())
    dialog.get_by_label("Requirement", exact=True).select_option(str(other.id))
    expand_history(dialog)
    expect(dialog.get_by_label("Requirement", exact=True)).to_have_value(selected)
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        "Sent out to candidate"
    )
    page.once("dialog", lambda prompt: prompt.accept())
    group.get_by_role("button", name="Cancel", exact=True).click()
    assert comments(page, app_server, seeded_provider.id) == []
    expect(dialog).to_be_hidden()
    dialog = open_item_history(page)
    dialog.get_by_label("Requirement", exact=True).select_option(str(other.id))
    expand_history(dialog)
    expect(
        dialog.get_by_label("Requirement", exact=True).locator("option:checked")
    ).to_have_text(other.name)


def test_comment_lost_response_reload_recovers_without_duplicate(
    page, app_server, seeded_provider
):
    load(page, app_server)
    dialog, group = open_composer(page)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Sent out to candidate"
    )

    def lose_response(route):
        response = route.fetch()
        assert response.status == 201
        route.abort()

    page.route("**/requirements/*/comments", lose_response)
    group.get_by_role("button", name="Save comment", exact=True).click()
    expect(dialog.locator("#history-comment-status")).to_contain_text(
        "could not be confirmed"
    )
    page.unroute("**/requirements/*/comments")
    page.reload()
    dialog = open_item_history(page)
    expect(
        dialog.get_by_role("article", name="Comment: Drug screening")
    ).to_contain_text("Sent out to candidate")
    assert len(comments(page, app_server, seeded_provider.id)) == 1
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:pending-comment:v1')") is None
    )


def test_manager_shared_editor_saves_comment_only_and_attached_comment(
    page, app_server, seeded_provider
):
    group = open_editor(page, app_server)
    before = read_provider(page, app_server, seeded_provider.id)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Sent out to candidate"
    )
    group.get_by_role("button", name="Save comment", exact=True).click()
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value("")
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    assert read_provider(page, app_server, seeded_provider.id) == before
    dialog = open_item_history(page)
    expect(
        dialog.get_by_role("article", name="Comment: Drug screening")
    ).to_contain_text("Sent out to candidate")
    group = dialog.get_by_role("group", name="Edit Drug screening", exact=True)
    group.get_by_role("combobox", name="Checklist status").select_option("Completed")
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Candidate confirmed completion"
    )
    group.get_by_role("button", name="Save changes", exact=True).click()
    expect(
        dialog.get_by_role("article", name="Manager checklist edit: Drug screening")
    ).to_contain_text("Candidate confirmed completion")
    assert len(comments(page, app_server, seeded_provider.id)) == 1


@pytest.mark.parametrize("action", ["Approve", "Approve with corrections", "Reject"])
def test_comment_attaches_to_independent_review_decision(
    page, app_server, seeded_provider, action
):
    submit(page, app_server, seeded_provider.id)
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    card = page.locator(".suggestion").filter(
        has=page.get_by_role("heading", name="Drug screening", exact=True)
    )
    if action == "Approve with corrections":
        card.get_by_label("Reviewed status", exact=True).select_option("Incomplete")
    card.get_by_label("Comment (optional)", exact=True).fill("Sent out to candidate")
    card.get_by_role("button", name=action, exact=True).click()
    expect(page.locator("#request-status")).to_contain_text("Manager decision saved")
    dialog = open_item_history(page)
    expect(dialog.locator("#history-entries")).to_contain_text("Sent out to candidate")
    assert comments(page, app_server, seeded_provider.id) == []


def test_comment_composer_mobile_keyboard_and_archive_guard(
    page, app_server, seeded_provider, tmp_path
):
    load(page, app_server)
    dialog, group = open_composer(page)
    page.set_viewport_size({"width": 390, "height": 680})
    assert dialog.evaluate("node => node.scrollWidth === node.clientWidth")
    for _ in range(18):
        page.keyboard.press("Tab")
        assert dialog.evaluate("node => node.contains(document.activeElement)")
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Sent out to candidate"
    )
    dialog.screenshot(path=tmp_path / "requirement-comment-mobile.png")
    page.once("dialog", lambda prompt: prompt.accept())
    group.get_by_role("button", name="Cancel", exact=True).click()
    page.keyboard.press("Escape")
    response = page.request.post(
        app_server.url + f"/providers/{seeded_provider.id}/archive",
        headers={"X-Demo-Role": "manager"},
    )
    assert response.status == 200
    page.locator("#provider-state").select_option("archived")
    expect(
        row(page).get_by_role("button", name="Add comment", exact=True)
    ).to_have_count(0)
    dialog = open_item_history(page)
    expect(dialog.get_by_role("button", name="Add comment", exact=True)).to_be_hidden()


def test_review_comment_lost_response_reload_is_read_only_recovered(
    page, app_server, seeded_provider
):
    submit(page, app_server, seeded_provider.id)
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    card = page.locator(".suggestion").first
    card.get_by_label("Comment (optional)", exact=True).fill("Sent out to candidate")

    def lose_response(route):
        response = route.fetch()
        assert response.status == 200
        route.abort()

    page.route("**/suggestions/*/review", lose_response)
    card.get_by_role("button", name="Approve", exact=True).click()
    expect(page.locator("#request-status")).to_contain_text("could not be confirmed")
    page.unroute("**/suggestions/*/review")
    writes = []
    page.on(
        "request",
        lambda request: (
            writes.append(request.url) if request.method == "POST" else None
        ),
    )
    page.reload()
    dialog = open_item_history(page)
    expect(dialog.locator("#history-entries")).to_contain_text("Sent out to candidate")
    assert writes == []
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:pending-review:v1')") is None
    )


def test_comment_drafts_block_role_refresh_and_lifecycle_discard(page, app_server):
    group = open_editor(page, app_server)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Sent out to candidate"
    )
    # Native modality makes dashboard controls inert; dispatch directly to also
    # exercise the controller guards against external/programmatic role changes.
    page.get_by_role("button", name="Refresh data", exact=True).evaluate(
        "node => node.click()"
    )
    expect(page.locator("#request-status")).to_contain_text("Save or cancel")
    writes = []
    page.on(
        "request",
        lambda request: (
            writes.append(request.url) if request.method == "POST" else None
        ),
    )
    page.get_by_role("button", name="Archive provider", exact=True).evaluate(
        "node => node.click()"
    )
    expect(page.locator("#request-status")).to_contain_text("Save or cancel")
    assert writes == []
    page.get_by_label("Simulated role", exact=True).evaluate(
        "node => { node.value = 'proposer'; node.dispatchEvent(new Event('change')); }"
    )
    expect(page.get_by_label("Simulated role", exact=True)).to_have_value("manager")
    expect(page.locator("body")).to_have_attribute("data-demo-role", "manager")
    expect(page.get_by_text("Manager mode", exact=True)).to_be_visible()
    open_item_history(page)
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        "Sent out to candidate"
    )


@pytest.mark.parametrize("recovery", ["Retry saved comment", "Refresh history"])
def test_editor_comment_only_recovery_closes_origin_without_duplicate(
    page, app_server, seeded_provider, recovery
):
    group = open_editor(page, app_server)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Sent out to candidate"
    )

    def lose_response(route):
        response = route.fetch()
        assert response.status == 201
        route.abort()

    page.route("**/requirements/*/comments", lose_response)
    group.get_by_role("button", name="Save comment", exact=True).click()
    expect(page.locator("#checklist-status")).to_contain_text("could not be confirmed")
    page.unroute("**/requirements/*/comments")
    dialog = open_item_history(page)
    expect(dialog.locator("#history-comment-status")).to_contain_text(
        "could not be confirmed"
    )
    dialog.get_by_role("button", name=recovery, exact=True).click()
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value("")
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    assert len(comments(page, app_server, seeded_provider.id)) == 1


def test_comment_close_guard_prevents_overlapping_editor_drafts(page, app_server):
    load(page, app_server)
    dialog, group = open_composer(page)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Original unsaved note"
    )
    page.once("dialog", lambda prompt: prompt.dismiss())
    page.keyboard.press("Escape")
    expect(dialog).to_be_visible()
    expect(
        page.get_by_role("group", name="Edit Drug screening", exact=True)
    ).to_have_count(0)
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        "Original unsaved note"
    )
    page.once("dialog", lambda prompt: prompt.accept())
    page.keyboard.press("Escape")
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    row(page).get_by_role("button").click()
    edit = page.get_by_role("group", name="Edit Drug screening", exact=True)
    expect(edit.get_by_label("Add a comment (optional)", exact=True)).to_have_value("")
    expect(edit.get_by_role("button", name="Save changes", exact=True)).to_be_disabled()


def test_definitive_comment_error_then_cancel_releases_editor_draft(page, app_server):
    group = open_editor(page, app_server)
    group.get_by_label("Add a comment (optional)", exact=True).fill("Unsent note")
    page.route(
        "**/requirements/*/comments",
        lambda route: route.fulfill(
            status=422, json={"detail": "Synthetic validation failure"}
        ),
    )
    group.get_by_role("button", name="Save comment", exact=True).click()
    expect(page.locator("#checklist-status")).to_contain_text(
        "Synthetic validation failure"
    )
    page.once("dialog", lambda prompt: prompt.accept())
    group.get_by_role("button", name="Cancel", exact=True).click()
    page.get_by_label("Simulated role", exact=True).select_option("proposer")
    expect(page.get_by_label("Simulated role", exact=True)).to_have_value("proposer")


def test_review_draft_comment_survives_requirement_change(
    page, app_server, seeded_provider
):
    from tests.e2e.test_checklist_edits import save_editor

    submit(page, app_server, seeded_provider.id)
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    review = page.locator(".suggestion").first
    review.get_by_label("Comment (optional)", exact=True).fill(
        "Retain this review explanation"
    )
    row(page).get_by_role("button").click()
    group = page.get_by_role("group", name="Edit Drug screening", exact=True)
    group.get_by_label("Deadline", exact=True).fill("2026-12-01")
    save_editor(page, group)
    close_requirement(page)
    expect(review.get_by_label("Comment (optional)", exact=True)).to_have_value(
        "Retain this review explanation"
    )
    review.get_by_role("button", name="Reject", exact=True).click()
    expect(page.locator("#request-status")).to_contain_text("Manager decision saved")
    expect(open_item_history(page).locator("#history-entries")).to_contain_text(
        "Retain this review explanation"
    )


def test_checklist_draft_comment_survives_concurrent_approved_suggestion(
    page, app_server, seeded_provider
):
    submit(page, app_server, seeded_provider.id)
    group = open_editor(page, app_server)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Retain this checklist explanation"
    )
    updates = page.request.get(
        app_server.url + f"/providers/{seeded_provider.id}/updates"
    ).json()
    suggestion = updates[0]["suggestions"][0]
    response = page.request.post(
        app_server.url + f"/suggestions/{suggestion['id']}/review",
        headers={"X-Demo-Role": "manager"},
        data={"action": "approve"},
    )
    assert response.status == 200
    dialog = page.locator("#history-dialog")
    expand_history(dialog)
    dialog.get_by_role("button", name="Refresh history", exact=True).click()
    expect(dialog.locator("#history-status")).to_contain_text("up to date")
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        "Retain this checklist explanation"
    )
    expect(group.get_by_role("combobox", name="Checklist status")).to_have_value(
        "Completed"
    )


def test_browser_denied_session_storage_still_loads_and_saves_comment(
    page, app_server, seeded_provider
):
    page.add_init_script(
        "Object.defineProperty(window, 'sessionStorage', {get() { throw new DOMException('Storage blocked', 'SecurityError'); }});"
    )
    load(page, app_server)
    _dialog, group = open_composer(page)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "In-memory comment save"
    )
    group.get_by_role("button", name="Save comment", exact=True).click()
    expect(page.get_by_role("article", name="Comment: Drug screening")).to_contain_text(
        "In-memory comment save"
    )
    assert len(comments(page, app_server, seeded_provider.id)) == 1


def test_review_conflict_read_preserves_frozen_comment_until_terminal_comparison(
    page, app_server, seeded_provider
):
    submit(page, app_server, seeded_provider.id)
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    review = page.locator(".suggestion").first
    review.get_by_label("Comment (optional)", exact=True).fill(
        "Original retained comment"
    )

    def concurrent_decision(route):
        body = {**route.request.post_data_json, "comment": "Another manager's decision"}
        response = page.request.post(
            route.request.url, data=body, headers={"X-Demo-Role": "manager"}
        )
        assert response.status == 200
        route.fulfill(status=409, json={"detail": "Already reviewed"})

    page.route("**/suggestions/*/review", concurrent_decision)
    review.get_by_role("button", name="Approve", exact=True).click()
    expect(page.locator("#review-recovery-status")).to_contain_text("differs")
    retained = page.evaluate(
        "JSON.parse(sessionStorage.getItem('onboard-hq:pending-review:v1'))"
    )
    assert retained["body"]["comment"] == "Original retained comment"
