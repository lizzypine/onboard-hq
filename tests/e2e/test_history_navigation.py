"""The all-requirement history entry stays inside the guarded requirement dialog."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_checklist_edits import load, row
from tests.e2e.test_comments import open_composer
from tests.e2e.test_requirement_history import submit

ALL_HISTORY = "View all activity"


def test_internal_history_button_switches_scope_and_restores_row_focus(
    page, app_server, seeded_provider
):
    submit(page, app_server, seeded_provider.id)
    load(page, app_server, role="manager")
    source = row(page, "Hawaii dental license").get_by_role(
        "button", name="Hawaii dental license", exact=True
    )
    source.click()
    dialog = page.locator("#history-dialog")
    expect(dialog.get_by_role("heading", name="Activity", exact=True)).to_be_visible()
    expect(dialog.get_by_role("button", name="View requirement activity", exact=True)).to_be_visible()
    all_history = dialog.get_by_role("button", name=ALL_HISTORY, exact=True)
    expect(all_history).to_be_visible()
    assert all_history.evaluate("node => !node.closest('details')")
    writes = []
    page.on("request", lambda req: writes.append(req.url) if req.method == "POST" else None)
    all_history.focus()
    page.keyboard.press("Enter")
    expect(dialog.get_by_label("Requirement", exact=True)).to_have_value("")
    expect(dialog.get_by_role("article", name="Proposal: Drug screening")).to_be_visible()
    expect(dialog.get_by_label("Checklist status", exact=True)).to_have_count(0)
    page.keyboard.press("Escape")
    expect(source).to_be_focused()
    assert writes == []


@pytest.mark.parametrize("role", ["manager", "proposer"])
def test_all_history_respects_dirty_editor_and_comment_discard(page, app_server, role):
    load(page, app_server, role=role)
    dialog, group = open_composer(page)
    comment = group.get_by_label("Add a comment (optional)", exact=True)
    comment.fill("Fictional note still being drafted.")
    if role == "manager":
        group.get_by_label("Checklist status", exact=True).select_option("Incomplete")
    original = dialog.get_by_label("Requirement", exact=True).input_value()
    target = dialog.get_by_role("button", name=ALL_HISTORY, exact=True)
    page.once("dialog", lambda prompt: prompt.dismiss())
    target.click()
    expect(dialog.get_by_label("Requirement", exact=True)).to_have_value(original)
    expect(comment).to_have_value("Fictional note still being drafted.")
    if role == "manager":
        expect(group.get_by_label("Checklist status", exact=True)).to_have_value("Incomplete")
    page.once("dialog", lambda prompt: prompt.accept())
    target.click()
    expect(dialog.get_by_label("Requirement", exact=True)).to_have_value("")
    expect(dialog.locator("#history-entries")).to_be_visible()
    expect(dialog.get_by_role("group", name="Edit Drug screening", exact=True)).to_have_count(0)
    page.keyboard.press("Escape")
    expect(row(page).get_by_role("button", name="Drug screening", exact=True)).to_be_focused()


def test_activity_button_keyboard_toggle_preserves_partial_date_and_comment(
    page, app_server
):
    load(page, app_server, role="manager")
    row(page, "Hawaii dental license").get_by_role(
        "button", name="Hawaii dental license", exact=True
    ).click()
    dialog = page.locator("#history-dialog")
    group = dialog.get_by_role("group", name="Edit Hawaii dental license", exact=True)
    comment = group.get_by_label("Add a comment (optional)", exact=True)
    comment.fill("Fictional context still being drafted.")
    date = group.get_by_label("Expected completion date", exact=True)
    date.press("ArrowUp")
    assert date.evaluate("node => node.value === '' && node.validity.badInput")
    writes = []
    page.on("request", lambda req: writes.append(req.url) if req.method == "POST" else None)
    toggle = dialog.get_by_role("button", name="View requirement activity", exact=True)
    expect(toggle).to_be_visible()
    assert toggle.evaluate("node => node.tagName") == "BUTTON"
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(toggle).to_have_attribute("aria-controls", "history-disclosure")
    panel = dialog.locator("#history-disclosure")
    expect(panel).to_be_hidden()
    toggle.focus()
    page.keyboard.press("Enter")
    expanded = dialog.get_by_role("button", name="Hide requirement activity", exact=True)
    expect(expanded).to_have_attribute("aria-expanded", "true")
    expect(panel).to_be_visible()
    expect(expanded).to_be_focused()
    page.keyboard.press("Space")
    expect(dialog.get_by_role("button", name="View requirement activity", exact=True)).to_have_attribute("aria-expanded", "false")
    expect(panel).to_be_hidden()
    expect(comment).to_have_value("Fictional context still being drafted.")
    assert date.evaluate("node => node.value === '' && node.validity.badInput")
    expect(group.get_by_role("button", name="Save changes", exact=True)).to_be_disabled()
    assert writes == []


def test_activity_expansion_survives_refresh_and_resets_on_selection_and_reopen(
    page, app_server
):
    load(page, app_server, role="manager")
    row(page).get_by_role("button", name="Drug screening", exact=True).click()
    dialog = page.locator("#history-dialog")
    panel = dialog.locator("#history-disclosure")
    toggle = dialog.get_by_role("button", name="View requirement activity", exact=True)
    expect(toggle).to_be_visible()
    toggle.click()
    dialog.get_by_role("button", name="Refresh history", exact=True).click()
    expect(dialog.locator("#history-status")).to_have_text("History is up to date.")
    expect(panel).to_be_visible()
    expect(dialog.get_by_role("button", name="Hide requirement activity", exact=True)).to_have_attribute("aria-expanded", "true")
    dialog.get_by_label("Requirement", exact=True).select_option(label="Hawaii dental license")
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    page.keyboard.press("Escape")
    row(page, "Hawaii dental license").get_by_role("button", name="Hawaii dental license", exact=True).click()
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
