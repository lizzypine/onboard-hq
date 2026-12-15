"""Ask AI stays scoped, read-only and usable with temporary cited answers."""

import json
from html import escape
from urllib.parse import urlsplit

import psycopg
import pytest
from playwright.sync_api import expect

from tests.e2e.knowledge_data import (
    QUOTE,
    create_source,
    import_official,
    publish_source,
)
from tests.e2e.requirement_ui import open_all_history
from tests.e2e.test_provider_creation import fill_form, save_form

RENEWAL_QUESTION = "When does renewal apply?"
ASK = "Ask question"


def load_dashboard(page, server):
    page.goto(server.url)
    expect(page.get_by_role("button", name="Analyze update")).to_be_enabled()
    button = page.get_by_role("button", name="Ask AI", exact=True)
    assert button.count() == 1, "The selected provider needs one Ask AI launcher."
    return button


def open_ask(page, server):
    button = load_dashboard(page, server)
    button.click()
    dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
    expect(dialog).to_be_visible()
    return dialog


def answer_payload(response):
    if "application/x-ndjson" not in response.headers.get("content-type", ""):
        return response.json()
    events = [json.loads(line) for line in response.text().splitlines()]
    assert events[-1]["type"] == "complete"
    return events[-1]["answer"]


def send(dialog, question):
    dialog.get_by_label("What would you like to know?").fill(question)
    dialog.get_by_role("button", name=ASK).click()


def test_retention_notice_and_dialog_clearing(page, app_server):
    dialog = open_ask(page, app_server)
    expect(dialog).to_contain_text("retained in Logfire")
    expect(dialog).to_contain_text("Use synthetic information only")
    question = dialog.get_by_label("What would you like to know?")
    question.fill("Synthetic question to discard")
    dialog.get_by_role("button", name="Close Ask AI").click()
    page.get_by_role("button", name="Ask AI", exact=True).click()
    expect(question).to_have_value("")


def test_ask_modal_keyboard_focus_and_suggestions(page, app_server):
    button = load_dashboard(page, app_server)
    expect(page.locator("#ask-dialog")).not_to_have_attribute("open", "")
    button.focus()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
    question = dialog.get_by_label("What would you like to know?")
    expect(question).to_be_focused()
    expect(dialog).to_contain_text("Dentist")
    expect(dialog).to_contain_text("Hawaii")
    posts = []
    page.on("request", lambda req: posts.append(req) if req.method == "POST" else None)
    for wording in (
        "How many CE credits does a dentist need each year?",
        "Which requirements are overdue?",
        "What do I need before applying for DEA?",
        "Which DEA forms are used?",
    ):
        dialog.get_by_role("button", name=wording, exact=True).click()
        expect(question).to_have_value(wording)
        expect(question).to_be_focused()
        assert posts == []
    for _ in range(8):
        page.keyboard.press("Tab")
        assert page.evaluate(
            "document.querySelector('#ask-dialog').contains(document.activeElement) || document.activeElement === document.body"
        )
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(button).to_be_focused()
    button.click()
    dialog.get_by_role("button", name="Close Ask AI").click()
    expect(button).to_be_focused()
    assert posts == []


def test_both_roles_can_ask_for_archived_providers(page, app_server, seeded_provider):
    dialog = open_ask(page, app_server)
    page.keyboard.press("Escape")
    with psycopg.connect(app_server.database_url) as connection:
        connection.execute(
            "UPDATE providers SET archived_at=now() WHERE id=%s", (seeded_provider.id,)
        )
    page.get_by_label("Provider view").select_option("archived")
    expect(page.locator("#provider-description")).to_contain_text("Archived")
    expect(page.get_by_label("Original update")).to_be_visible()
    expect(page.get_by_role("button", name="Analyze update")).to_be_disabled()
    for role in ("proposer", "manager"):
        page.get_by_label("Simulated role").select_option(role)
        page.get_by_role("button", name="Ask AI", exact=True).click()
        send(dialog, "When can I apply for DEA?")
        expect(
            dialog.get_by_text("Cannot answer from the available information")
        ).to_be_visible()
        page.keyboard.press("Escape")
    assert (
        page.request.get(
            app_server.url + f"/providers/{seeded_provider.id}/answers"
        ).status
        == 404
    )
    with psycopg.connect(app_server.database_url) as connection:
        assert connection.execute("SELECT count(*) FROM qa_runs").fetchone() == (0,)


def test_unlabelled_official_citation_identifies_its_retained_version(page, app_server):
    raw = ("<h2>Board rules review</h2><p>" + escape(QUOTE) + "</p>").encode()
    version = import_official(app_server, raw)
    publish_source(page, app_server, version)
    dialog = open_ask(page, app_server)
    send(dialog, RENEWAL_QUESTION)
    dialog.get_by_text("[1] Board of Dentistry laws and rules", exact=True).click()
    expect(dialog.get_by_text("Official guidance", exact=True)).to_be_visible()
    expect(dialog.get_by_text(f"Version {version}", exact=True)).to_be_visible()
    dialog.get_by_role("button", name="View retained source").click()
    retained = dialog.get_by_role("region", name="Retained source")
    expect(retained).to_contain_text(f"Version {version}")
    expect(retained).to_contain_text(QUOTE)
    expect(retained.get_by_role("link", name="Official source")).to_be_visible()


def test_citation_source_survives_withdrawal_but_answer_clears_on_reload(
    page, app_server, seeded_provider
):
    version = create_source(page, app_server, stated_revision="Synthetic edition 2")
    publish_source(page, app_server, version)
    before = page.request.get(
        app_server.url + f"/providers/{seeded_provider.id}"
    ).json()
    dialog = open_ask(page, app_server)
    send(dialog, RENEWAL_QUESTION)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    expect(dialog.get_by_text("AI-generated answer", exact=True)).to_be_visible()
    dialog.get_by_text("[1] Internal licensing guide", exact=True).click()
    expect(dialog.locator("blockquote")).to_have_text(QUOTE)
    expect(dialog.get_by_text("Internal procedure")).to_be_visible()
    expect(dialog.get_by_text("Synthetic edition 2")).to_be_visible()
    expect(dialog.get_by_text("Renewal review", exact=True)).to_be_visible()
    expect(dialog.get_by_text("Effective from")).to_be_visible()
    expect(dialog.get_by_text("Unknown", exact=True).first).to_be_visible()
    dialog.get_by_role("button", name="View retained source").click()
    retained = dialog.get_by_role("region", name="Retained source")
    expect(retained).to_contain_text(QUOTE)
    with page.expect_download() as matched:
        retained.get_by_role("link", name="Download original").click()
    assert QUOTE in matched.value.path().read_text()
    assert dialog.locator("img").count() == 0
    assert page.evaluate("window.injected") is None

    details = page.request.get(app_server.url + f"/knowledge/versions/{version}").json()
    from uuid import uuid4

    response = page.request.post(
        app_server.url + f"/knowledge/versions/{version}/withdraw",
        data={
            "operation_id": str(uuid4()),
            "expected_revision": details["draft_revision"],
        },
        headers={"X-Demo-Role": "manager"},
    )
    assert response.ok, response.text()
    dialog = open_ask(page, app_server)
    expect(dialog.locator("#ask-answer")).to_be_empty()
    expect(dialog.get_by_text("Question history", exact=True)).to_have_count(0)
    send(dialog, RENEWAL_QUESTION)
    expect(
        dialog.get_by_text("Cannot answer from the available information")
    ).to_be_visible()
    assert (
        page.request.get(app_server.url + f"/knowledge/versions/{version}").json()[
            "status"
        ]
        == "withdrawn"
    )
    page.keyboard.press("Escape")
    open_all_history(page)
    expect(page.locator("#history-entries")).to_have_text("No saved updates yet.")
    assert (
        page.request.get(app_server.url + f"/providers/{seeded_provider.id}").json()
        == before
    )


@pytest.mark.parametrize(
    ("question", "outcome", "detail"),
    [
        (
            "How much CE do I personally have left?",
            "More information needed",
            "Initial licensure date",
        ),
        (
            "Are these renewal instructions in conflict?",
            "Conflicting guidance",
            "Ask a Manager",
        ),
        (
            "Is renewal temporarily unavailable?",
            "Service unavailable",
            "temporarily unavailable",
        ),
        (
            "What is the approval date? <img src=x onerror=window.injected=true>",
            "Cannot answer from the available information",
            "Individual approval",
        ),
    ],
)
def test_answer_outcomes_and_untrusted_questions(
    page, app_server, question, outcome, detail
):
    publish_source(page, app_server, create_source(page, app_server))
    dialog = open_ask(page, app_server)
    send(dialog, question)
    expect(dialog.get_by_text(outcome, exact=True)).to_be_visible()
    expect(dialog.get_by_text(detail, exact=False).first).to_be_visible()
    if outcome == "Service unavailable":
        expect(dialog.get_by_text("AI-generated answer", exact=True)).to_have_count(0)
    assert dialog.locator("img").count() == 0
    assert page.evaluate("window.injected") is None


def test_close_reopen_discards_late_answer_and_next_question_has_new_uuid(
    page, app_server, seeded_provider
):
    from tests.e2e.test_input_ai_feedback import hold_response

    publish_source(page, app_server, create_source(page, app_server))
    dialog = open_ask(page, app_server)
    posted, checked = [], []
    page.on(
        "request",
        lambda req: (
            posted.append(req.post_data_json)
            if req.method == "POST" and req.url.endswith("/qa/ask")
            else None
        ),
    )
    page.on(
        "request",
        lambda req: checked.append(req.url) if "/qa/requests/" in req.url else None,
    )
    release = hold_response(page, "/qa/ask")
    with page.expect_response("**/qa/ask") as completed:
        send(dialog, RENEWAL_QUESTION)
    assert completed.value.ok
    expect(
        dialog.get_by_text("Preparing an AI-generated answer…", exact=True)
    ).to_be_visible()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Ask AI", exact=True).click()
    release.evaluate("release => release()")
    expect(dialog.locator("#ask-answer")).to_be_empty()
    expect(dialog.locator(".ask-spinner")).to_be_hidden()
    assert len(posted) == 1 and checked == []
    send(dialog, "How much CE do I personally have left?")
    expect(dialog.get_by_text("More information needed", exact=True)).to_be_visible()
    assert len(posted) == 2 and posted[0]["request_id"] != posted[1]["request_id"]
    assert all(body["provider_id"] == seeded_provider.id for body in posted)


def test_provider_switch_during_answer_does_not_show_previous_provider(
    page, app_server, seeded_provider
):
    publish_source(page, app_server, create_source(page, app_server))
    open_ask(page, app_server)
    page.keyboard.press("Escape")
    page.get_by_label("Simulated role").select_option("manager")
    page.get_by_role("button", name="Add provider", exact=True).click()
    form = page.get_by_role("form", name="Add provider")
    fill_form(form, name="Dr. Other Synthetic")
    created = save_form(page, app_server, form)
    provider = page.get_by_label("Provider", exact=True)
    provider.select_option(str(seeded_provider.id))
    trigger = page.get_by_role("button", name="Ask AI", exact=True)
    trigger.click()
    dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
    page.get_by_label("What would you like to know?").fill(RENEWAL_QUESTION)
    held = []

    def delay_response(route):
        held.append((route, route.fetch()))

    page.route("**/qa/ask", delay_response)
    dialog.get_by_role("button", name=ASK).click()
    expect(dialog.locator(".ask-spinner")).to_be_visible()
    page.keyboard.press("Escape")
    provider.select_option(str(created["id"]))
    expect(trigger).to_be_enabled()
    trigger.click()
    for route, response in held:
        route.fulfill(response=response)
    expect(dialog.get_by_label("What would you like to know?")).to_have_value("")
    expect(dialog.get_by_text("Supported answer", exact=True)).to_have_count(0)
    expect(dialog.locator(".ask-spinner")).to_be_hidden()
    expect(dialog.locator("#ask-answer")).to_have_attribute("aria-busy", "false")
    expect(dialog.get_by_text("Question history", exact=True)).to_have_count(0)
    page.keyboard.press("Escape")
    provider.select_option(str(seeded_provider.id))
    trigger.click()
    expect(dialog.get_by_label("What would you like to know?")).to_have_value("")
    expect(dialog.locator("#ask-answer")).to_be_empty()


def test_general_question_preserves_update_and_pending_review_drafts(
    page, app_server, seeded_provider
):
    load_dashboard(page, app_server)
    update = page.get_by_label("Original update", exact=True)
    update.fill("Drug screening completed.")
    page.get_by_role("button", name="Analyze update").click()
    expect(page.get_by_text("1 pending suggestion", exact=True)).to_be_visible()
    page.get_by_label("Simulated role").select_option("manager")
    update.fill("Unsubmitted synthetic update")
    action = page.get_by_role("button", name="Ask AI", exact=True)
    expect(action).to_be_visible()
    action.click()
    dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
    expect(dialog.locator("#ask-scope")).to_contain_text(seeded_provider.name)
    with page.expect_request(lambda req: urlsplit(req.url).path == "/qa/ask") as sent:
        send(dialog, "Which DEA forms are used?")
    assert sent.value.post_data_json["requirement_id"] is None
    assert sent.value.post_data_json["mode"] == "unified"
    assert sent.value.post_data_json["provider_id"] == seeded_provider.id
    page.keyboard.press("Escape")
    expect(action).to_be_focused()
    expect(update).to_have_value("Unsubmitted synthetic update")
    expect(page.get_by_role("article", name="Drug screening")).to_contain_text(
        "Drug screening completed."
    )
    expect(page.get_by_role("button", name="Add provider", exact=True)).to_be_visible()


def test_phone_dialog_contained_scroll_and_safe_quote(page, app_server):
    page.set_viewport_size({"width": 390, "height": 680})
    publish_source(page, app_server, create_source(page, app_server))
    dialog = open_ask(page, app_server)
    send(dialog, RENEWAL_QUESTION)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    dialog.get_by_text("[1] Internal licensing guide", exact=True).click()
    dialog.get_by_role("button", name="View retained source").click()
    expect(dialog.get_by_role("region", name="Retained source")).to_be_visible()
    geometry = dialog.evaluate("""node => {
      const box = node.getBoundingClientRect();
      return [box.left, box.right, box.height, node.scrollHeight, node.clientHeight,
        node.scrollWidth, node.clientWidth, document.documentElement.scrollWidth];
    }""")
    (
        left,
        right,
        height,
        scroll_height,
        client_height,
        scroll_width,
        client_width,
        page_width,
    ) = geometry
    assert 0 <= left < right <= 390 and height < 680
    assert (
        scroll_height > client_height
        and scroll_width == client_width
        and page_width == 390
    )


def test_requirement_dialog_guards_its_draft_before_opening_general_launcher(
    page, app_server, seeded_provider
):
    load_dashboard(page, app_server)
    page.get_by_label("Original update").fill("Drug screening completed.")
    page.get_by_role("button", name="Analyze update").click()
    expect(page.get_by_text("1 pending suggestion", exact=True)).to_be_visible()
    page.get_by_label("Simulated role").select_option("manager")
    correction = page.get_by_role("article", name="Drug screening").get_by_label(
        "Reviewed status"
    )
    correction.select_option("Incomplete")
    row = page.locator(".requirement-row").filter(has_text="Drug screening")
    row.get_by_role("button", name="Drug screening", exact=True).click()
    field = page.locator("#checklist-scheduled-date")
    field.fill("2026-11-20")
    page.locator("#history-dialog").get_by_role(
        "combobox", name="Checklist status"
    ).focus()
    page.once("dialog", lambda prompt: prompt.dismiss())
    page.keyboard.press("Escape")
    expect(page.locator("#history-dialog")).to_be_visible()
    expect(field).to_have_value("2026-11-20")
    page.once("dialog", lambda prompt: prompt.accept())
    page.keyboard.press("Escape")
    trigger = page.get_by_role("button", name="Ask AI", exact=True)
    trigger.click()
    dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
    expect(dialog.locator("#ask-scope")).to_contain_text(seeded_provider.name)
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    expect(correction).to_have_value("Incomplete")


def test_interrupted_question_is_not_recovered_after_reload_and_can_be_asked_again(
    page, app_server, seeded_provider
):
    posted, recovery = [], []
    page.on(
        "request",
        lambda req: (
            posted.append(req.post_data_json)
            if req.method == "POST" and req.url.endswith("/qa/ask")
            else None
        ),
    )
    page.on(
        "request",
        lambda req: (
            recovery.append(req.url)
            if "/qa/requests/" in req.url or req.url.endswith("/answers")
            else None
        ),
    )
    dialog = open_ask(page, app_server)

    def lose_response(route):
        response = route.fetch()
        assert response.ok
        route.abort()

    page.route("**/qa/ask", lose_response, times=1)
    send(dialog, RENEWAL_QUESTION)
    expect(dialog.get_by_role("status")).to_contain_text("Please ask again")
    expect(dialog.get_by_role("button", name=ASK)).to_be_enabled()
    expect(dialog.get_by_role("button", name="Check for answer")).to_have_count(0)
    with psycopg.connect(app_server.database_url) as conn:
        assert conn.execute("SELECT count(*) FROM qa_runs").fetchone() == (0,)
    page.reload()
    page.get_by_role("button", name="Ask AI", exact=True).click()
    expect(dialog.get_by_label("What would you like to know?")).to_have_value("")
    send(dialog, "Which DEA forms are used?")
    expect(
        dialog.get_by_text("Cannot answer from the available information")
    ).to_be_visible()
    assert len(posted) == 2 and posted[0]["request_id"] != posted[1]["request_id"]
    assert recovery == []


def test_knowledge_metadata_uses_hawaii_day_and_preserves_effective_dates(
    page, app_server
):
    page.goto(app_server.url)
    dates = page.evaluate("""async () => {
        const {dateOrUnknown} = await import('/static/knowledge-ui.js');
        return [dateOrUnknown('2026-11-24T04:00:00Z'), dateOrUnknown('2026-11-24')];
    }""")
    assert dates == ["2026-11-23", "2026-11-24"]


def test_dea_excerpt_selection_renders_exact_repeat_and_qualification(page, app_server):
    text = (
        "Synthetic DEA excerpt fixture.\n"
        "Form TEST-A is used for new requests.\n"
        "Form TEST-A is used for new requests.\n"
        "Exception: prior approvals retain their original conditions."
    )
    version = create_source(
        page,
        app_server,
        text=text,
        scopes=[{"provider_type": "Dentist", "jurisdiction": "HI", "topic": "dea"}],
    )
    publish_source(page, app_server, version)
    dialog = open_ask(page, app_server)
    with page.expect_response(
        lambda response: response.url.endswith("/qa/ask")
    ) as sent:
        send(dialog, "Which DEA forms are used?")
    answer = answer_payload(sent.value)
    assert answer["outcome"] == "supported"
    citations = [
        citation for claim in answer["claims"] for citation in claim["citations"]
    ]
    first = text.index("Form TEST-A")
    second = text.index("Form TEST-A", first + 1)
    assert citations[0]["char_start"] == second
    assert citations[0]["quote"] == "Form TEST-A is used for new requests.\n"
    assert (
        citations[1]["quote"]
        == "Exception: prior approvals retain their original conditions."
    )
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    expect(dialog.locator("#ask-answer")).to_contain_text("exception still applies")
    dialog.get_by_text("[1] Internal licensing guide", exact=True).click()
    expect(dialog.locator("blockquote")).to_have_text(
        [
            "Form TEST-A is used for new requests.",
            "Exception: prior approvals retain their original conditions.",
        ]
    )
    expect(dialog.locator("img")).to_have_count(0)
