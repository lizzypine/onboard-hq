"""Form-first requirement editing protects exact, unsaved browser drafts."""

import pytest
from playwright.sync_api import expect

from tests.e2e.requirement_ui import expand_history
from tests.e2e.test_checklist_edits import (
    MANAGER,
    load,
    open_editor,
    read_edits,
    read_provider,
    row,
)
from tests.test_checklist_edits import edit_body, endpoint
from tests.test_status_choices import choice


def open_edit(page, server, name="Hawaii dental license"):
    load(page, server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    row(page, name).get_by_role("button", name=name, exact=True).click()
    dialog = page.locator("#history-dialog")
    return dialog, dialog.get_by_role("group", name="Edit " + name, exact=True)


def test_form_first_hierarchy_and_original_values_replace_redundant_content(
    page, app_server
):
    dialog, group = open_edit(page, app_server)
    expect(
        dialog.get_by_role("heading", name="Edit requirement", exact=True)
    ).to_be_visible()
    expect(dialog.locator("#history-context")).to_have_text("Dr. Kekoa Ejemplo")
    expect(dialog.get_by_label("Requirement", exact=True)).to_have_value(
        row(page, "Hawaii dental license").get_attribute("data-requirement-id")
    )
    expect(group).to_be_visible()
    expect(dialog.get_by_role("region", name="Current saved values")).to_have_count(0)
    expect(group).not_to_contain_text("Unchanged")
    expect(group).not_to_contain_text("Previously:")
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    comment = group.get_by_label("Add a comment (optional)", exact=True)
    expect(comment).to_have_attribute("placeholder", "Add context about this update…")
    expect(group).to_contain_text("included in the update history")
    section = dialog.locator("#history-disclosure")
    expect(section).not_to_have_attribute("open", "")
    expand_history(dialog)
    expect(
        section.get_by_role("button", name="Refresh history", exact=True)
    ).to_be_visible()
    assert group.evaluate(
        "node => node.compareDocumentPosition(document.getElementById('history-section')) & Node.DOCUMENT_POSITION_FOLLOWING"
    )
    status = group.get_by_role("combobox", name="Checklist status", exact=True)
    assert status.evaluate(
        "node => document.querySelectorAll('[id=\"' + node.id + '\"]').length === 1"
    )
    status.select_option("Pending")
    expect(group).to_contain_text("Previously: Received")
    expect(group.locator(".checklist-unsaved")).to_have_text("Unsaved changes")
    expect(group.get_by_role("button", name="Save changes", exact=True)).to_be_enabled()
    status.select_option("Received")
    expect(group).not_to_contain_text("Previously:")
    expect(group.locator(".checklist-unsaved")).to_be_hidden()
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    dialog.get_by_label("Requirement", exact=True).select_option("")
    expand_history(dialog)
    expect(
        dialog.get_by_role("heading", name="Update history", exact=True)
    ).to_have_count(1)
    expect(
        dialog.get_by_role("region", name="Saved activity", exact=True)
    ).to_be_visible()


@pytest.mark.parametrize("route", ["close", "escape", "cancel", "backdrop"])
@pytest.mark.parametrize("discard", [False, True])
def test_every_modal_close_route_confirms_dirty_changes_without_writing(
    page, app_server, seeded_provider, route, discard
):
    dialog, group = open_edit(page, app_server)
    group.get_by_role("combobox", name="Checklist status").select_option("Pending")
    group.get_by_label("Add a comment (optional)", exact=True).fill("Unsent context")
    prompts = []

    def answer(prompt):
        prompts.append(prompt.message)
        prompt.accept() if discard else prompt.dismiss()

    page.once("dialog", answer)
    if route == "close":
        dialog.locator(".history-close").click()
    elif route == "escape":
        page.keyboard.press("Escape")
    elif route == "backdrop":
        page.mouse.click(2, 2)
    else:
        group.get_by_role("button", name="Cancel", exact=True).click()
    assert len(prompts) == 1 and "unsaved changes" in prompts[0].lower()
    if discard:
        expect(dialog).to_be_hidden()
        expect(page.locator(".checklist-fields")).to_have_count(0)
        expect(
            row(page, "Hawaii dental license").get_by_role(
                "button", name="Hawaii dental license", exact=True
            )
        ).to_be_focused()
    else:
        expect(dialog).to_be_visible()
        expect(
            group.get_by_label("Add a comment (optional)", exact=True)
        ).to_have_value("Unsent context")
        expect(group.get_by_role("combobox", name="Checklist status")).to_have_value(
            "Pending"
        )
    assert read_edits(page, app_server, seeded_provider.id) == []
    assert (
        page.request.get(
            app_server.url + f"/providers/{seeded_provider.id}/comments"
        ).json()
        == []
    )


def test_requirement_switch_protects_partial_invalid_dates_then_discards_on_consent(
    page, app_server, seeded_provider
):
    dialog, group = open_edit(page, app_server)
    date = group.get_by_label("Expected completion date", exact=True)
    date.fill("2026-12-01")
    date.press("Home")
    date.press("Delete")
    assert date.evaluate("node => node.validity.badInput")
    expect(group.locator(".checklist-unsaved")).to_have_text("Unsaved changes")
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    picker = dialog.get_by_label("Requirement", exact=True)
    original_id = picker.input_value()
    other = next(
        item for item in seeded_provider.requirements if item.name == "Drug screening"
    )
    page.once("dialog", lambda prompt: prompt.dismiss())
    picker.select_option(str(other.id))
    expect(picker).to_have_value(original_id)
    assert date.evaluate("node => node.validity.badInput")
    page.once("dialog", lambda prompt: prompt.accept())
    picker.select_option(str(other.id))
    expect(picker).to_have_value(str(other.id))
    next_group = dialog.get_by_role("group", name="Edit Drug screening", exact=True)
    expect(next_group.get_by_role("combobox", name="Checklist status")).to_have_value(
        "Scheduled"
    )
    expect(
        next_group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    expect(next_group.locator(".checklist-unsaved")).to_be_hidden()
    assert read_edits(page, app_server, seeded_provider.id) == []


@pytest.mark.parametrize("route", ["escape", "cancel", "backdrop"])
def test_nonmanager_readonly_values_and_comment_draft_use_the_same_close_guard(
    page, app_server, route
):
    load(page, app_server)
    row(page).get_by_role("button", name="Drug screening", exact=True).click()
    dialog = page.locator("#history-dialog")
    values = dialog.get_by_role("group", name="Saved requirement values", exact=True)
    expect(values.get_by_label("Status", exact=True)).to_have_value("Scheduled")
    expect(values.get_by_label("Status", exact=True)).to_have_attribute("readonly", "")
    expect(dialog.get_by_role("combobox", name="Checklist status")).to_have_count(0)
    dialog.get_by_role("button", name="Add comment", exact=True).click()
    comment = dialog.get_by_label("Add a comment (optional)", exact=True)
    comment.fill("Only a comment draft")
    page.once("dialog", lambda prompt: prompt.dismiss())
    if route == "escape":
        page.keyboard.press("Escape")
    elif route == "backdrop":
        page.mouse.click(2, 2)
    else:
        dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(dialog).to_be_visible()
    expect(comment).to_have_value("Only a comment draft")
    page.once("dialog", lambda prompt: prompt.accept())
    if route == "escape":
        page.keyboard.press("Escape")
    elif route == "backdrop":
        page.mouse.click(2, 2)
    else:
        dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(dialog).to_be_hidden()


def test_comment_only_and_real_changes_keep_save_routing_and_clear_dirty_state(
    page, app_server, seeded_provider
):
    before = read_provider(page, app_server, seeded_provider.id)
    dialog, group = open_edit(page, app_server)
    group.get_by_label("Add a comment (optional)", exact=True).fill("Sent for review")
    with page.expect_response(
        lambda response: (
            response.request.method == "POST" and response.url.endswith("/comments")
        )
    ) as saved_comment:
        group.get_by_role("button", name="Save comment", exact=True).click()
    assert saved_comment.value.status == 201
    expect(dialog.locator("#history-entries")).to_contain_text("Sent for review")
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value("")
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    assert read_provider(page, app_server, seeded_provider.id) == before
    group.get_by_role("combobox", name="Checklist status").select_option("Pending")
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Waiting for confirmation"
    )
    with page.expect_response(
        lambda response: (
            response.request.method == "POST" and response.url.endswith("/edits")
        )
    ) as saved_edit:
        group.get_by_role("button", name="Save changes", exact=True).click()
    assert saved_edit.value.status == 201
    expand_history(dialog)
    card = dialog.get_by_role(
        "article", name="Manager checklist edit: Hawaii dental license", exact=True
    )
    expect(card).to_contain_text("Received → Pending")
    expect(card).to_contain_text("Saved by simulated Manager")
    expect(card).to_contain_text("Waiting for confirmation")
    expect(card).not_to_contain_text("Expected completion date:")
    expect(
        card.get_by_role("heading", name="Hawaii dental license", exact=True)
    ).to_have_count(0)
    expect(card.locator("time")).to_have_attribute(
        "datetime", saved_edit.value.json()["created_at"]
    )
    expect(group.locator(".checklist-unsaved")).to_be_hidden()
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()


def test_comment_validation_and_revert_do_not_allow_empty_or_invalid_saves(
    page, app_server
):
    dialog, group = open_edit(page, app_server)
    comment = group.get_by_label("Add a comment (optional)", exact=True)
    comment.fill("x" * 2001)
    expect(group).to_contain_text("Use 2,000 characters or fewer.")
    expect(
        group.get_by_role("button", name="Save comment", exact=True)
    ).to_be_disabled()
    expect(group.locator(".checklist-unsaved")).to_have_text("Unsaved changes")
    comment.fill("   ")
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    expect(group.locator(".checklist-unsaved")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


@pytest.mark.parametrize("kind", ["edit", "comment"])
@pytest.mark.parametrize("close_route", ["escape", "backdrop"])
def test_frozen_save_survives_modal_close_without_discard_or_new_identity(
    page, app_server, seeded_provider, kind, close_route
):
    dialog, group = open_edit(page, app_server)
    suffix = "/edits" if kind == "edit" else "/comments"
    key = (
        "onboard-hq:pending-checklist-edit:v2"
        if kind == "edit"
        else "onboard-hq:pending-comment:v1"
    )
    requests = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith(suffix)
            else None
        ),
    )
    if kind == "edit":
        group.get_by_role("combobox", name="Checklist status").select_option("Pending")
    else:
        group.get_by_label("Add a comment (optional)", exact=True).fill(
            "Frozen comment"
        )

    def lose_response(route):
        assert route.fetch().status == 201
        route.abort()

    pattern = "**/requirements/*" + suffix
    page.route(pattern, lose_response)
    group.get_by_role(
        "button", name="Save changes" if kind == "edit" else "Save comment", exact=True
    ).click()
    feedback = dialog.locator(
        "#history-edit-status" if kind == "edit" else "#history-comment-status"
    )
    expect(feedback).to_contain_text("could not be confirmed")
    frozen = page.evaluate("key => sessionStorage.getItem(key)", key)
    assert frozen
    if close_route == "backdrop":
        page.mouse.click(2, 2)
    else:
        page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    assert page.evaluate("key => sessionStorage.getItem(key)", key) == frozen
    row(page, "Hawaii dental license").get_by_role(
        "button", name="Hawaii dental license", exact=True
    ).click()
    expect(group.get_by_role("combobox", name="Checklist status")).to_be_disabled()
    page.unroute(pattern, lose_response)
    retry = dialog.get_by_role(
        "button",
        name="Retry checklist save" if kind == "edit" else "Retry saved comment",
        exact=True,
    )
    retry.click()
    expect(retry).to_be_hidden()
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    expect(dialog).not_to_contain_text("could not be confirmed")
    assert page.evaluate("key => sessionStorage.getItem(key)", key) is None
    if kind == "edit":
        assert len(requests) == 2 and requests[0] == requests[1]
        assert len(read_edits(page, app_server, seeded_provider.id)) == 1
    else:
        assert len(requests) == 1
        assert (
            len(
                page.request.get(
                    app_server.url + f"/providers/{seeded_provider.id}/comments"
                ).json()
            )
            == 1
        )


def test_dialog_form_stays_aligned_and_keyboard_accessible_on_small_screens(
    page, app_server, tmp_path
):
    dialog, group = open_edit(page, app_server)
    desktop_controls = [
        group.get_by_role("combobox", name="Checklist status"),
        group.get_by_label("Expected completion date", exact=True),
        group.get_by_label("Deadline", exact=True),
    ]
    desktop_boxes = [control.bounding_box() for control in desktop_controls]
    assert (
        max(box["y"] for box in desktop_boxes) - min(box["y"] for box in desktop_boxes)
        < 1
    )
    dialog.screenshot(path=tmp_path / "edit-requirement-desktop.png")
    page.set_viewport_size({"width": 390, "height": 700})
    assert dialog.evaluate("node => node.scrollWidth === node.clientWidth")
    controls = [
        group.get_by_role("combobox", name="Checklist status"),
        group.get_by_label("Expected completion date", exact=True),
        group.get_by_label("Deadline", exact=True),
    ]
    boxes = [control.bounding_box() for control in controls]
    assert all(
        box and box["x"] == boxes[0]["x"] and abs(box["width"] - boxes[0]["width"]) < 1
        for box in boxes
    )
    assert boxes[0]["y"] < boxes[1]["y"] < boxes[2]["y"]
    for _ in range(20):
        page.keyboard.press("Tab")
        assert dialog.evaluate("node => node.contains(document.activeElement)")
    dialog.screenshot(path=tmp_path / "edit-requirement-mobile.png")


@pytest.mark.parametrize("modification", ["status", "comment"])
@pytest.mark.parametrize("held_key", [False, True])
def test_native_segment_date_validation_is_live_and_rechecked_before_submission(
    page, app_server, seeded_provider, modification, held_key
):
    _dialog, group = open_edit(page, app_server)
    if modification == "status":
        group.get_by_role("combobox", name="Checklist status").select_option("Pending")
    else:
        group.get_by_label("Add a comment (optional)", exact=True).fill("Valid comment")
    save = group.locator("button.primary")
    expect(save).to_be_enabled()
    writes = []
    page.on(
        "request",
        lambda request: (
            writes.append(request.url) if request.method == "POST" else None
        ),
    )
    date = group.get_by_label("Expected completion date", exact=True)
    date.focus()
    if held_key:
        page.keyboard.down("ArrowUp")
        assert date.evaluate("node => node.value === '' && node.validity.badInput")
        save.dispatch_event("click")
        page.keyboard.up("ArrowUp")
    else:
        date.press("ArrowUp")
    assert date.evaluate("node => node.value === '' && node.validity.badInput")
    expect(
        group.get_by_text("Enter a complete valid date.", exact=True)
    ).to_be_visible()
    expect(save).to_be_disabled()
    expect(group.locator(".checklist-unsaved")).to_have_text("Unsaved changes")
    assert writes == []
    assert read_edits(page, app_server, seeded_provider.id) == []
    assert (
        page.request.get(
            app_server.url + f"/providers/{seeded_provider.id}/comments"
        ).json()
        == []
    )


def test_recovered_edit_after_refresh_clears_its_already_committed_attached_comment(
    page, app_server, seeded_provider
):
    dialog, group = open_edit(page, app_server)
    group.get_by_role("combobox", name="Checklist status").select_option("Pending")
    comment = group.get_by_label("Add a comment (optional)", exact=True)
    comment.fill("Attached exactly once")
    attempts = []
    page.on(
        "request",
        lambda request: (
            attempts.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith("/edits")
            else None
        ),
    )

    def lose_response(route):
        assert route.fetch().status == 201
        route.abort()

    page.route("**/requirements/*/edits", lose_response)
    group.get_by_role("button", name="Save changes", exact=True).click()
    expect(dialog.locator("#history-edit-status")).to_contain_text(
        "could not be confirmed"
    )
    page.unroute("**/requirements/*/edits", lose_response)
    expand_history(dialog)
    dialog.get_by_role("button", name="Refresh history", exact=True).click()
    expect(dialog.locator("#history-status")).to_contain_text("History is up to date")
    retry = dialog.get_by_role("button", name="Retry checklist save", exact=True)
    retry.click()
    expect(retry).to_be_hidden()
    expect(comment).to_have_value("")
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    expect(group.locator(".checklist-unsaved")).to_be_hidden()
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    edits = read_edits(page, app_server, seeded_provider.id)
    assert len(edits) == 1 and edits[0]["comment"] == "Attached exactly once"
    assert (
        page.request.get(
            app_server.url + f"/providers/{seeded_provider.id}/comments"
        ).json()
        == []
    )


@pytest.mark.parametrize("outcome", ["conflict", "failed_refresh", "archive"])
def test_concurrent_changes_retain_unsent_comment_and_show_saved_values(
    page, app_server, seeded_provider, outcome
):
    dialog, group = open_edit(page, app_server)
    requirement = next(
        item
        for item in read_provider(page, app_server, seeded_provider.id)["requirements"]
        if item["name"] == "Hawaii dental license"
    )
    group.get_by_role("combobox", name="Checklist status").select_option("Pending")
    comment = group.get_by_label("Add a comment (optional)", exact=True)
    comment.fill("Keep this administrative context")
    if outcome == "archive":
        assert (
            page.request.post(
                app_server.url + f"/providers/{seeded_provider.id}/archive",
                headers=MANAGER,
            ).status
            == 200
        )
        expand_history(dialog)
        dialog.get_by_role("button", name="Refresh history", exact=True).click()
        expect(dialog.locator("#history-context")).to_contain_text("Archived")
        expect(dialog.locator("#history-edit-status")).to_contain_text(
            "retained for reading or copying"
        )
        expect(
            dialog.get_by_role("group", name="Saved requirement values").get_by_label(
                "Status", exact=True
            )
        ).to_have_value("Received")
        expect(comment).to_have_attribute("readonly", "")
        expect(group.locator(".checklist-edit-grid")).to_be_hidden()
        assert read_edits(page, app_server, seeded_provider.id) == []
    else:
        response = page.request.post(
            app_server.url + endpoint(seeded_provider.id, requirement["id"]),
            headers=MANAGER,
            data=edit_body(requirement, status="Incomplete"),
        )
        assert response.status == 201
        if outcome == "failed_refresh":
            page.route(
                "**/providers/*/dashboard",
                lambda route: route.fulfill(status=503, json={"detail": "Unavailable"}),
            )
        group.get_by_role("button", name="Save changes", exact=True).click()
        expect(dialog.locator("#history-edit-status")).to_contain_text("changed")
        expect(comment).to_have_value("Keep this administrative context")
        if outcome == "failed_refresh":
            expect(comment).to_have_attribute("readonly", "")
            expect(
                group.get_by_role("button", name="Save comment", exact=True)
            ).to_be_disabled()
            page.unroute("**/providers/*/dashboard")
            expand_history(dialog)
            dialog.get_by_role("button", name="Refresh history", exact=True).click()
        expect(group.get_by_role("combobox", name="Checklist status")).to_have_value(
            "Incomplete"
        )
        expect(
            group.get_by_role("button", name="Save comment", exact=True)
        ).to_be_enabled()
        assert len(read_edits(page, app_server, seeded_provider.id)) == 1
    expect(comment).to_have_value("Keep this administrative context")
    assert (
        page.request.get(
            app_server.url + f"/providers/{seeded_provider.id}/comments"
        ).json()
        == []
    )


def test_inline_editor_actions_remain_inside_the_mobile_viewport(page, app_server):
    group = open_editor(page, app_server)
    page.set_viewport_size({"width": 390, "height": 700})
    for name in ["Cancel", "Save changes"]:
        bounds = group.get_by_role("button", name=name, exact=True).bounding_box()
        assert bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= 390, bounds


@pytest.mark.parametrize("kind", ["edit", "comment"])
def test_saved_feedback_does_not_follow_a_different_requirement(
    page, app_server, seeded_provider, kind
):
    dialog, group = open_edit(page, app_server)
    if kind == "edit":
        group.get_by_role("combobox", name="Checklist status").select_option("Pending")
    else:
        group.get_by_label("Add a comment (optional)", exact=True).fill(
            "Saved only on this requirement"
        )
    group.get_by_role(
        "button", name="Save changes" if kind == "edit" else "Save comment", exact=True
    ).click()
    expect(dialog.locator("#history-edit-status")).to_contain_text("saved")
    other = next(
        item for item in seeded_provider.requirements if item.name == "Drug screening"
    )
    dialog.get_by_label("Requirement", exact=True).select_option(str(other.id))
    expand_history(dialog)
    expect(dialog.get_by_role("combobox", name="Checklist status")).to_have_value(
        "Scheduled"
    )
    expect(dialog.locator("#history-edit-status")).to_be_empty()
    expect(dialog.locator("#history-comment-status")).to_be_empty()


def test_refresh_updates_status_vocabulary_without_replacing_partial_date_or_comment(
    page, app_server, seeded_provider
):
    dialog, group = open_edit(page, app_server)
    date = group.get_by_label("Expected completion date", exact=True)
    date.fill("2026-12-01")
    date.press("Home")
    date.press("Delete")
    group.get_by_label("Add a comment (optional)", exact=True).fill("Keep this draft")
    requirement = next(
        item
        for item in read_provider(page, app_server, seeded_provider.id)["requirements"]
        if item["name"] == "Hawaii dental license"
    )
    response = page.request.post(
        app_server.url + "/status-choices",
        headers=MANAGER,
        data=choice("Awaiting credential check", requirement),
    )
    assert response.status == 201
    expand_history(dialog)
    dialog.get_by_role("button", name="Refresh history", exact=True).click()
    expect(dialog.locator("#history-status")).to_contain_text("History is up to date")
    select = group.get_by_role("combobox", name="Checklist status")
    expect(
        select.get_by_role("option", name="Awaiting credential check", exact=True)
    ).to_have_count(1)
    expect(select).to_have_value("Received")
    assert date.evaluate("node => node.validity.badInput")
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        "Keep this draft"
    )
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()


def test_backdrop_dismissal_ignores_inside_clicks_and_drags(page, app_server):
    dialog, _group = open_edit(page, app_server)
    dialog.locator("#history-heading").click()
    expect(dialog).to_be_visible()
    box = dialog.bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 20)
    page.mouse.down()
    page.mouse.move(2, 2)
    page.mouse.up()
    expect(dialog).to_be_visible()
    page.mouse.click(2, 2)
    expect(dialog).to_be_hidden()
    expect(
        row(page, "Hawaii dental license").get_by_role(
            "button", name="Hawaii dental license", exact=True
        )
    ).to_be_focused()
