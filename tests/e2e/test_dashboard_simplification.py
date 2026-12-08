"""Simplified dashboard entry points and temporary question presentation."""

import pytest
from playwright.sync_api import expect

from tests.e2e.requirement_ui import open_all_history
from tests.e2e.test_ask_ai import open_ask, send
from tests.e2e.test_ask_ai_progress import PROGRESS_QUESTION
from tests.e2e.test_checklist_edits import load, row
from tests.e2e.test_input_ai_feedback import hold_response


def test_requirement_editor_and_collapsed_history(page, app_server):
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    expect(row(page).get_by_role("button", name="Edit", exact=True)).to_have_count(0)
    expect(page.get_by_role("columnheader", name="Action", exact=True)).to_have_count(0)
    row(page).get_by_role("button", name="Drug screening", exact=True).click()
    dialog = page.locator("#history-dialog")
    expect(dialog.get_by_label("Checklist status", exact=True)).to_be_editable()
    expect(dialog.get_by_label("Checklist status", exact=True)).to_be_focused()
    disclosure = dialog.locator("#history-disclosure")
    expect(disclosure).to_be_hidden()
    expect(dialog.locator("#history-entries")).to_be_hidden()
    dialog.get_by_role("button", name="View requirement activity", exact=True).focus()
    page.keyboard.press("Enter")
    expect(dialog.locator("#history-entries")).to_be_visible()
    page.keyboard.press("Escape")
    row(page).get_by_role("button", name="Drug screening", exact=True).click()
    expect(disclosure).to_be_hidden()
    page.keyboard.press("Escape")
    open_all_history(page)
    expect(dialog.locator("#history-entries")).to_be_visible()


def test_manager_role_treatment_and_guidance_disclosure(page, app_server):
    load(page, app_server)
    default_background = page.locator("body").evaluate(
        "node => getComputedStyle(node).backgroundColor"
    )
    role = page.get_by_label("Simulated role", exact=True)
    role.select_option("manager")
    expect(page.get_by_text("Manager mode", exact=True)).to_be_visible()
    assert (
        page.locator("body").evaluate("node => getComputedStyle(node).backgroundColor")
        != default_background
    )
    sources = page.locator("#licensing-guidance")
    expect(sources).not_to_have_attribute("open", "")
    expect(page.locator("#source-catalog")).to_be_hidden()
    sources.locator("summary").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#source-catalog")).to_be_visible()
    role.select_option("proposer")
    expect(page.get_by_text("Manager mode", exact=True)).to_be_hidden()
    assert (
        page.locator("body").evaluate("node => getComputedStyle(node).backgroundColor")
        == default_background
    )
    role.select_option("manager")
    expect(sources).not_to_have_attribute("open", "")
    expect(page.get_by_label("Original update")).to_have_attribute(
        "placeholder", "Enter an onboarding update"
    )


def test_question_is_cleared_on_close_and_late_answer_cannot_reappear(page, app_server):
    dialog = open_ask(page, app_server)
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    release = hold_response(page, "/qa/ask")
    with page.expect_response("**/qa/ask"):
        send(dialog, PROGRESS_QUESTION)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Ask AI", exact=True).click()
    release.evaluate("release => release()")
    expect(dialog.get_by_label("What would you like to know?")).to_have_value("")
    expect(dialog.locator("#ask-answer")).to_be_empty()
    expect(dialog.get_by_text("Question history", exact=True)).to_have_count(0)
    assert requests == [app_server.url + "/qa/ask"]
    assert (
        page.evaluate("localStorage.getItem('onboard-hq:pending-questions:v1')") is None
    )
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:pending-questions:v1')")
        is None
    )
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()


def test_activity_buttons_wrap_keyboard_focus_inside_dialog(page, app_server):
    load(page, app_server)
    page.get_by_label("Simulated role", exact=True).select_option("manager")
    row(page).get_by_role("button", name="Drug screening", exact=True).click()
    dialog = page.locator("#history-dialog")
    toggle = dialog.get_by_role("button", name="View requirement activity", exact=True)
    toggle.focus()
    page.keyboard.press("Tab")
    all_history = dialog.get_by_role("button", name="View all activity", exact=True)
    expect(all_history).to_be_focused()
    page.keyboard.press("Tab")
    expect(dialog.locator(".history-close")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(all_history).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(toggle).to_be_focused()


@pytest.mark.parametrize("scope", ["onboarding", "licensing"])
def test_active_answer_renders_freshness_warning_beside_captured_quote(
    page, app_server, scope
):
    from tests.e2e.knowledge_data import QUOTE, create_source, publish_source
    from tests.e2e.test_ask_ai import RENEWAL_QUESTION

    if scope == "licensing":
        publish_source(page, app_server, create_source(page, app_server))
    dialog = open_ask(page, app_server)

    def changed_while_answering(route):
        # Keep the complete real answer/citations. Exercise the renderer's
        # freshness boundary; backend concurrency tests establish these flags.
        response = route.fetch(
            headers={**route.request.headers, "accept": "application/json"}
        )
        assert response.ok
        answer = response.json()
        if scope == "licensing":
            answer["outdated"] = True
            answer["historical_source_warning"] = (
                "This answer used earlier approved guidance. Ask again for current guidance."
            )
        else:
            answer["progress_outdated"] = True
        route.fulfill(response=response, json=answer)

    page.route("**/qa/ask", changed_while_answering)
    send(dialog, RENEWAL_QUESTION if scope == "licensing" else PROGRESS_QUESTION)
    warning = (
        "Outdated guidance" if scope == "licensing" else "Earlier onboarding snapshot"
    )
    expect(dialog.get_by_text(warning, exact=True)).to_be_visible()
    citation = dialog.locator("details.knowledge-citation")
    if scope == "licensing":
        citation = citation.first
        citation.locator("summary").click()
        expect(citation.locator("blockquote")).to_have_text(QUOTE)
    else:
        citation = citation.filter(has_text="Drug screening").first
        citation.locator("summary").click()
        expect(citation.locator("blockquote")).to_contain_text(
            "Saved status: Scheduled"
        )
    expect(dialog.get_by_text(warning, exact=True)).to_be_visible()


def test_fresh_load_defaults_to_manager_and_nonmanager_remains_available(
    page, app_server
):
    page.goto(app_server.url)
    role = page.get_by_label("Simulated role", exact=True)
    expect(role).to_be_enabled()
    expect(role).to_have_value("manager")
    expect(page.locator("body")).to_have_attribute("data-demo-role", "manager")
    expect(page.get_by_text("Manager mode", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Add provider", exact=True)).to_be_visible()
    expect(
        page.get_by_role("button", name="Archive provider", exact=True)
    ).to_be_visible()
    expect(page.locator("#licensing-guidance")).not_to_have_attribute("open", "")

    role.select_option("proposer")
    expect(role).to_have_value("proposer")
    expect(page.get_by_text("Manager mode", exact=True)).to_be_hidden()
    expect(page.get_by_role("button", name="Add provider", exact=True)).to_have_count(0)
    expect(
        page.get_by_role("button", name="Archive provider", exact=True)
    ).to_be_hidden()
    row(page).get_by_role("button", name="Drug screening", exact=True).click()
    dialog = page.locator("#history-dialog")
    expect(
        dialog.get_by_role("combobox", name="Checklist status", exact=True)
    ).to_have_count(0)
    page.keyboard.press("Escape")

    page.reload()
    expect(role).to_be_enabled()
    expect(role).to_have_value("manager")
    expect(page.get_by_text("Manager mode", exact=True)).to_be_visible()
