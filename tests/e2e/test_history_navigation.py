"""The all-requirement history entry stays inside the guarded requirement dialog."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_checklist_edits import load, row
from tests.e2e.test_comments import open_composer
from tests.e2e.test_requirement_history import submit

ALL_HISTORY = "Update history for all requirements"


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
    expect(dialog.get_by_role("heading", name="Update history for this requirement", exact=True)).to_be_visible()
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
