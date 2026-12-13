"""Incremental checked answers stay temporary and isolated in the native dialog."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_ask_ai import open_ask, send
from tests.e2e.test_ask_ai_progress import PROGRESS_QUESTION


def controlled_stream(
    page, *, terminal="complete", mismatch=False, fragmented=False, malformed=""
):
    return page.evaluate_handle(
        """({terminal, mismatch, fragmented, malformed}) => {
            const original = window.fetch.bind(window);
            let release;
            window.streamAborted = false;
            window.fetch = async (path, options) => {
                if (path !== '/qa/ask') return original(path, options);
                window.fetch = original;
                const headers = new Headers(options.headers);
                headers.set('Accept', 'application/json');
                const response = await original(path, {...options, headers});
                const answer = await response.json();
                const request = JSON.parse(options.body);
                const base = {request_id: request.request_id, provider_id: request.provider_id};
                const encode = event => new TextEncoder().encode(JSON.stringify(event) + '\\n');
                const stream = new ReadableStream({start(controller) {
                    const bytes = encode({...base, type: 'section', answer: {...answer,
                        completed_at: null, claims: malformed === 'uncited-section' ? [{text: 'Uncited policy text'}] : [{...answer.claims[0], text: 'Checked résumé 🌺'}]}});
                    if (fragmented) {
                        for (let index = 0; index < bytes.length; index++) controller.enqueue(bytes.slice(index, index + 1));
                    } else controller.enqueue(bytes);
                    release = () => {
                        if (terminal !== 'disconnect') {
                            controller.enqueue(encode({...base, request_id: mismatch ? crypto.randomUUID() : base.request_id,
                                type: terminal, answer: terminal === 'complete' ? {...answer, state: malformed === 'inconsistent-complete' ? 'failed' : answer.state} : null}));
                        }
                        controller.close();
                    };
                    options.signal?.addEventListener('abort', () => {
                        window.streamAborted = true;
                        controller.error(new DOMException('Aborted', 'AbortError'));
                    }, {once: true});
                }});
                return new Response(stream, {headers: {'Content-Type': 'application/x-ndjson'}});
            };
            return () => release();
        }""",
        {
            "terminal": terminal,
            "mismatch": mismatch,
            "fragmented": fragmented,
            "malformed": malformed,
        },
    )


@pytest.mark.parametrize("fragmented", [False, True])
def test_checked_content_arrives_before_the_terminal_answer(
    page, app_server, fragmented
):
    dialog = open_ask(page, app_server)
    release = controlled_stream(page, fragmented=fragmented)
    send(dialog, PROGRESS_QUESTION)
    answer = dialog.locator("#ask-answer")
    expect(answer).to_contain_text("Checked résumé 🌺")
    expect(dialog.get_by_text("AI-generated answer", exact=True)).to_be_visible()
    expect(dialog.get_by_text("Answer in progress", exact=True)).to_be_visible()
    expect(dialog.get_by_text("Supported answer", exact=True)).to_have_count(0)
    expect(answer).to_have_attribute("aria-busy", "true")
    expect(dialog.get_by_role("status")).to_have_text("Completing your answer…")
    expect(
        dialog.get_by_role("button", name="Ask question", exact=True)
    ).to_be_disabled()
    release.evaluate("release => release()")
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()
    expect(answer).not_to_contain_text("Checked résumé")
    expect(answer).to_have_attribute("aria-busy", "false")
    expect(answer).to_contain_text("Onboarding records as of ")
    expect(answer).to_contain_text("Answered ")
    expect(answer).not_to_contain_text("Question captured")


@pytest.mark.parametrize(
    "terminal,mismatch", [("error", False), ("disconnect", False), ("complete", True)]
)
def test_incomplete_or_mismatched_answer_clears_checked_content(
    page, app_server, terminal, mismatch
):
    dialog = open_ask(page, app_server)
    release = controlled_stream(page, terminal=terminal, mismatch=mismatch)
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.locator("#ask-answer")).to_contain_text("Checked résumé")
    release.evaluate("release => release()")
    expect(dialog.locator("#ask-answer")).to_be_empty()
    expect(dialog.get_by_role("status")).to_contain_text("could not be completed")
    expect(
        dialog.get_by_role("button", name="Ask question", exact=True)
    ).to_be_enabled()
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()


def test_closing_aborts_stream_and_reopening_has_no_content_or_replay(page, app_server):
    dialog = open_ask(page, app_server)
    controlled_stream(page)
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.locator("#ask-answer")).to_contain_text("Checked résumé")
    page.keyboard.press("Escape")
    assert page.evaluate("window.streamAborted")
    page.get_by_role("button", name="Ask AI", exact=True).click()
    expect(dialog.locator("#ask-answer")).to_be_empty()
    expect(dialog.get_by_label("What would you like to know?")).to_have_value("")
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.get_by_text("Supported answer", exact=True)).to_be_visible()


@pytest.mark.parametrize("malformed", ["uncited-section", "inconsistent-complete"])
def test_malformed_stream_content_never_becomes_supported_answer(
    page, app_server, malformed
):
    dialog = open_ask(page, app_server)
    release = controlled_stream(page, malformed=malformed)
    send(dialog, PROGRESS_QUESTION)
    if malformed == "inconsistent-complete":
        expect(dialog.locator("#ask-answer")).to_contain_text("Checked résumé")
        release.evaluate("release => release()")
    expect(dialog.locator("#ask-answer")).to_be_empty()
    expect(dialog.get_by_role("status")).to_contain_text("could not be completed")


@pytest.mark.parametrize("malformed", ["uncited", "inconsistent"])
def test_json_compatibility_also_rejects_malformed_answers(page, app_server, malformed):
    dialog = open_ask(page, app_server)

    def corrupt(route):
        response = route.fetch(
            headers={**route.request.headers, "accept": "application/json"}
        )
        answer = response.json()
        if malformed == "uncited":
            answer["claims"] = [{"text": "Uncited policy text"}]
        else:
            answer["state"] = "failed"
        route.fulfill(response=response, json=answer)

    page.route("**/qa/ask", corrupt)
    send(dialog, PROGRESS_QUESTION)
    expect(dialog.locator("#ask-answer")).to_be_empty()
    expect(dialog.get_by_role("status")).to_contain_text("could not be completed")
