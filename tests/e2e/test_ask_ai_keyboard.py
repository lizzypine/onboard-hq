"""Return shares Ask AI's guarded form submission while multiline/IME editing stays safe."""

from playwright.sync_api import expect

from tests.e2e.test_ask_ai import ASK, open_ask
from tests.e2e.test_ask_ai_progress import PROGRESS_QUESTION
from tests.e2e.test_input_ai_feedback import hold_response


def watch_questions(page):
    requests = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith("/qa/ask")
            else None
        ),
    )
    return requests


def test_return_submits_question_and_shift_return_preserves_newline(page, app_server):
    dialog = open_ask(page, app_server)
    field = dialog.get_by_label("What would you like to know?")
    requests = watch_questions(page)
    field.fill(PROGRESS_QUESTION)
    field.press("Shift+Enter")
    field.press_sequentially("Which requirements are overdue?")
    wording = PROGRESS_QUESTION + "\nWhich requirements are overdue?"
    expect(field).to_have_value(wording)
    assert requests == []
    field.press("Enter")
    expect(field).to_have_value(wording)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    assert len(requests) == 1
    assert requests[0]["question"] == wording
    assert requests[0]["mode"] == "unified"


def test_return_ignores_blank_composition_repeats_and_modified_keys(page, app_server):
    dialog = open_ask(page, app_server)
    field = dialog.get_by_label("What would you like to know?")
    requests = watch_questions(page)
    field.press("Enter")
    expect(field).to_have_value("")
    assert requests == []
    field.fill("   ")
    field.press("Enter")
    expect(field).to_have_value("   ")
    assert requests == []
    field.fill(PROGRESS_QUESTION)
    for options in (
        {"isComposing": True},
        {"keyCode": 229},
        {"repeat": True},
        {"altKey": True},
        {"ctrlKey": True},
        {"metaKey": True},
    ):
        field.dispatch_event("keydown", {"key": "Enter", "bubbles": True, **options})
    page.evaluate(
        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
    )
    assert requests == []
    field.press("Enter")
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    assert len(requests) == 1


def test_return_while_sending_does_not_send_another_request(page, app_server):
    dialog = open_ask(page, app_server)
    field = dialog.get_by_label("What would you like to know?")
    requests = watch_questions(page)
    release = hold_response(page, "/qa/ask")
    try:
        field.fill(PROGRESS_QUESTION)
        field.press("Enter")
        expect(dialog.get_by_role("button", name=ASK, exact=True)).to_be_disabled()
        field.press("Enter")
        field.press("Enter")
        assert len(requests) == 1
    finally:
        release.evaluate("release => release()")
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    assert len(requests) == 1
