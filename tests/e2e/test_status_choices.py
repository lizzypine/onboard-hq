"""Manager status-choice administration keeps checklist changes explicit."""

import pytest
from playwright.sync_api import expect

from tests.e2e.requirement_ui import close_requirement
from tests.e2e.test_checklist_edits import load, open_editor, read_provider, row
from tests.e2e.test_requirement_history import submit


def create_choice(page, select, label, scope="requirement"):
    select.select_option(label="Make a new choice…")
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    expect(dialog).to_be_visible()
    dialog.get_by_label("Status name", exact=True).fill(label)
    if scope == "global":
        dialog.get_by_label("All status lists", exact=True).check()
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog).to_be_hidden()
    return dialog


def test_sent_to_candidate_and_local_choice_preserve_draft_until_save(
    page, app_server, seeded_provider
):
    group = open_editor(page, app_server)
    select = group.get_by_role("combobox", name="Checklist status", exact=True)
    expect(
        select.get_by_role("option", name="Sent to candidate", exact=True)
    ).to_have_count(1)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Original unsaved comment"
    )
    group.get_by_label("Deadline", exact=True).fill("2026-12-15")
    before = read_provider(page, app_server, seeded_provider.id)
    create_choice(page, select, "Waiting for candidate signature")
    expect(select).to_have_value("Waiting for candidate signature")
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        "Original unsaved comment"
    )
    expect(group.get_by_label("Deadline", exact=True)).to_have_value("2026-12-15")
    assert (
        read_provider(page, app_server, seeded_provider.id)["requirements"]
        == before["requirements"]
    )
    group.get_by_role("button", name="Save changes", exact=True).click()
    expect(row(page)).to_contain_text("Waiting for candidate signature")
    expect(row(page).locator("[data-monitoring]")).not_to_contain_text("Needs review")
    if page.locator("#history-dialog").evaluate("node => node.open"):
        page.get_by_label("Requirement", exact=True).select_option(
            label="Hawaii dental license"
        )
    else:
        row(page, "Hawaii dental license").get_by_role("button").click()
    other = page.get_by_role(
        "group", name="Edit Hawaii dental license", exact=True
    ).get_by_role("combobox", name="Checklist status")
    expect(
        other.get_by_role("option", name="Waiting for candidate signature", exact=True)
    ).to_have_count(0)


def test_global_choice_updates_existing_lists_without_saving_requirement(
    page, app_server, seeded_provider
):
    group = open_editor(page, app_server)
    select = group.get_by_role("combobox", name="Checklist status")
    before = read_provider(page, app_server, seeded_provider.id)
    create_choice(page, select, "Waiting for external team", "global")
    assert (
        read_provider(page, app_server, seeded_provider.id)["requirements"]
        == before["requirements"]
    )
    close_requirement(page, discard=True)
    if page.locator("#history-dialog").evaluate("node => node.open"):
        page.get_by_label("Requirement", exact=True).select_option(
            label="Hawaii dental license"
        )
    else:
        row(page, "Hawaii dental license").get_by_role("button").click()
    other = page.get_by_role(
        "group", name="Edit Hawaii dental license", exact=True
    ).get_by_role("combobox", name="Checklist status")
    expect(
        other.get_by_role("option", name="Waiting for external team", exact=True)
    ).to_have_count(1)
    kinds = page.request.get(app_server.url + "/provider-types").json()
    assert "Waiting for external team" in kinds[0]["additional_statuses"]


def test_review_choice_preserves_review_dates_comment_and_requires_approval(
    page, app_server, seeded_provider
):
    submit(page, app_server, seeded_provider.id)
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    card = page.locator(".suggestion").first
    select = card.get_by_label("Reviewed status", exact=True)
    card.get_by_label("Reviewed date", exact=True).fill("2026-12-15")
    card.get_by_label("Comment (optional)", exact=True).fill("Keep review explanation")
    before = read_provider(page, app_server, seeded_provider.id)
    create_choice(page, select, "Candidate contacted")
    expect(select).to_have_value("Candidate contacted")
    expect(card.get_by_label("Reviewed date", exact=True)).to_have_value("2026-12-15")
    expect(card.get_by_label("Comment (optional)", exact=True)).to_have_value(
        "Keep review explanation"
    )
    assert (
        read_provider(page, app_server, seeded_provider.id)["requirements"]
        == before["requirements"]
    )
    card.get_by_role("button", name="Approve with corrections", exact=True).click()
    expect(page.locator("#request-status")).to_contain_text("Manager decision saved")
    expect(row(page)).to_contain_text("Candidate contacted")


def test_choice_cancel_reserved_label_and_keyboard_mobile(page, app_server):
    group = open_editor(page, app_server)
    select = group.get_by_role("combobox", name="Checklist status")
    previous = select.input_value()
    select.select_option(label="Make a new choice…")
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    field = dialog.get_by_label("Status name", exact=True)
    expect(field).to_be_focused()
    page.set_viewport_size({"width": 390, "height": 700})
    assert dialog.evaluate("node => node.scrollWidth === node.clientWidth")
    field.fill("Completed")
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog.get_by_role("status")).to_contain_text("already")
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(select).to_have_value(previous)
    expect(select).to_be_focused()


def test_choice_lost_response_reload_reconciles_without_duplicate(page, app_server):
    group = open_editor(page, app_server)
    select = group.get_by_role("combobox", name="Checklist status")
    select.select_option(label="Make a new choice…")
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    dialog.get_by_label("Status name", exact=True).fill("Waiting for candidate reply")

    def lose_response(route):
        response = route.fetch()
        assert response.status == 201
        route.abort()

    page.route("**/status-choices", lose_response)
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog.get_by_role("status")).to_contain_text("could not be confirmed")
    page.unroute("**/status-choices")
    writes = []
    page.on(
        "request",
        lambda request: (
            writes.append(request.url) if request.method == "POST" else None
        ),
    )
    page.reload()
    expect(page.get_by_label("Simulated role", exact=True)).to_be_enabled()
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    row(page).get_by_role("button").click()
    select = page.get_by_role("group", name="Edit Drug screening").get_by_role(
        "combobox", name="Checklist status"
    )
    expect(
        select.get_by_role("option", name="Waiting for candidate reply", exact=True)
    ).to_have_count(1)
    expect(page.locator("#status-choice-feedback")).to_contain_text("saved")
    assert writes == []
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:pending-status-choice:v1')")
        is None
    )


def test_global_choice_is_available_in_creation_wizard(page, app_server):
    from tests.e2e.test_provider_wizard import edit_addition, requirements_step

    group = open_editor(page, app_server)
    create_choice(
        page,
        group.get_by_role("combobox", name="Checklist status"),
        "Waiting for HR",
        "global",
    )
    close_requirement(page, discard=True)
    dialog = requirements_step(page, app_server)
    extra = edit_addition(dialog, status="Waiting for HR", date="")
    expect(extra.get_by_label("Status", exact=True)).to_have_value("Waiting for HR")
    expect(
        extra.get_by_label("Status", exact=True).get_by_role(
            "option", name="Sent to candidate", exact=True
        )
    ).to_have_count(1)


def test_choice_uncertain_unsaved_reload_explicit_retry_keeps_identity(
    page, app_server
):
    group = open_editor(page, app_server)
    select = group.get_by_role("combobox", name="Checklist status")
    select.select_option(label="Make a new choice…")
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    dialog.get_by_label("Status name", exact=True).fill("Awaiting one more response")
    bodies = []

    def fail_before_save(route):
        bodies.append(route.request.post_data_json)
        route.abort()

    page.route("**/status-choices", fail_before_save)
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog.get_by_role("status")).to_contain_text("could not be confirmed")
    page.unroute("**/status-choices")
    page.reload()
    expect(page.locator("#status-choice-feedback")).to_contain_text("No saved choice")
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    with page.expect_request(
        lambda request: (
            request.method == "POST" and request.url.endswith("/status-choices")
        )
    ) as request:
        page.get_by_role("button", name="Retry saved status choice", exact=True).click()
    assert request.value.post_data_json == bodies[0]
    expect(page.locator("#status-choice-feedback")).to_contain_text("saved")
    receipt = page.request.get(
        app_server.url + "/status-choices/" + bodies[0]["operation_id"]
    ).json()
    assert receipt["label"] == bodies[0]["label"]


def test_nested_history_status_choice_preserves_partial_date_and_comment(
    page, app_server, tmp_path
):
    from tests.e2e.test_requirement_history import open_item_history

    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    history = open_item_history(page)
    group = history.get_by_role("group", name="Edit Drug screening", exact=True)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Keep this history draft"
    )
    date = group.get_by_label("Expected completion date", exact=True)
    date.fill("2026-12-18")
    date.press("Home")
    date.press("Delete")
    assert date.evaluate("node => node.validity.badInput")
    select = group.get_by_role("combobox", name="Checklist status")
    select.select_option(label="Make a new choice…")
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    dialog.get_by_label("Status name", exact=True).fill(
        "Awaiting candidate confirmation"
    )
    page.set_viewport_size({"width": 390, "height": 700})
    for _ in range(8):
        page.keyboard.press("Tab")
        assert dialog.evaluate("node => node.contains(document.activeElement)")
    bounds = dialog.bounding_box()
    assert bounds["y"] >= 0 and bounds["y"] + bounds["height"] <= 700, bounds
    expect(
        dialog.get_by_role("heading", name="Make a new status choice")
    ).to_be_in_viewport()
    dialog.evaluate("node => { node.scrollTop = 0; }")
    page.screenshot(path=tmp_path / "status-choice-mobile.png")
    geometry = dialog.evaluate("""node => ({
        dialog: node.getBoundingClientRect().toJSON(),
        heading: node.querySelector('h2').getBoundingClientRect().toJSON(),
        headerPosition: getComputedStyle(node.querySelector('header')).position,
        scrollTop: node.scrollTop,
        scrollY: window.scrollY,
        visualTop: window.visualViewport.offsetTop
    })""")
    assert geometry["heading"]["top"] >= 0, geometry
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog).to_be_hidden()
    expect(history).to_be_visible()
    expect(select).to_have_value("Awaiting candidate confirmation")
    expect(group.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        "Keep this history draft"
    )
    assert date.evaluate("node => node.validity.badInput")
    expect(
        group.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()


def test_late_choice_response_does_not_select_on_different_provider(
    page, app_server, seeded_provider
):
    from tests.e2e.test_checklist_edits import second_provider

    load(page, app_server)
    other = second_provider(page, app_server)
    load(page, app_server)
    page.get_by_label("Provider", exact=True).select_option(str(seeded_provider.id))
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    row(page).get_by_role("button").click()
    group = page.get_by_role("group", name="Edit Drug screening", exact=True)
    before = read_provider(page, app_server, other["id"])
    select = group.get_by_role("combobox", name="Checklist status")
    select.select_option(label="Make a new choice…")
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    dialog.get_by_label("Status name", exact=True).fill("Original provider choice")
    held = []
    page.route("**/status-choices", lambda route: held.append(route))
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog.get_by_role("status")).to_contain_text("Saving")
    assert len(held) == 1
    assert held[0].request.post_data_json["provider_id"] == seeded_provider.id
    response = held[0].fetch()
    assert response.status == 201
    page.keyboard.press("Escape")
    close_requirement(page)
    page.get_by_label("Provider", exact=True).select_option(str(other["id"]))
    expect(page.locator("#provider-description")).to_contain_text(
        other["provider_type"]
    )
    held[0].fulfill(response=response)
    expect(page.locator("#status-choice-feedback")).to_contain_text("saved")
    assert (
        read_provider(page, app_server, other["id"])["requirements"]
        == before["requirements"]
    )
    row(page).get_by_role("button").click()
    select = page.get_by_role("group", name="Edit Drug screening").get_by_role(
        "combobox", name="Checklist status"
    )
    expect(
        select.get_by_role("option", name="Original provider choice", exact=True)
    ).to_have_count(0)


@pytest.mark.parametrize("local_first", [True, False])
def test_local_global_spelling_collision_uses_canonical_choice_and_saves(
    page, app_server, seeded_provider, local_first
):
    group = open_editor(page, app_server)
    select = group.get_by_role("combobox", name="Checklist status")
    local, broad = "Waiting on candidate", "Waiting on Candidate"
    first, second = (local, broad) if local_first else (broad, local)
    create_choice(page, select, first, "requirement" if local_first else "global")
    create_choice(page, select, second, "global" if local_first else "requirement")
    expect(select).to_have_value(local)
    expect(select.get_by_role("option", name=broad, exact=True)).to_have_count(0)
    with page.expect_response(
        lambda response: (
            response.request.method == "POST" and response.url.endswith("/edits")
        )
    ) as response:
        group.get_by_role("button", name="Save changes", exact=True).click()
    assert response.value.status == 201, response.value.text()
    expect(row(page)).to_contain_text(local)


def test_review_custom_choice_and_corrections_survive_other_saved_activity(
    page, app_server, seeded_provider
):
    from tests.e2e.test_comments import open_composer

    submit(page, app_server, seeded_provider.id)
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    card = page.locator(".suggestion").first
    card.get_by_label("Reviewed date", exact=True).fill("2026-12-22")
    card.get_by_label("Comment (optional)", exact=True).fill("Retain all corrections")
    select = card.get_by_label("Reviewed status", exact=True)
    create_choice(page, select, "Awaiting response from candidate")
    _dialog, composer = open_composer(page, "Offer letter")
    composer.get_by_label("Add a comment (optional)", exact=True).fill(
        "Other requirement activity"
    )
    composer.get_by_role("button", name="Save comment", exact=True).click()
    expect(composer.get_by_label("Add a comment (optional)", exact=True)).to_have_value(
        ""
    )
    expect(
        composer.get_by_role("button", name="Save changes", exact=True)
    ).to_be_disabled()
    page.keyboard.press("Escape")
    expect(card.get_by_label("Reviewed status", exact=True)).to_have_value(
        "Awaiting response from candidate"
    )
    expect(card.get_by_label("Reviewed date", exact=True)).to_have_value("2026-12-22")
    expect(card.get_by_label("Comment (optional)", exact=True)).to_have_value(
        "Retain all corrections"
    )
    card.get_by_role("button", name="Approve with corrections", exact=True).click()
    expect(page.locator("#request-status")).to_contain_text("Manager decision saved")
    expect(row(page)).to_contain_text("Awaiting response from candidate")


@pytest.mark.parametrize("label", ["Sent to candidate", "Waiting for HR"])
def test_wizard_status_tones_match_saved_in_progress_badges(page, app_server, label):
    from tests.e2e.test_provider_wizard import (
        edit_addition,
        requirements_step,
        save_provider,
    )

    if label != "Sent to candidate":
        group = open_editor(page, app_server)
        create_choice(
            page,
            group.get_by_role("combobox", name="Checklist status"),
            label,
            "global",
        )
        close_requirement(page, discard=True)
    dialog = requirements_step(page, app_server)
    extra = edit_addition(dialog, status=label, date="")
    extra.get_by_role("button", name="Save requirement", exact=True).click()
    preview = dialog.get_by_role("table", name="New provider checklist preview")
    expect(preview.get_by_text(label, exact=True)).to_have_class(
        "status-badge status-progress"
    )
    saved = save_provider(page, app_server, dialog)
    expect(row(page, "Orientation").get_by_text(label, exact=True)).to_have_class(
        "status-badge status-progress"
    )
    assert saved["requirements"][-1]["version"] == 0


def test_retained_global_choice_is_reviewable_before_retry_after_reload(
    page, app_server, seeded_provider
):
    group = open_editor(page, app_server)
    select = group.get_by_role("combobox", name="Checklist status")
    select.select_option(label="Make a new choice…")
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    dialog.get_by_label("Status name", exact=True).fill(
        "Carefully retained global label"
    )
    dialog.get_by_label("All status lists", exact=True).check()
    page.route("**/status-choices", lambda route: route.abort())
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog.get_by_role("status")).to_contain_text("could not be confirmed")
    page.unroute("**/status-choices")
    page.reload()
    expect(page.get_by_label("Simulated role", exact=True)).to_be_enabled()
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    retained = page.get_by_role("region", name="Status choice save")
    expect(retained).to_contain_text("Carefully retained global label")
    expect(retained).to_contain_text("All status lists")
    expect(retained).to_contain_text(seeded_provider.name)
    expect(retained).to_contain_text("Drug screening")


def test_unicode_line_separator_is_invalid_before_status_request(page, app_server):
    group = open_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status").select_option(
        label="Make a new choice…"
    )
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    field = dialog.get_by_label("Status name", exact=True)
    field.fill("First\u2028Second")
    assert not field.evaluate("node => node.checkValidity()")


def test_reopened_choice_ignores_previous_queued_close_event(page, app_server):
    group = open_editor(page, app_server)
    select = group.get_by_role("combobox", name="Checklist status")
    create_choice(page, select, "First new status")
    select.select_option(label="Make a new choice…")
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    # Native close events can be queued until after the next open.
    dialog.dispatch_event("close")
    dialog.get_by_label("Status name", exact=True).fill("Second new status")
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog).to_be_hidden()
    expect(select).to_have_value("Second new status")
