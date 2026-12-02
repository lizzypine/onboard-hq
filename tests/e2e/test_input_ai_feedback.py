"""Original update drafts and Ask AI feedback in a real browser."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_ask_ai import load_dashboard, open_ask, send
from tests.e2e.test_ask_ai_progress import PROGRESS_QUESTION
from tests.e2e.test_comments import open_composer

UPDATE = "  Drug screening completed.  "
PREPARING = "Preparing an AI-generated answer…"
STILL_WORKING = "Still working on your answer…"
AI_LABEL = "AI-generated answer"


def hold_response(page, endpoint):
    """Keep the real server response pending in the page until the test releases it."""
    return page.evaluate_handle(
        """endpoint => {
            const fetch = window.fetch.bind(window);
            let release;
            const held = new Promise(resolve => { release = resolve; });
            window.fetch = async (path, options) => {
                if (path !== endpoint) return fetch(path, options);
                window.fetch = fetch;
                const response = await fetch(path, options);
                await held;
                return response;
            };
            return release;
        }""",
        endpoint,
    )


def test_updates_explain_review_before_saving_checklist_changes(page, app_server):
    load_dashboard(page, app_server)
    expect(page.get_by_label("Original update")).to_be_visible()
    expect(
        page.get_by_text(
            "Enter free text about any part of this candidate's onboarding status. "
            "Items will be reviewed for updates.",
            exact=True,
        )
    ).to_be_visible()


@pytest.mark.parametrize("refresh_fails", [False, True])
def test_confirmed_update_clears_its_original_text(page, app_server, refresh_fails):
    load_dashboard(page, app_server)
    if refresh_fails:
        page.route(
            "**/providers/*/dashboard",
            lambda route: route.fulfill(status=503, json={"detail": "Unavailable"}),
        )
    field = page.get_by_label("Original update")
    field.fill(UPDATE)
    page.get_by_role("button", name="Analyze update").click()
    expected = (
        "Update saved, but the view could not refresh"
        if refresh_fails
        else "Update and suggestions saved"
    )
    expect(page.locator("#request-status")).to_contain_text(expected)
    expect(field).to_have_value("")


def test_update_response_preserves_text_entered_during_request(page, app_server):
    load_dashboard(page, app_server)
    release = hold_response(page, "/updates/analyze")
    field = page.get_by_label("Original update")
    field.fill(UPDATE)
    with page.expect_response("**/updates/analyze") as saved:
        page.get_by_role("button", name="Analyze update").click()
    assert saved.value.ok, saved.value.text()
    expect(page.locator("#request-status")).to_have_text("Analyzing update…")
    newer_draft = "  A new synthetic update.\nKeep these details.  "
    field.fill(newer_draft)
    release.evaluate("release => release()")
    expect(page.locator("#request-status")).to_contain_text(
        "Update and suggestions saved"
    )
    expect(field).to_have_value(newer_draft)


def test_analysis_error_keeps_the_exact_original_update(page, app_server):
    app_server.restart("failure")
    load_dashboard(page, app_server)
    field = page.get_by_label("Original update")
    field.fill(UPDATE)
    page.get_by_role("button", name="Analyze update").click()
    expect(page.locator("#request-status")).to_contain_text("Unable to analyze update")
    expect(field).to_have_value(UPDATE)


@pytest.mark.parametrize("restore_submitted_value", [False, True])
@pytest.mark.parametrize("entry", ["composer", "inline", "dialog"])
def test_typing_comment_clears_only_an_untouched_confirmed_original(
    page, app_server, restore_submitted_value, entry
):
    load_dashboard(page, app_server)
    original = page.get_by_label("Original update")
    original.fill(UPDATE)
    page.get_by_role("button", name="Analyze update").click()
    expect(page.locator("#request-status")).to_contain_text(
        "Update and suggestions saved"
    )
    if restore_submitted_value:
        # Form restoration can reinsert the prior value without an input event.
        original.evaluate("(field, value) => { field.value = value; }", UPDATE)
    else:
        # Even identical text is a new draft when the user enters it again.
        original.fill(UPDATE)
    if entry == "composer":
        _, group = open_composer(page)
    else:
        from tests.e2e.test_checklist_edits import row

        page.get_by_label("Simulated role", exact=True).select_option("manager")
        row(page).get_by_role(
            "button", name="Edit" if entry == "inline" else "Drug screening", exact=True
        ).click()
        group = page.get_by_role("group", name="Edit Drug screening", exact=True)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "A synthetic comment"
    )
    expect(original).to_have_value("" if restore_submitted_value else UPDATE)


def test_current_and_historical_answers_show_ai_generation(page, app_server):
    dialog = open_ask(page, app_server)
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    expect(dialog.get_by_text(AI_LABEL, exact=True)).to_be_visible()
    dialog.get_by_text("Question history", exact=True).click()
    dialog.locator("#ask-history-items").get_by_role(
        "button", name=PROGRESS_QUESTION, exact=True
    ).click()
    expect(dialog.get_by_text("Historical answer", exact=True)).to_be_visible()
    expect(dialog.get_by_text(AI_LABEL, exact=True)).to_be_visible()


@pytest.mark.parametrize("reduced_motion", ["no-preference", "reduce"])
def test_slow_answer_shows_elapsed_time_without_polling(
    page, app_server, reduced_motion
):
    page.emulate_media(reduced_motion=reduced_motion)
    page.clock.install()
    dialog = open_ask(page, app_server)
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    release = hold_response(page, "/qa/ask")
    with page.expect_response("**/qa/ask") as saved:
        send(dialog, PROGRESS_QUESTION)
    assert saved.value.ok, saved.value.text()

    expect(dialog.get_by_role("status")).to_have_text(PREPARING)
    answer = dialog.locator("#ask-answer")
    expect(answer).to_have_attribute("aria-busy", "true")
    spinner = dialog.locator(".ask-spinner")
    expect(spinner).to_be_visible()
    animation = spinner.evaluate("node => getComputedStyle(node).animationName")
    assert (animation == "none") == (reduced_motion == "reduce")
    page.clock.fast_forward(10_000)
    expect(dialog.get_by_role("status")).to_have_text(STILL_WORKING)
    expect(dialog.get_by_text("10 seconds elapsed", exact=True)).to_be_visible()
    assert requests == [app_server.url + "/qa/ask"]

    release.evaluate("release => release()")
    expect(dialog.get_by_text(AI_LABEL, exact=True)).to_be_visible()
    expect(spinner).to_be_hidden()
    expect(answer).to_have_attribute("aria-busy", "false")
    page.clock.fast_forward(10_000)
    expect(dialog.get_by_text(STILL_WORKING, exact=True)).to_have_count(0)
    assert requests == [app_server.url + "/qa/ask"]


def test_waiting_stops_after_an_unconfirmed_answer(page, app_server):
    page.clock.install()
    dialog = open_ask(page, app_server)
    page.route("**/qa/ask", lambda route: route.abort(), times=1)
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.get_by_role("status")).to_contain_text("Service unavailable")
    expect(dialog.get_by_role("button", name="Check for answer")).to_be_visible()
    expect(dialog.locator("#ask-answer")).to_have_attribute("aria-busy", "false")
    expect(dialog.get_by_label("What would you like to know?")).to_have_value(
        PROGRESS_QUESTION
    )
    expect(dialog.get_by_text(AI_LABEL, exact=True)).to_have_count(0)
    page.clock.fast_forward(10_000)
    expect(dialog.get_by_role("status")).to_contain_text("Service unavailable")


def test_selecting_history_stops_waiting_and_preserves_the_selected_answer(
    page, app_server
):
    page.clock.install()
    dialog = open_ask(page, app_server)
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    dialog.get_by_text("Question history", exact=True).click()
    retained = dialog.locator("#ask-history-items").get_by_role(
        "button", name=PROGRESS_QUESTION, exact=True
    )
    expect(retained).to_be_visible()
    release = hold_response(page, "/qa/ask")
    with page.expect_response("**/qa/ask") as saved:
        send(dialog, "What is outstanding?")
    assert saved.value.ok, saved.value.text()
    retained.click()
    historical = dialog.get_by_text("Historical answer", exact=True)
    expect(historical).to_be_visible()
    expect(dialog.locator(".ask-spinner")).to_be_hidden()
    page.clock.fast_forward(10_000)
    expect(dialog.get_by_text(STILL_WORKING, exact=True)).to_have_count(0)

    with page.expect_response("**/providers/*/answers"):
        release.evaluate("release => release()")
    expect(historical).to_be_visible()
    expect(dialog.locator("#ask-answer")).to_contain_text(PROGRESS_QUESTION)


def test_planner_only_result_preserves_its_outcome_and_ai_label(page, app_server):
    dialog = open_ask(page, app_server)
    with page.expect_response("**/qa/ask") as answered:
        send(dialog, "Which DEA forms are used?")
    result = answered.value.json()
    assert result["evidence_scope"] == "licensing"
    assert result["generation_model"] is None
    expect(
        dialog.get_by_text("Cannot answer from the available information", exact=True)
    ).to_be_visible()
    expect(dialog.get_by_text(AI_LABEL, exact=True)).to_be_visible()
