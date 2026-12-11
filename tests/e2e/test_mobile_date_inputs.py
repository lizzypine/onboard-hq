"""Padded native dates retain their form gutters, values and save behavior."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_checklist_edits import open_editor, read_provider, save_editor


def model_extra_padding_accounting(page):
    # WebKit 301648 is iOS-only. Model its extra horizontal padding accounting
    # at the layout boundary; desktop WebKit emulation is not real iOS coverage.
    page.add_style_tag(
        content="#history-editor input[type=date] { box-sizing: content-box; }"
    )


def assert_date_gutters(group):
    outer = group.bounding_box()
    assert outer
    for label in ("Expected completion date", "Deadline"):
        field = group.get_by_label(label, exact=True)
        expect(field).to_have_attribute("type", "date")
        box = field.bounding_box()
        assert box and box["height"] >= 42
        left = box["x"] - outer["x"]
        right = outer["x"] + outer["width"] - box["x"] - box["width"]
        assert min(left, right) >= 16, (label, left, right)
        assert abs(left - right) <= 1, (label, left, right)


@pytest.mark.parametrize("width", [320, 402, 600])
@pytest.mark.parametrize("extra_padding_accounting", [False, True])
def test_mobile_date_fields_keep_gutters_when_empty_and_populated(
    page, app_server, width, extra_padding_accounting
):
    page.set_viewport_size({"width": width, "height": 874})
    group = open_editor(page, app_server)
    if extra_padding_accounting:
        model_extra_padding_accounting(page)
    assert_date_gutters(group)
    group.get_by_label("Expected completion date", exact=True).fill("2026-12-21")
    group.get_by_label("Deadline", exact=True).fill("2026-12-24")
    assert_date_gutters(group)
    dialog = page.locator("#history-dialog")
    assert dialog.evaluate("node => node.scrollWidth <= node.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_mobile_date_draft_survives_resize_and_saves_both_distinct_dates(
    page, app_server, seeded_provider
):
    page.set_viewport_size({"width": 402, "height": 874})
    group = open_editor(page, app_server)
    model_extra_padding_accounting(page)
    expected = group.get_by_label("Expected completion date", exact=True)
    deadline = group.get_by_label("Deadline", exact=True)
    comment = group.get_by_label("Add a comment (optional)", exact=True)
    expected.fill("2026-12-21")
    deadline.fill("2026-12-24")
    comment.fill("Synthetic date confirmation.")
    for width in (320, 600, 1280, 402):
        page.set_viewport_size({"width": width, "height": 874})
        expect(expected).to_have_value("2026-12-21")
        expect(deadline).to_have_value("2026-12-24")
        expect(comment).to_have_value("Synthetic date confirmation.")
        if width <= 600:
            assert_date_gutters(group)
    save_editor(page, group)
    saved = read_provider(page, app_server, seeded_provider.id)
    drug = next(r for r in saved["requirements"] if r["name"] == "Drug screening")
    assert drug["scheduled_date"] == "2026-12-21"
    assert drug["deadline"] == "2026-12-24"
