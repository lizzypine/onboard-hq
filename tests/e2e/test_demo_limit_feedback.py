"""Demo limits preserve input and distinguish denials from uncertain saves."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_ask_ai import open_ask, send
from tests.e2e.test_checklist_edits import open_editor, read_edits, row
from tests.e2e.test_comments import comments, load, open_composer
from tests.e2e.test_provider_wizard import edit_addition, requirements_step

ALLOWANCE = "This demo session has used its 20 AI requests. You can still view and review saved work."
STORAGE = "This demo session has reached its saved-record limit. Existing saved work is still available."


def deny(route, *, code="demo_storage_limit", message=STORAGE, status=429):
    route.fulfill(status=status, json={"code": code, "detail": message})


@pytest.mark.parametrize(
    "status,code",
    [(429, "demo_storage_limit"), (413, "demo_body_limit"), (422, "demo_input_limit")],
)
def test_definite_provider_denial_restores_complete_editable_wizard(
    page, app_server, status, code
):
    dialog = requirements_step(page, app_server)
    edit_addition(dialog, name="Synthetic Orientation", date="2026-12-10").get_by_role(
        "button", name="Save requirement", exact=True
    ).click()
    dialog.locator("#save-provider").click()
    page.route(
        "**/providers",
        lambda route: (
            deny(route, status=status, code=code)
            if route.request.method == "POST"
            else route.continue_()
        ),
    )
    dialog.locator("#save-provider").click()
    expect(dialog).to_contain_text(STORAGE)
    expect(dialog.locator("#provider-back")).to_be_visible()
    expect(
        dialog.get_by_role("button", name="Add provider", exact=True)
    ).to_be_enabled()
    expect(dialog).to_contain_text("Synthetic Orientation")
    expect(dialog).to_contain_text("Dec 10, 2026")
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:provider-creation:v1')")
        is None
    )
    dialog.locator("#provider-back").click()
    expect(dialog).to_contain_text("Synthetic Orientation")


def test_exhausted_question_keeps_current_view_input(page, app_server):
    dialog = open_ask(page, app_server)
    posts = []

    def exhausted(route):
        posts.append(route.request.post_data_json)
        deny(route, code="demo_ai_allowance", message=ALLOWANCE)

    page.route("**/qa/ask", exhausted)
    question = "Which requirements remain outstanding?"
    send(dialog, question)
    expect(page.locator("#ask-status")).to_have_text(ALLOWANCE)
    expect(page.locator("#ask-question")).to_have_value(question)
    expect(
        dialog.get_by_role("button", name="Ask question", exact=True)
    ).to_be_enabled()
    assert len(posts) == 1
    dialog.get_by_role("button", name="Close Ask AI", exact=True).click()
    page.get_by_role("button", name="Ask AI", exact=True).click()
    expect(page.locator("#ask-question")).to_have_value("")


@pytest.mark.parametrize("kind", ["edit", "comment", "choice"])
@pytest.mark.parametrize(
    "status,code",
    [(429, "demo_storage_limit"), (413, "demo_body_limit"), (422, "demo_input_limit")],
)
def test_definite_save_denial_retains_editable_values(
    page, app_server, kind, status, code
):
    if kind == "comment":
        load(page, app_server)
        dialog, group = open_composer(page)
        field = group.get_by_label("Add a comment (optional)", exact=True)
        field.fill("Synthetic retained comment")
        pattern = "**/requirements/*/comments"
        save = group.get_by_role("button", name="Save comment", exact=True)
        key = "onboard-hq:pending-comment:v1"
    else:
        group = open_editor(page, app_server)
        if kind == "edit":
            field = group.get_by_role("combobox", name="Checklist status", exact=True)
            field.select_option("Completed")
            pattern = "**/requirements/*/edits"
            save = group.get_by_role("button", name="Save changes", exact=True)
            key = "onboard-hq:pending-checklist-edit:v2"
            dialog = page.locator("#history-dialog")
        else:
            group.get_by_role(
                "combobox", name="Checklist status", exact=True
            ).select_option(label="Make a new choice…")
            dialog = page.get_by_role(
                "dialog", name="Make a new status choice", exact=True
            )
            field = dialog.get_by_label("Status name", exact=True)
            field.fill("Synthetic retained status")
            pattern = "**/status-choices"
            save = dialog.get_by_role("button", name="Save choice", exact=True)
            key = "onboard-hq:pending-status-choice:v1"
    page.route(pattern, lambda route: deny(route, status=status, code=code))
    save.click()
    expect(dialog).to_contain_text(STORAGE)
    expect(field).to_be_enabled()
    expect(save).to_be_enabled()
    assert page.evaluate("(key)=>sessionStorage.getItem(key)", key) is None
    if kind == "edit":
        expect(field).to_have_value("Completed")
        expect(row(page)).to_contain_text("Scheduled")
    else:
        expect(field).to_have_value(
            "Synthetic retained comment"
            if kind == "comment"
            else "Synthetic retained status"
        )


@pytest.mark.parametrize(
    "status,code",
    [(429, "demo_storage_limit"), (413, "demo_body_limit"), (422, "demo_input_limit")],
)
def test_uncertain_provider_save_stays_frozen_after_later_limit_response(
    page, app_server, status, code
):
    dialog = requirements_step(page, app_server)
    dialog.locator("#save-provider").click()
    attempts = []

    def lost(route):
        if route.request.method != "POST":
            route.continue_()
            return
        attempts.append(route.request.post_data_json)
        assert route.fetch().status == 201
        route.abort()

    page.route("**/providers", lost)
    dialog.locator("#save-provider").click()
    expect(dialog).to_contain_text("could not be confirmed")
    before = page.evaluate("sessionStorage.getItem('onboard-hq:provider-creation:v1')")
    assert before is not None
    page.unroute("**/providers")
    page.reload()
    expect(page.get_by_role("button", name="Add provider", exact=True)).to_be_enabled()
    page.get_by_role("button", name="Add provider", exact=True).click()
    dialog = page.get_by_role("dialog", name="Add a provider", exact=True)
    page.route(
        "**/providers",
        lambda route: (
            deny(route, status=status, code=code)
            if route.request.method == "POST"
            else route.continue_()
        ),
    )
    dialog.get_by_role("button", name="Retry save", exact=True).click()
    expect(dialog).to_contain_text(STORAGE)
    expect(dialog.get_by_role("button", name="Retry save", exact=True)).to_be_enabled()
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:provider-creation:v1')")
        == before
    )
    page.unroute("**/providers")
    dialog.get_by_role("button", name="Retry save", exact=True).click()
    expect(dialog).to_be_hidden()
    assert len(page.request.get(app_server.url + "/providers").json()) == 2


@pytest.mark.parametrize(
    "status,code",
    [(429, "demo_storage_limit"), (413, "demo_body_limit"), (422, "demo_input_limit")],
)
def test_uncertain_edit_stays_frozen_after_later_limit_response(
    page, app_server, seeded_provider, status, code
):
    group = open_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status", exact=True).select_option(
        "Completed"
    )

    def lost(route):
        assert route.fetch().status == 201
        route.abort()

    pattern = "**/requirements/*/edits"
    page.route(pattern, lost)
    group.get_by_role("button", name="Save changes", exact=True).click()
    expect(page.locator("#checklist-status")).to_contain_text("could not be confirmed")
    before = page.evaluate(
        "sessionStorage.getItem('onboard-hq:pending-checklist-edit:v2')"
    )
    assert before is not None
    page.unroute(pattern)
    page.route(pattern, lambda route: deny(route, status=status, code=code))
    page.locator("#retry-history-edit").click()
    expect(page.locator("#history-edit-status")).to_contain_text(STORAGE)
    expect(page.locator("#retry-history-edit")).to_be_enabled()
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:pending-checklist-edit:v2')")
        == before
    )
    page.unroute(pattern)
    page.locator("#retry-history-edit").click()
    expect(row(page)).to_contain_text("Completed")
    assert len(read_edits(page, app_server, seeded_provider.id)) == 1


@pytest.mark.parametrize(
    "status,code",
    [(429, "demo_storage_limit"), (413, "demo_body_limit"), (422, "demo_input_limit")],
)
def test_uncertain_comment_survives_limit_on_read_only_reconciliation(
    page, app_server, seeded_provider, status, code
):
    load(page, app_server)
    dialog, group = open_composer(page)
    group.get_by_label("Add a comment (optional)", exact=True).fill(
        "Synthetic frozen comment"
    )

    def lost(route):
        assert route.fetch().status == 201
        route.abort()

    page.route("**/requirements/*/comments", lost)
    group.get_by_role("button", name="Save comment", exact=True).click()
    expect(dialog.locator("#history-comment-status")).to_contain_text(
        "could not be confirmed"
    )
    before = page.evaluate("sessionStorage.getItem('onboard-hq:pending-comment:v1')")
    assert before is not None
    page.unroute("**/requirements/*/comments")
    page.route(
        "**/providers/*/comments/*", lambda route: deny(route, status=status, code=code)
    )
    dialog.locator("#retry-history-comment").click()
    expect(dialog.locator("#history-comment-status")).to_contain_text(STORAGE)
    expect(dialog.locator("#retry-history-comment")).to_be_enabled()
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:pending-comment:v1')")
        == before
    )
    page.unroute("**/providers/*/comments/*")
    dialog.locator("#retry-history-comment").click()
    expect(dialog.locator("#history-comment-status")).to_contain_text("Comment saved")
    assert len(comments(page, app_server, seeded_provider.id)) == 1


@pytest.mark.parametrize(
    "status,code",
    [(429, "demo_storage_limit"), (413, "demo_body_limit"), (422, "demo_input_limit")],
)
def test_uncertain_choice_survives_limit_on_read_only_reconciliation(
    page, app_server, status, code
):
    group = open_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status", exact=True).select_option(
        label="Make a new choice…"
    )
    dialog = page.get_by_role("dialog", name="Make a new status choice", exact=True)
    dialog.get_by_label("Status name", exact=True).fill("Synthetic frozen status")

    def lost(route):
        assert route.fetch().status == 201
        route.abort()

    page.route("**/status-choices", lost)
    dialog.get_by_role("button", name="Save choice", exact=True).click()
    expect(dialog.get_by_role("status")).to_contain_text("could not be confirmed")
    before = page.evaluate(
        "sessionStorage.getItem('onboard-hq:pending-status-choice:v1')"
    )
    assert before is not None
    page.unroute("**/status-choices")
    page.route(
        "**/status-choices/*", lambda route: deny(route, status=status, code=code)
    )
    dialog.get_by_role("button", name="Retry saved status choice", exact=True).click()
    expect(dialog.get_by_role("status")).to_contain_text(STORAGE)
    expect(
        dialog.get_by_role("button", name="Retry saved status choice", exact=True)
    ).to_be_enabled()
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:pending-status-choice:v1')")
        == before
    )
    page.unroute("**/status-choices/*")
    dialog.get_by_role("button", name="Retry saved status choice", exact=True).click()
    expect(dialog).to_be_hidden()


def test_limit_helper_requires_complete_correlated_denial(page, app_server):
    page.goto(app_server.url)
    actual = page.evaluate("""async()=>{
      const {demoLimitMessage,isDefiniteDemoDenial}=await import('/static/demo-limits.js');
      const base={status:429,code:'demo_storage_limit',message:'Synthetic demo capacity reached.',responseComplete:true,requestMethod:'POST'};
      return [
        isDefiniteDemoDenial(base),
        isDefiniteDemoDenial({...base,responseComplete:false}),
        isDefiniteDemoDenial({...base,requestMethod:'GET'}),
        isDefiniteDemoDenial({...base,code:'unknown'}),
        isDefiniteDemoDenial({...base,status:409}),
        demoLimitMessage({...base,code:'demo_ai_allowance',retryAfterSeconds:60}),
        demoLimitMessage({...base,message:'x'.repeat(501)}),
      ];
    }""")
    assert actual == [
        True,
        False,
        False,
        False,
        False,
        "Synthetic demo capacity reached.",
        None,
    ]


@pytest.mark.parametrize("code", ["demo_ai_rate", "demo_ai_busy"])
def test_temporary_ai_limit_allows_only_explicit_retry(page, app_server, code):
    dialog = open_ask(page, app_server)
    attempts = []

    def limited(route):
        attempts.append(route.request.post_data_json)
        route.fulfill(
            status=429,
            headers={"Retry-After": "5"},
            json={
                "code": code,
                "detail": "Synthetic AI limit. Please try again shortly.",
            },
        )

    page.route("**/qa/ask", limited)
    send(dialog, "Which requirements remain?")
    expect(page.locator("#ask-status")).to_contain_text("Synthetic AI limit")
    expect(page.locator("#ask-status")).to_contain_text("5 seconds")
    expect(
        dialog.get_by_role("button", name="Ask question", exact=True)
    ).to_be_enabled()
    assert len(attempts) == 1
    dialog.get_by_role("button", name="Ask question", exact=True).click()
    expect(page.locator("#ask-status")).to_contain_text("5 seconds")
    assert len(attempts) == 2


def test_incomplete_limit_response_keeps_save_frozen(page, app_server):
    group = open_editor(page, app_server)
    group.get_by_role("combobox", name="Checklist status", exact=True).select_option(
        "Completed"
    )
    page.route(
        "**/requirements/*/edits",
        lambda route: route.fulfill(
            status=429,
            content_type="application/json",
            body='{"code":"demo_storage_limit","detail":',
        ),
    )
    group.get_by_role("button", name="Save changes", exact=True).click()
    expect(page.locator("#checklist-status")).to_contain_text("could not be confirmed")
    expect(page.locator("#retry-history-edit")).to_be_enabled()
    assert (
        page.evaluate("sessionStorage.getItem('onboard-hq:pending-checklist-edit:v2')")
        is not None
    )


def test_capacity_login_explains_denial_without_creating_workspace(
    db_url, seeded_provider, tmp_path
):
    import psycopg
    from playwright.sync_api import sync_playwright

    from tests.demo_fixtures import fill_demos, retained_demos
    from tests.e2e.conftest import AppServer
    from tests.e2e.test_demo_challenge import WIDGET

    with psycopg.connect(db_url) as conn:
        fill_demos(conn, 50)
    server = AppServer(
        db_url,
        tmp_path / "demo-capacity-browser.log",
        demo_password="synthetic-browser-demo-password",
        challenge=True,
    )
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            page = browser.new_page()
            page.route(
                "https://challenges.cloudflare.com/turnstile/v0/api.js*",
                lambda route: route.fulfill(
                    status=200, content_type="text/javascript", body=WIDGET
                ),
            )
            page.goto(server.url + "/login")
            page.get_by_role("textbox", name="Username", exact=True).fill("demo")
            page.locator("#password").fill("synthetic-browser-demo-password")
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page.locator("#login-status")).to_contain_text(
                "The demo is at capacity"
            )
            expect(
                page.get_by_role("button", name="Retry verification", exact=True)
            ).to_be_visible()
            expect(page.locator("#password")).to_have_value("")
            assert retained_demos(db_url) == 50
            browser.close()
    finally:
        server.stop()
