"""Every saved value and review field remains readable without horizontal swiping."""

import psycopg
import pytest
from playwright.sync_api import expect

from tests.database import configured_test_url
from tests.e2e.test_checklist_edits import load, row
from tests.e2e.test_inline_suggestions import analyze, pending


def assert_inside(nodes, container):
    outer = container.bounding_box()
    assert outer
    for node in nodes.all():
        box = node.bounding_box()
        assert box
        assert box["x"] >= outer["x"] - 1
        assert box["x"] + box["width"] <= outer["x"] + outer["width"] + 1


@pytest.mark.parametrize("width", [320, 390, 600, 768, 850])
@pytest.mark.parametrize("role", ["manager", "proposer"])
def test_phone_shows_all_saved_fields_and_keeps_native_item_entry(
    page, app_server, width, role
):
    page.set_viewport_size({"width": width, "height": 844})
    load(page, app_server, role=role)
    table = page.get_by_role("table", name="Onboarding checklist", exact=True)
    saved = table.locator("#requirements > .requirement-row")
    expect(saved).to_have_count(5)
    region = page.get_by_role("region", name="Scrollable checklist", exact=True)
    assert table.bounding_box()["width"] <= region.bounding_box()["width"] + 1
    assert_inside(saved.get_by_role("cell"), region)
    assert_inside(saved.locator(".checklist-value, .status-badge, .requirement-history-trigger"), region)
    assert region.evaluate("node => node.scrollWidth <= node.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(table.get_by_role("columnheader")).to_have_count(5)
    for item in saved.all():
        expect(item.get_by_role("cell")).to_have_count(5)
        for label in ("Status", "Expected completion date", "Deadline", "Monitoring"):
            expect(item.locator(".mobile-checklist-label").filter(has_text=label)).to_be_visible()
    writes = []
    page.on("request", lambda req: writes.append(req.url) if req.method == "POST" else None)
    item = row(page)
    item.get_by_role("cell").nth(4).evaluate("node => node.scrollIntoView({block:'center'})")
    item.get_by_role("cell").nth(4).click()
    dialog = page.locator("#history-dialog")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_label("Requirement", exact=True)).to_have_value(item.get_attribute("data-requirement-id"))
    page.keyboard.press("Escape")
    expect(item.get_by_role("button", name="Drug screening", exact=True)).to_be_focused()
    assert writes == []


def test_phone_wraps_a_long_saved_status_without_hiding_other_values(
    page, app_server, seeded_provider
):
    drug = next(item for item in seeded_provider.requirements if item.name == "Drug screening")
    status = "Awaiting" + "x" * 160
    with psycopg.connect(configured_test_url()) as conn:
        conn.execute("UPDATE requirements SET status=%s WHERE id=%s", (status, drug.id))
    page.set_viewport_size({"width": 320, "height": 844})
    load(page, app_server)
    region = page.get_by_role("region", name="Scrollable checklist", exact=True)
    item = row(page)
    assert_inside(item.get_by_role("cell"), region)
    assert_inside(item.locator(".checklist-value, .status-badge"), region)
    badge = item.locator(".status-badge")
    expect(badge).to_have_text(status)
    assert badge.bounding_box()["height"] > 45
    assert badge.evaluate("node => node.scrollWidth <= node.clientWidth")
    expect(item.get_by_role("cell").nth(4)).to_contain_text("Needs review")


@pytest.mark.parametrize("width", [320, 390])
def test_phone_review_fields_fit_and_an_explicit_correction_saves(page, app_server, width):
    page.set_viewport_size({"width": width, "height": 844})
    load(page, app_server, role="manager")
    analyze(page)
    card = pending(page)
    table = card.get_by_role("table", name="Review Drug screening", exact=True)
    region = page.get_by_role("region", name="Scrollable checklist", exact=True)
    assert table.bounding_box()["width"] <= card.bounding_box()["width"] + 1
    expect(table.get_by_role("cell")).to_have_count(4)
    expect(table.get_by_role("columnheader")).to_have_count(4)
    assert_inside(table.get_by_role("cell"), region)
    assert_inside(card.locator("select, input, textarea, .actions button"), region)
    assert region.evaluate("node => node.scrollWidth <= node.clientWidth")
    table.get_by_role("button", name="About expected completion date", exact=True).click()
    expect(page.get_by_role("tooltip")).to_be_visible()
    page.keyboard.press("Escape")
    table.get_by_label("Reviewed status", exact=True).select_option("Incomplete")
    table.get_by_label("Reviewed date", exact=True).fill("2026-12-20")
    card.get_by_label("Comment (optional)", exact=True).fill("Fictional confirmation received.")
    card.get_by_role("button", name="Approve with corrections", exact=True).click()
    expect(pending(page)).to_have_count(0)
    expect(row(page).locator(".status-badge")).to_have_text("Incomplete")
    expect(row(page).get_by_role("cell").nth(2).locator(".checklist-value")).to_have_text("2026-12-20")


def test_resizing_phone_review_preserves_partial_date_and_comment(page, app_server):
    load(page, app_server, role="manager")
    analyze(page)
    card = pending(page)
    date = card.get_by_label("Reviewed date", exact=True)
    date.press("ArrowUp")
    assert date.evaluate("node => node.value === '' && node.validity.badInput")
    comment = card.get_by_label("Comment (optional)", exact=True)
    comment.fill("Keep this unsaved fictional review.")
    page.set_viewport_size({"width": 320, "height": 844})
    expect(comment).to_have_value("Keep this unsaved fictional review.")
    assert date.evaluate("node => node.value === '' && node.validity.badInput")
    table = card.get_by_role("table", name="Review Drug screening", exact=True)
    assert table.bounding_box()["width"] <= card.bounding_box()["width"] + 1
    page.set_viewport_size({"width": 1280, "height": 900})
    expect(comment).to_have_value("Keep this unsaved fictional review.")
    assert date.evaluate("node => node.value === '' && node.validity.badInput")
    expect(card.get_by_role("button", name="Approve with corrections", exact=True)).to_be_disabled()


@pytest.mark.parametrize("width", [851, 1280])
def test_desktop_checklist_keeps_horizontal_table_rows(page, app_server, width):
    page.set_viewport_size({"width": width, "height": 900})
    load(page, app_server)
    table = page.get_by_role("table", name="Onboarding checklist", exact=True)
    expect(table.get_by_role("columnheader")).to_have_count(5)
    cells = row(page).get_by_role("cell")
    for label in row(page).locator(".mobile-checklist-label").all():
        expect(label).to_be_hidden()
    boxes = [cell.bounding_box() for cell in cells.all()]
    region = page.get_by_role("region", name="Scrollable checklist", exact=True)
    assert table.bounding_box()["width"] <= region.bounding_box()["width"] + 1
    assert max(box["y"] for box in boxes) - min(box["y"] for box in boxes) < 1
    assert all(boxes[index]["x"] < boxes[index + 1]["x"] for index in range(4))
