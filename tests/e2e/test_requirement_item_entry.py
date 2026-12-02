"""Saved items provide one accessible entry to their details and comments."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_checklist_edits import load, row


def dialog(page):
    return page.locator("#history-dialog")


@pytest.mark.parametrize("role", ["proposer", "manager"])
def test_saved_item_opens_from_status_cell_without_comment_or_link_controls(
    page, app_server, role
):
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option(role)
    item = row(page)
    expect(item.get_by_role("button", name="Add comment", exact=True)).to_have_count(0)
    expect(item.get_by_role("link")).to_have_count(0)
    name = item.get_by_role("button", name="Drug screening", exact=True)
    assert name.evaluate("node => getComputedStyle(node).textDecorationLine") == "none"
    writes = []
    page.on(
        "request",
        lambda request: (
            writes.append(request.url) if request.method == "POST" else None
        ),
    )
    item.get_by_role("cell").nth(1).click()
    expect(dialog(page)).to_be_visible()
    expect(
        dialog(page).get_by_label("Requirement", exact=True).locator("option:checked")
    ).to_have_text("Drug screening")
    if role == "manager":
        expect(
            dialog(page).get_by_label("Add a comment (optional)", exact=True)
        ).to_be_visible()
    else:
        expect(
            dialog(page).get_by_role("button", name="Add comment", exact=True)
        ).to_be_visible()
    assert writes == []
    page.keyboard.press("Escape")
    expect(name).to_be_focused()


@pytest.mark.parametrize("key", ["Enter", "Space"])
def test_requirement_name_retains_native_keyboard_entry(page, app_server, key):
    load(page, app_server)
    name = row(page, "Offer letter").get_by_role(
        "button", name="Offer letter", exact=True
    )
    name.focus()
    page.keyboard.press(key)
    expect(dialog(page)).to_be_visible()
    expect(
        dialog(page).get_by_label("Requirement", exact=True).locator("option:checked")
    ).to_have_text("Offer letter")
    page.keyboard.press("Escape")
    expect(name).to_be_focused()


def test_manager_item_entry_opens_editor_and_preserves_declined_close_draft(
    page, app_server
):
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    expect(row(page).get_by_role("button", name="Edit", exact=True)).to_have_count(0)
    row(page).get_by_role("cell").nth(2).click()
    group = page.get_by_role("group", name="Edit Drug screening", exact=True)
    expect(dialog(page)).to_be_visible()
    note = group.get_by_label("Add a comment (optional)", exact=True)
    note.fill("Keep this draft")
    page.once("dialog", lambda prompt: prompt.dismiss())
    page.keyboard.press("Escape")
    expect(dialog(page)).to_be_visible()
    expect(note).to_have_value("Keep this draft")


def test_copy_selection_and_busy_rows_do_not_open_details(page, app_server):
    load(page, app_server)
    cell = row(page).get_by_role("cell").nth(1)
    cell.evaluate(
        "node => { const selection = getSelection(); const range = document.createRange(); range.selectNodeContents(node); selection.removeAllRanges(); selection.addRange(range); }"
    )
    cell.dispatch_event("click")
    expect(dialog(page)).to_be_hidden()
    page.evaluate("getSelection().removeAllRanges()")
    held = []
    page.route("**/updates/analyze", lambda route: held.append(route))
    page.get_by_label("Original update", exact=True).fill("Drug screening completed.")
    page.get_by_role("button", name="Analyze update", exact=True).click()
    expect(
        page.get_by_role("button", name="Analyze update", exact=True)
    ).to_be_disabled()
    cell.click()
    expect(dialog(page)).to_be_hidden()
    assert len(held) == 1
    held[0].continue_()
    expect(page.locator("#request-status")).to_contain_text("saved")


def test_mobile_and_archived_items_open_exact_details(
    page, app_server, seeded_provider, tmp_path
):
    load(page, app_server)
    page.set_viewport_size({"width": 390, "height": 700})
    item = row(page, "Hawaii dental license")
    item.get_by_role("cell").nth(1).click()
    expect(
        dialog(page).get_by_label("Requirement", exact=True).locator("option:checked")
    ).to_have_text("Hawaii dental license")
    page.keyboard.press("Escape")
    page.screenshot(path=tmp_path / "requirement-items-mobile.png")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    response = page.request.post(
        app_server.url + f"/providers/{seeded_provider.id}/archive",
        headers={"X-Demo-Role": "manager"},
    )
    assert response.status == 200
    page.locator("#provider-state").select_option("archived")
    row(page).get_by_role("cell").nth(1).click()
    expect(dialog(page)).to_be_visible()
    expect(dialog(page).locator("#history-context")).to_contain_text("Archived")
    expect(
        dialog(page).get_by_role("button", name="Add comment", exact=True)
    ).to_be_hidden()


def test_name_drag_copies_text_without_opening_but_keyboard_and_click_still_work(
    page, app_server
):
    load(page, app_server)
    name = row(page).get_by_role("button", name="Drug screening", exact=True)
    bounds = name.evaluate(
        "node => { const range = document.createRange(); range.selectNodeContents(node); return range.getBoundingClientRect().toJSON(); }"
    )
    y = bounds["y"] + bounds["height"] / 2
    page.mouse.move(bounds["x"] + 1, y)
    page.mouse.down()
    page.mouse.move(bounds["x"] + bounds["width"] - 1, y, steps=12)
    page.mouse.up()
    expect(dialog(page)).to_be_hidden()
    assert "Drug" in page.evaluate("getSelection().toString()")
    name.dispatch_event("click", {"detail": 1})
    expect(dialog(page)).to_be_hidden()
    name.press("Enter")
    expect(dialog(page)).to_be_visible()
    page.keyboard.press("Escape")
    page.evaluate("getSelection().removeAllRanges()")
    name.click()
    expect(dialog(page)).to_be_visible()


def test_touch_tap_opens_requirement_from_saved_cell_and_name(page, app_server):
    context = page.context.browser.new_context(
        has_touch=True, is_mobile=True, viewport={"width": 390, "height": 700}
    )
    try:
        mobile = context.new_page()
        load(mobile, app_server)
        row(mobile).get_by_role("cell").nth(1).tap()
        expect(dialog(mobile)).to_be_visible()
        expect(
            dialog(mobile)
            .get_by_label("Requirement", exact=True)
            .locator("option:checked")
        ).to_have_text("Drug screening")
        dialog(mobile).get_by_role("button", name="Close", exact=True).tap()
        row(mobile, "Offer letter").get_by_role(
            "button", name="Offer letter", exact=True
        ).tap()
        expect(
            dialog(mobile)
            .get_by_label("Requirement", exact=True)
            .locator("option:checked")
        ).to_have_text("Offer letter")
    finally:
        context.close()
