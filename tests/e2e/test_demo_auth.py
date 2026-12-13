"""Real browser navigation and model requests through the shared demo gate."""

import base64

from playwright.sync_api import expect, sync_playwright

from tests.e2e.conftest import AppServer
from tests.e2e.test_login_sessions import sign_in


def test_browser_authentication_covers_page_assets_api_and_model(
    db_url, seeded_provider, tmp_path
):
    password = "synthetic-browser-demo-password"
    log = tmp_path / "demo-server.log"
    server = AppServer(db_url, log, demo_password=password)
    try:
        server.start()
        with sync_playwright() as engine:
            unauthenticated = engine.request.new_context()
            incorrect = engine.request.new_context(
                http_credentials={"username": "demo", "password": "wrong"}
            )
            browser = engine.chromium.launch()
            context = browser.new_context()
            try:
                denied = unauthenticated.get(server.url + "/providers")
                assert denied.status == 401
                assert incorrect.get(server.url + "/providers").status == 401
                assert unauthenticated.get(server.url + "/healthz").status == 200
                for path in ["/updates/analyze", "/qa/ask"]:
                    assert (
                        unauthenticated.post(server.url + path, data={}).status == 401
                    )
                page = context.new_page()
                sign_in(page, server.url)
                expect(
                    page.get_by_role("button", name="Analyze update")
                ).to_be_enabled()
                assert (
                    context.request.get(server.url + "/static/favicon.svg").status
                    == 200
                )
                info = context.request.get(server.url + "/auth/session").json()
                assert context.request.get(server.url + "/providers", headers={"X-Session-Context": info["context_id"]}).status == 200
                page.get_by_role("button", name="Ask AI", exact=True).click()
                dialog = page.get_by_role("dialog", name="Ask AI", exact=True)
                dialog.get_by_label("What would you like to know?").fill(
                    "What remains for onboarding?"
                )
                with page.expect_response(
                    lambda response: response.url.endswith("/qa/ask")
                ) as answer:
                    dialog.get_by_role("button", name="Ask question").click()
                assert answer.value.status == 200
                expect(dialog).to_contain_text("AI-generated answer")
                assert password not in page.content()
            finally:
                context.close()
                browser.close()
                incorrect.dispose()
                unauthenticated.dispose()
    finally:
        server.stop()
    assert password not in log.read_text()
    token = base64.b64encode(f"demo:{password}".encode()).decode()
    assert token not in log.read_text()
