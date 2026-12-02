"""History editing shares Manager checklist persistence and one recoverable draft."""

import pytest
from playwright.sync_api import expect

from tests.e2e.requirement_ui import expand_history
from tests.e2e.test_checklist_edits import (
    MANAGER,
    editor,
    load,
    open_editor,
    read_edits,
    read_provider,
    row,
    save_editor,
)
from tests.e2e.test_requirement_history import open_item_history
from tests.test_checklist_edits import edit_body, endpoint


def open_history_editor(page, server):
    load(page, server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    dialog = open_item_history(page)
    dialog.get_by_role("combobox", name="Checklist status", exact=True).focus()
    return dialog, dialog.get_by_role("group", name="Edit Drug screening", exact=True)


def test_history_edit_saves_three_fields_and_retains_history_after_reload(
    page, app_server, seeded_provider
):
    dialog, group = open_history_editor(page, app_server)
    status = group.get_by_role("combobox", name="Checklist status", exact=True)
    expect(status.get_by_role("option")).to_have_text(
        [
            "Outstanding",
            "Pending",
            "Scheduled",
            "Incomplete",
            "Sent to candidate",
            "Completed",
            "Make a new choice…",
        ]
    )
    expect(group.get_by_role("button", name="Save changes")).to_be_disabled()
    status.select_option("Completed")
    group.get_by_label("Expected completion date", exact=True).fill("2026-12-01")
    group.get_by_label("Deadline", exact=True).fill("2026-12-02")
    saved = save_editor(page, group)
    expect(dialog).to_be_visible()
    expect(group.get_by_role("combobox", name="Checklist status")).to_have_value(
        "Completed"
    )
    expect(group.get_by_label("Expected completion date", exact=True)).to_have_value(
        "2026-12-01"
    )
    expect(group.get_by_label("Deadline", exact=True)).to_have_value("2026-12-02")
    expect(
        dialog.get_by_role("article", name="Manager checklist edit: Drug screening")
    ).to_be_visible()
    expect(dialog).to_contain_text("Scheduled → Completed")
    assert read_edits(page, app_server, seeded_provider.id) == [saved]
    page.reload()
    dialog = open_item_history(page)
    expect(dialog).to_contain_text("Scheduled → Completed")
    page.keyboard.press("Escape")
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    dialog = open_item_history(page)
    group = editor(page)
    group.get_by_label("Expected completion date", exact=True).fill("")
    group.get_by_label("Deadline", exact=True).fill("")
    save_editor(page, group)
    expect(group.get_by_label("Expected completion date", exact=True)).to_have_value("")
    expect(group.get_by_label("Deadline", exact=True)).to_have_value("")
    assert len(read_edits(page, app_server, seeded_provider.id)) == 2


def test_history_cancel_invalid_date_keyboard_and_mobile(
    page, app_server, seeded_provider, tmp_path
):
    dialog, group = open_history_editor(page, app_server)
    expect(group.get_by_role("combobox", name="Checklist status")).to_be_focused()
    page.keyboard.press("Tab")
    expect(
        group.get_by_role("button", name="About expected completion date")
    ).to_be_focused()
    expect(dialog.get_by_role("tooltip")).to_be_visible()
    date = group.get_by_label("Expected completion date", exact=True)
    date.fill("2026-12-01")
    date.press("Home")
    date.press("Delete")
    assert date.evaluate("node => node.validity.badInput")
    expect(group.get_by_role("button", name="Save changes")).to_be_disabled()
    page.set_viewport_size({"width": 390, "height": 680})
    assert dialog.evaluate("node => node.scrollWidth === node.clientWidth")
    for _ in range(15):
        page.keyboard.press("Tab")
        assert dialog.evaluate("node => node.contains(document.activeElement)")
    dialog.screenshot(path=tmp_path / "history-editor-mobile.png")
    page.once("dialog", lambda prompt: prompt.accept())
    group.get_by_role("button", name="Cancel", exact=True).click()
    expect(group).to_have_count(0)
    expect(dialog).to_be_hidden()
    expect(
        row(page).get_by_role("button", name="Drug screening", exact=True)
    ).to_be_focused()
    assert read_edits(page, app_server, seeded_provider.id) == []


def test_history_shows_saving_feedback_until_response_arrives(page, app_server):
    dialog, group = open_history_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status").select_option("Completed")
    held = []
    page.route("**/requirements/*/edits", lambda route: held.append(route))
    group.get_by_role("button", name="Save changes", exact=True).click()
    expect(dialog.locator("#history-edit-status")).to_contain_text(
        "Saving checklist changes"
    )
    expect(group.get_by_role("combobox", name="Checklist status")).to_be_disabled()
    assert len(held) == 1
    held[0].continue_()
    expect(group.get_by_role("combobox", name="Checklist status")).to_have_value(
        "Completed"
    )
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()


def test_history_edit_visibility_respects_role_archive_and_exact_selection(
    page, app_server, seeded_provider
):
    load(page, app_server)
    dialog = open_item_history(page)
    expect(dialog.get_by_role("button", name="Edit", exact=True)).to_be_hidden()
    page.keyboard.press("Escape")
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    page.get_by_role("button", name="All update history", exact=True).click()
    expect(dialog.get_by_role("button", name="Edit", exact=True)).to_be_hidden()
    requirement = next(
        r for r in seeded_provider.requirements if r.name == "Drug screening"
    )
    dialog.get_by_label("Requirement", exact=True).select_option(str(requirement.id))
    expand_history(dialog)
    expect(
        dialog.get_by_role("combobox", name="Checklist status", exact=True)
    ).to_be_visible()
    page.keyboard.press("Escape")
    response = page.request.post(
        app_server.url + f"/providers/{seeded_provider.id}/archive", headers=MANAGER
    )
    assert response.status == 200
    page.get_by_label("Provider view").select_option("archived")
    expect(row(page)).to_be_visible()
    dialog = open_item_history(page)
    expect(dialog.get_by_role("button", name="Edit", exact=True)).to_be_hidden()


def test_remote_archive_removes_open_history_editor(page, app_server, seeded_provider):
    dialog, group = open_history_editor(page, app_server)
    group.get_by_label("Deadline", exact=True).fill("2026-12-05")
    response = page.request.post(
        app_server.url + f"/providers/{seeded_provider.id}/archive", headers=MANAGER
    )
    assert response.status == 200
    dialog.get_by_role("button", name="Refresh history", exact=True).click()
    expect(dialog).to_contain_text("Archived")
    expect(group).to_have_count(0)
    expect(dialog.get_by_role("button", name="Edit", exact=True)).to_be_hidden()
    assert read_edits(page, app_server, seeded_provider.id) == []


def test_history_shares_partial_draft_until_confirmed_discard(
    page, app_server, seeded_provider
):
    group = open_editor(page, app_server)
    group.get_by_label("Deadline", exact=True).fill("2026-12-05")
    date = group.get_by_label("Expected completion date", exact=True)
    date.fill("2026-12-01")
    date.press("Home")
    date.press("Delete")
    dialog = open_item_history(page)
    expect(dialog.get_by_role("group", name="Edit Drug screening")).to_be_visible()
    assert date.evaluate("node => node.validity.badInput")
    dialog.get_by_role("button", name="Refresh history", exact=True).click()
    expect(dialog).to_contain_text("History is up to date")
    assert date.evaluate("node => node.validity.badInput")
    other = next(
        r for r in seeded_provider.requirements if r.name == "Hawaii dental license"
    )
    selected = dialog.get_by_label("Requirement", exact=True).input_value()
    page.once("dialog", lambda prompt: prompt.dismiss())
    dialog.get_by_label("Requirement", exact=True).select_option(str(other.id))
    expand_history(dialog)
    expect(dialog.get_by_label("Requirement", exact=True)).to_have_value(selected)
    page.once("dialog", lambda prompt: prompt.dismiss())
    page.keyboard.press("Escape")
    expect(dialog).to_be_visible()
    assert date.evaluate("node => node.validity.badInput")
    expect(group.get_by_label("Deadline", exact=True)).to_have_value("2026-12-05")
    page.once("dialog", lambda prompt: prompt.accept())
    group.get_by_role("button", name="Cancel", exact=True).click()
    expect(dialog).to_be_hidden()
    expect(group).to_have_count(0)
    expect(row(page, "Hawaii dental license").get_by_role("button")).to_be_enabled()
    assert read_edits(page, app_server, seeded_provider.id) == []


@pytest.mark.parametrize("refresh_first", [False, True])
def test_history_stale_edit_preserves_other_manager_progress(
    page, app_server, seeded_provider, refresh_first
):
    dialog, group = open_history_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status").select_option("Completed")
    requirement = next(
        r
        for r in read_provider(page, app_server, seeded_provider.id)["requirements"]
        if r["name"] == "Drug screening"
    )
    response = page.request.post(
        app_server.url + endpoint(seeded_provider.id, requirement["id"]),
        headers=MANAGER,
        data=edit_body(requirement, status="Incomplete"),
    )
    assert response.status == 201
    if refresh_first:
        dialog.get_by_role("button", name="Refresh history", exact=True).click()
    else:
        group.get_by_role("button", name="Save changes", exact=True).click()
    expect(group.get_by_role("combobox", name="Checklist status")).to_have_value(
        "Incomplete"
    )
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    expect(dialog.locator("#history-edit-status")).to_contain_text("changed")
    assert len(read_edits(page, app_server, seeded_provider.id)) == 1


def test_conflict_with_failed_refresh_blocks_stale_editor_until_history_refresh(
    page, app_server, seeded_provider
):
    dialog, group = open_history_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status").select_option("Completed")
    requirement = next(
        r
        for r in read_provider(page, app_server, seeded_provider.id)["requirements"]
        if r["name"] == "Drug screening"
    )
    response = page.request.post(
        app_server.url + endpoint(seeded_provider.id, requirement["id"]),
        headers=MANAGER,
        data=edit_body(requirement, status="Incomplete"),
    )
    assert response.status == 201
    pattern = "**/providers/*/dashboard"
    page.route(
        pattern, lambda route: route.fulfill(status=503, json={"detail": "Unavailable"})
    )
    group.get_by_role("button", name="Save changes", exact=True).click()
    expect(dialog.locator("#history-edit-status")).to_contain_text("changed")
    expect(group).to_have_count(0)
    expect(dialog.get_by_role("button", name="Edit", exact=True)).to_be_disabled()
    dialog.get_by_label("Requirement", exact=True).select_option("")
    expand_history(dialog)
    expect(
        dialog.get_by_role("group", name="Edit Drug screening", exact=True)
    ).to_have_count(0)
    page.keyboard.press("Escape")
    expect(editor(page)).to_have_count(0)
    expect(row(page).get_by_role("button")).to_be_enabled()
    page.unroute(pattern)
    dialog = open_item_history(page)
    dialog.get_by_role("button", name="Refresh history", exact=True).click()
    expect(
        dialog.get_by_role("combobox", name="Checklist status", exact=True)
    ).to_be_enabled()
    expect(editor(page).get_by_role("combobox", name="Checklist status")).to_have_value(
        "Incomplete"
    )
    assert len(read_edits(page, app_server, seeded_provider.id)) == 1


@pytest.mark.parametrize("reload", [False, True])
def test_uncertain_save_names_requirement_to_recover_from_other_history_filter(
    page, app_server, seeded_provider, reload
):
    dialog, group = open_history_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status").select_option("Completed")

    def lose_response(route):
        assert route.fetch().status == 201
        route.abort("failed")

    page.route("**/requirements/*/edits", lose_response)
    group.get_by_role("button", name="Save changes", exact=True).click()
    expect(dialog.locator("#history-edit-status")).to_contain_text(
        "could not be confirmed"
    )
    page.unroute("**/requirements/*/edits", lose_response)
    if reload:
        page.reload()
        page.get_by_label("Simulated role", exact=True).select_option("manager")
        dialog = open_item_history(page, "Hawaii dental license")
    else:
        other = next(
            r for r in seeded_provider.requirements if r.name == "Hawaii dental license"
        )
        dialog.get_by_label("Requirement", exact=True).select_option(str(other.id))
        expand_history(dialog)
    expect(dialog.locator("#history-edit-status")).to_contain_text(
        "Select Drug screening to recover"
    )
    expect(dialog.get_by_role("button", name="Edit", exact=True)).to_be_disabled()
    expect(
        dialog.get_by_role("button", name="Retry checklist save", exact=True)
    ).to_be_hidden()
    requirement = next(
        r for r in seeded_provider.requirements if r.name == "Drug screening"
    )
    dialog.get_by_label("Requirement", exact=True).select_option(str(requirement.id))
    expand_history(dialog)
    dialog.get_by_role("button", name="Retry checklist save", exact=True).click()
    expect(
        dialog.get_by_role("button", name="Retry checklist save", exact=True)
    ).to_be_hidden()
    assert len(read_edits(page, app_server, seeded_provider.id)) == 1


@pytest.mark.parametrize("failure", ["lost_response", "failed_refresh"])
def test_history_save_recovery_keeps_original_identity(
    page, app_server, seeded_provider, failure
):
    dialog, group = open_history_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status").select_option("Completed")
    attempts = []

    def capture(request):
        if request.method == "POST" and request.url.endswith("/edits"):
            attempts.append(request.post_data_json)

    page.on("request", capture)

    def lose_response(route):
        assert route.fetch().status == 201
        route.abort("failed")

    def fail_read(route):
        route.fulfill(status=503, json={"detail": "Saved data is unavailable."})

    pattern = (
        "**/requirements/*/edits"
        if failure == "lost_response"
        else "**/providers/*/dashboard"
    )
    handler = lose_response if failure == "lost_response" else fail_read
    page.route(pattern, handler)
    group.get_by_role("button", name="Save changes", exact=True).click()
    message = "could not be confirmed" if failure == "lost_response" else "saved, but"
    expect(dialog.locator("#history-edit-status")).to_contain_text(message)
    expect(group.get_by_role("combobox", name="Checklist status")).to_be_disabled()
    retry = dialog.get_by_role("button", name="Retry checklist save", exact=True)
    expect(retry).to_be_enabled()
    page.unroute(pattern, handler)
    retry.click()
    expect(group.get_by_role("combobox", name="Checklist status")).to_have_value(
        "Completed"
    )
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    expect(retry).to_be_hidden()
    assert len(attempts) == 2
    assert attempts[0] == attempts[1]
    assert len(read_edits(page, app_server, seeded_provider.id)) == 1
