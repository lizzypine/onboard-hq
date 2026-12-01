"""The unified assistant is accessible without disturbing provider work."""

from uuid import uuid4

import psycopg
from playwright.sync_api import expect

from tests.e2e.test_ask_ai import load_dashboard, open_ask, send
from tests.e2e.test_provider_creation import fill_form, open_form, save_form

PROGRESS_QUESTION = "Where are we with this person's onboarding?"


def test_fixed_launcher_help_supports_hover_keyboard_and_tap(page, app_server):
    trigger = load_dashboard(page, app_server)
    help_button = page.get_by_role("button", name="About Ask AI", exact=True)
    help_text = page.get_by_role("region", name="About Ask AI")
    expect(help_button).to_be_visible()
    expect(help_text).to_be_hidden()
    help_button.hover()
    expect(help_text).to_contain_text("saved records")
    page.mouse.move(0, 0)
    expect(help_text).to_be_hidden()
    help_button.focus()
    expect(help_text).to_be_visible()
    page.keyboard.press("Escape")
    expect(help_text).to_be_hidden()
    expect(help_button).to_be_focused()
    help_button.click()
    expect(help_text).to_be_visible()
    help_text.get_by_role("button", name="Dismiss Ask AI explanation").click()
    expect(help_text).to_be_hidden()
    expect(help_button).to_be_focused()

    page.set_viewport_size({"width": 390, "height": 680})
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    bounds = trigger.evaluate("""node => {
        const box = node.getBoundingClientRect();
        return [box.left, box.right, box.top, box.bottom];
    }""")
    assert 0 <= bounds[0] < bounds[1] <= 390
    assert 0 <= bounds[2] < bounds[3] < 680
    assert bounds[3] > 580
    assert (
        trigger.evaluate("node => getComputedStyle(node.parentElement).position")
        == "fixed"
    )
    help_button.click()
    expect(help_text).to_be_visible()
    assert help_text.evaluate("node => node.getBoundingClientRect().left") >= 0
    assert page.evaluate("document.documentElement.scrollWidth") == 390


def test_launcher_has_no_requirement_actions_or_binding_fetch(page, app_server):
    bindings = []
    page.on(
        "request",
        lambda request: (
            bindings.append(request.url)
            if "/requirement-topics" in request.url
            else None
        ),
    )
    trigger = load_dashboard(page, app_server)
    expect(trigger).to_be_enabled()
    expect(page.get_by_role("button", name="Ask about this requirement")).to_have_count(
        0
    )
    assert bindings == []
    trigger.click()
    dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
    example = dialog.get_by_role(
        "button", name="Where are we with this person's onboarding?", exact=True
    )
    example.click()
    expect(dialog.get_by_label("What would you like to know?")).to_have_value(
        "Where are we with this person's onboarding?"
    )
    expect(dialog).to_contain_text("saved onboarding records")
    expect(
        dialog.get_by_role(
            "button", name="Is anyone holding up onboarding?", exact=True
        )
    ).to_be_visible()


def test_phone_help_opens_and_dismisses_on_touch_without_asking(page, app_server):
    context = page.context.browser.new_context(
        has_touch=True, viewport={"width": 390, "height": 680}
    )
    try:
        touch_page = context.new_page()
        load_dashboard(touch_page, app_server)
        button = touch_page.get_by_role("button", name="About Ask AI", exact=True)
        help_text = touch_page.get_by_role("region", name="About Ask AI")
        button.tap()
        expect(help_text).to_be_visible()
        expect(touch_page.locator("#ask-dialog")).not_to_have_attribute("open", "")
        help_text.get_by_role("button", name="Dismiss Ask AI explanation").tap()
        expect(help_text).to_be_hidden()
        button.tap()
        expect(help_text).to_be_visible()
        touch_page.get_by_role("button", name="Ask AI", exact=True).tap()
        expect(help_text).to_be_hidden()
        expect(
            touch_page.get_by_role("dialog", name="Ask AI", exact=True)
        ).to_be_visible()
    finally:
        context.close()


def test_onboarding_answer_retains_evidence_and_labels_earlier_snapshot(
    page, app_server, seeded_provider, tmp_path
):
    before = page.request.get(
        app_server.url + f"/providers/{seeded_provider.id}"
    ).json()
    trigger = load_dashboard(page, app_server)
    page.screenshot(path=tmp_path / "ask-ai-launcher-desktop.png", full_page=True)
    page.set_viewport_size({"width": 390, "height": 680})
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.screenshot(path=tmp_path / "ask-ai-launcher-mobile.png")
    trigger.click()
    dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
    with page.expect_response("**/qa/ask") as answered:
        send(dialog, PROGRESS_QUESTION)
    saved = answered.value.json()
    assert saved["evidence_scope"] == "onboarding"
    assert saved["progress_captured_at"]
    assert not saved["progress_outdated"]
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    expect(dialog.locator("#ask-answer")).to_contain_text(
        "2 of 5 requirements finished; 3 remaining; 0 overdue; 0 need review."
    )
    expect(
        dialog.get_by_text("Onboarding snapshot captured", exact=False)
    ).to_be_visible()
    citations = [
        citation
        for claim in saved["claims"]
        for citation in claim["progress_citations"]
    ]
    assert citations
    drug = next(
        req for req in seeded_provider.requirements if req.name == "Drug screening"
    )
    citation = next(item for item in citations if item["requirement_id"] == drug.id)
    detail = (
        dialog.locator("details.knowledge-progress-citation")
        .filter(has_text="Drug screening")
        .first
    )
    detail.locator("summary").click()
    expect(detail.locator("blockquote")).to_have_text(citation["quote"])
    expect(detail).to_contain_text("Saved onboarding record")
    expect(detail).to_contain_text("Evidence ID")
    dialog.screenshot(path=tmp_path / "ask-ai-progress-mobile.png")
    page.set_viewport_size({"width": 1280, "height": 900})
    dialog.evaluate("node => { node.scrollTop = 0; }")
    dialog.screenshot(path=tmp_path / "ask-ai-progress-desktop.png")
    print(f"Ask AI visual artifacts: {tmp_path}")
    assert (
        page.request.get(app_server.url + f"/providers/{seeded_provider.id}").json()
        == before
    )

    page.keyboard.press("Escape")
    with psycopg.connect(app_server.database_url) as connection:
        connection.execute(
            "UPDATE requirements SET status='Completed',version=version+1 WHERE id=%s",
            (drug.id,),
        )
    page.reload()
    page.get_by_role("button", name="Ask AI", exact=True).click()
    dialog.get_by_text("Question history", exact=True).click()
    dialog.locator("#ask-history-items").get_by_role(
        "button", name=PROGRESS_QUESTION, exact=True
    ).click()
    expect(dialog.get_by_text("Historical answer", exact=True)).to_be_visible()
    expect(
        dialog.locator("#ask-answer").get_by_text(
            "Earlier onboarding snapshot", exact=True
        )
    ).to_be_visible()
    expect(dialog.locator("#ask-answer")).to_contain_text("Ask a new question")
    expect(dialog.get_by_text("Outdated guidance", exact=True)).to_have_count(0)
    retained = (
        dialog.locator("details.knowledge-progress-citation")
        .filter(has_text="Drug screening")
        .first
    )
    retained.locator("summary").click()
    expect(retained.locator("blockquote")).to_have_text(citation["quote"])


def test_responsibility_answer_keeps_unknown_people_unknown(page, app_server):
    dialog = open_ask(page, app_server)
    send(dialog, "Is anyone holding up onboarding?")
    expect(dialog.locator("#ask-answer")).to_contain_text(
        "This answer does not establish a responsible person or team from the supplied saved evidence."
    )
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    expect(dialog.locator("details.knowledge-progress-citation").first).to_be_visible()


def test_reported_handoff_shows_exact_saved_provenance(
    page, app_server, seeded_provider
):
    quote = "Sam in HR is waiting for the drug screening result."
    with psycopg.connect(app_server.database_url) as connection:
        update = connection.execute(
            """INSERT INTO updates(request_id,provider_id,original_text,processing_state,message)
            VALUES (%s,%s,%s,'completed','') RETURNING id,created_at""",
            (uuid4(), seeded_provider.id, quote),
        ).fetchone()
    dialog = open_ask(page, app_server)
    with page.expect_response("**/qa/ask") as answered:
        send(dialog, "Is anyone holding up onboarding?")
    saved = answered.value.json()
    citation = next(
        citation
        for claim in saved["claims"]
        for citation in claim["progress_citations"]
        if citation["update_id"] == update[0]
    )
    assert citation["review_state"] == "unreviewed"
    assert citation["created_at"]
    assert quote in citation["quote"]
    expect(dialog.locator("#ask-answer")).to_contain_text(
        "Unreviewed reported handoff for Drug screening"
    )
    detail = dialog.locator("details.knowledge-progress-citation").filter(
        has_text=f"Saved update #{update[0]}"
    )
    detail.locator("summary").click()
    expect(detail.locator("blockquote")).to_have_text(citation["quote"])
    metadata = detail.locator("dl")
    expect(metadata).to_contain_text("Update ID")
    expect(metadata).to_contain_text(str(update[0]))
    expect(metadata).to_contain_text("Review state")
    expect(metadata).to_contain_text("unreviewed")
    expect(metadata).to_contain_text("Hawaii")


def test_mixed_answer_distinguishes_unavailable_licensing_guidance(page, app_server):
    dialog = open_ask(page, app_server)
    with page.expect_response("**/qa/ask") as answered:
        send(dialog, "What is outstanding and what are the licensing steps?")
    saved = answered.value.json()
    assert saved["evidence_scope"] == "mixed"
    assert saved["guidance_unavailable"]
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    expect(
        dialog.get_by_text("Licensing guidance unavailable", exact=True)
    ).to_be_visible()
    expect(dialog.locator("#ask-answer")).to_contain_text(
        "Saved onboarding progress is shown"
    )
    expect(dialog.locator("#ask-answer")).to_contain_text("3 remaining")
    expect(dialog.get_by_text("Outdated guidance", exact=True)).to_have_count(0)


def test_retained_progress_quotes_render_untrusted_text_safely(page, app_server):
    form = open_form(page, app_server)
    fill_form(form, name="Dr. Synthetic <img src=x onerror=window.injected=true>")
    save_form(page, app_server, form)
    page.get_by_role("button", name="Ask AI", exact=True).click()
    dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    detail = dialog.locator("details.knowledge-progress-citation").first
    detail.locator("summary").click()
    expect(detail.locator("blockquote")).to_contain_text(
        "Dr. Synthetic <img src=x onerror=window.injected=true>"
    )
    assert dialog.locator("img").count() == 0
    assert page.evaluate("window.injected") is None


def test_bounded_history_notice_does_not_mark_current_progress_old(
    page, app_server, seeded_provider
):
    with (
        psycopg.connect(app_server.database_url) as connection,
        connection.cursor() as cursor,
    ):
        cursor.executemany(
            """INSERT INTO updates(request_id,provider_id,original_text,processing_state,message)
            VALUES (%s,%s,'Synthetic administrative note.','completed','')""",
            [(uuid4(), seeded_provider.id) for _ in range(52)],
        )
    dialog = open_ask(page, app_server)
    with page.expect_response("**/qa/ask") as answered:
        send(dialog, PROGRESS_QUESTION)
    saved = answered.value.json()
    assert saved["history_truncated"]
    assert not saved["progress_outdated"]
    expect(dialog.get_by_text("Limited saved history", exact=True)).to_be_visible()
    expect(dialog.locator("#ask-answer")).to_contain_text(
        "The full checklist was captured"
    )
    expect(dialog.get_by_text("Earlier onboarding snapshot", exact=True)).to_have_count(
        0
    )
    expect(dialog.get_by_text("Outdated guidance", exact=True)).to_have_count(0)


def test_lost_progress_response_recovers_same_snapshot_without_resubmitting(
    page, app_server, seeded_provider
):
    posted = []
    requests = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith("/qa/ask")
            else None
        ),
    )

    def lose_saved_response(route):
        response = route.fetch()
        assert response.ok, response.text()
        posted.append(response.json())
        route.abort()

    dialog = open_ask(page, app_server)
    page.route("**/qa/ask", lose_saved_response, times=1)
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.get_by_role("button", name="Check for answer")).to_be_visible()
    assert len(posted) == 1
    saved = posted[0]
    assert saved["evidence_scope"] == "onboarding"
    drug = next(
        req for req in seeded_provider.requirements if req.name == "Drug screening"
    )
    with psycopg.connect(app_server.database_url) as connection:
        connection.execute(
            "UPDATE requirements SET status='Completed',version=version+1 WHERE id=%s",
            (drug.id,),
        )
    page.reload()
    recovery_url = app_server.url + "/qa/requests/" + saved["request_id"]
    with page.expect_response(recovery_url) as recovered:
        page.get_by_role("button", name="Ask AI", exact=True).click()
    retained = recovered.value.json()
    assert retained["id"] == saved["id"]
    assert retained["claims"] == saved["claims"]
    assert retained["progress_captured_at"] == saved["progress_captured_at"]
    expect(
        dialog.get_by_text("Earlier onboarding snapshot", exact=True)
    ).to_be_visible()
    assert len(posted) == 1
    assert len(requests) == 1
