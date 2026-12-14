"""Independent visitors use the real protected app with mocked bot/model boundaries."""

import psycopg
from playwright.sync_api import expect, sync_playwright

from app.database import create_pool
from app.repository.demo_control import set_demo_enabled
from tests.e2e.conftest import AppServer
from tests.e2e.knowledge_data import create_source, publish_source
from tests.e2e.test_ask_ai import open_ask, send
from tests.e2e.test_demo_challenge import WIDGET
from tests.fixtures.current_database import run_async
from tests.test_login_http import create_owner


def log_in(page, server, username="demo", password="synthetic-browser-demo-password"):
    page.route(
        "https://challenges.cloudflare.com/turnstile/v0/api.js*",
        lambda route: route.fulfill(
            status=200, content_type="text/javascript", body=WIDGET
        ),
    )
    page.goto(server.url + "/login")
    page.get_by_role("textbox", name="Username", exact=True).fill(username)
    page.locator("#password").fill(password)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(
        page.get_by_role("button", name="Analyze update", exact=True)
    ).to_be_enabled()
    return page.request.get(server.url + "/auth/session").json()


def read_provider(page, server, info):
    headers = {"X-Session-Context": info["context_id"]}
    provider = page.request.get(server.url + "/providers", headers=headers).json()[0]
    return page.request.get(
        server.url + f"/providers/{provider['id']}", headers=headers
    ).json()


def test_two_visitors_review_after_exhaustion_and_revoke_without_affecting_owner(
    db_url, seeded_provider, tmp_path
):
    create_owner(db_url)
    server = AppServer(
        db_url,
        tmp_path / "public-demo-integration.log",
        demo_password="synthetic-browser-demo-password",
        challenge=True,
    )
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            contexts = [browser.new_context() for _ in range(3)]
            first, second, owner = [context.new_page() for context in contexts]
            first_info = log_in(first, server)
            second_info = log_in(second, server)
            owner_info = log_in(
                owner, server, "personal", "synthetic personal password"
            )
            assert (
                len(
                    {
                        item["workspace_id"]
                        for item in [first_info, second_info, owner_info]
                    }
                )
                == 3
            )
            initial_first = read_provider(first, server, first_info)
            initial_second = read_provider(second, server, second_info)
            permanent = read_provider(owner, server, owner_info)
            assert permanent["id"] == seeded_provider.id
            assert initial_first["id"] != initial_second["id"]
            first.get_by_label("Original update", exact=True).fill(
                "Drug screening completed."
            )
            first.get_by_role("button", name="Analyze update", exact=True).click()
            expect(
                first.get_by_role("article", name="Drug screening", exact=True)
            ).to_be_visible()
            with psycopg.connect(db_url) as conn:
                conn.execute(
                    "UPDATE demo_usage SET ai_submissions=20 WHERE workspace_id=%s",
                    (first_info["workspace_id"],),
                )
            first.get_by_role("button", name="Ask AI", exact=True).click()
            dialog = first.get_by_role("dialog", name="Ask AI", exact=True)
            send(dialog, "What remains in onboarding?")
            expect(first.locator("#ask-status")).to_have_text(
                "This demo session has used its 20 AI requests. You can still view and review saved work."
            )
            expect(first.locator("#ask-question")).to_have_value(
                "What remains in onboarding?"
            )
            dialog.get_by_role("button", name="Close Ask AI", exact=True).click()
            first.get_by_role("button", name="Approve", exact=True).click()
            first_row = first.locator("#requirements > .requirement-row").filter(
                has_text="Drug screening"
            )
            expect(first_row).to_contain_text("Completed")
            assert read_provider(second, server, second_info) == initial_second
            assert read_provider(owner, server, owner_info) == permanent
            second.get_by_role("button", name="Ask AI", exact=True).click()
            second_dialog = second.get_by_role("dialog", name="Ask AI", exact=True)
            send(second_dialog, "What remains in onboarding?")
            expect(
                second_dialog.get_by_text("AI-generated answer", exact=True)
            ).to_be_visible()
            second_dialog.get_by_role("button", name="Close Ask AI", exact=True).click()
            second.get_by_role("button", name="Ask AI", exact=True).click()
            expect(second.locator("#ask-question")).to_have_value("")
            stored = second.evaluate(
                "JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)])"
            )
            assert "What remains in onboarding?" not in stored

            async def disable():
                async with create_pool(db_url) as pool:
                    await set_demo_enabled(pool, enabled=False)

            run_async(disable)
            first.get_by_role("button", name="Refresh data", exact=True).click()
            expect(
                first.get_by_role("heading", name="Sign in", exact=True)
            ).to_be_visible()
            assert second.request.get(server.url + "/auth/session").status == 401
            owner.get_by_role("button", name="Refresh data", exact=True).click()
            expect(
                owner.get_by_role("button", name="Analyze update", exact=True)
            ).to_be_enabled()
            assert read_provider(owner, server, owner_info) == permanent
            browser.close()
    finally:
        server.stop()


def test_unavailable_answer_copy_invites_manual_retry_without_automatic_replay(
    page, app_server
):
    publish_source(page, app_server, create_source(page, app_server))
    page.clock.install()
    dialog = open_ask(page, app_server)
    requests = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith("/qa/ask")
            else None
        ),
    )
    send(dialog, "Is renewal temporarily unavailable?")
    expect(
        dialog.get_by_text(
            "Ask AI is temporarily unavailable. Please try again in a minute.",
            exact=True,
        )
    ).to_be_visible()
    expect(
        dialog.get_by_role("button", name="Ask question", exact=True)
    ).to_be_enabled()
    expect(dialog.get_by_label("What would you like to know?")).to_have_value(
        "Is renewal temporarily unavailable?"
    )
    page.clock.fast_forward(60001)
    assert len(requests) == 1
