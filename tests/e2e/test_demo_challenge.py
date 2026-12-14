"""Managed widget lifecycle uses mocked Cloudflare and synthetic credentials."""

from playwright.sync_api import expect, sync_playwright

from tests.e2e.conftest import AppServer

WIDGET = r"""
window.turnstile = {
 render: (node, options) => {
   window.challengeRenderCount = (window.challengeRenderCount || 0) + 1;
   window.challengeOptions = options;
   node.textContent = 'Synthetic demo verification';
   options.callback('synthetic-browser-' + crypto.randomUUID());
   return 'synthetic-widget';
 },
 remove: () => {},
 reset: () => window.challengeOptions.callback('synthetic-browser-' + crypto.randomUUID())
};
window.onDemoChallengeLoaded();
"""


def test_demo_widget_switch_expiry_retry_and_password_toggle(
    db_url, seeded_provider, tmp_path
):
    server = AppServer(
        db_url,
        tmp_path / "challenge-browser.log",
        demo_password="synthetic-browser-demo-password",
        challenge=True,
    )
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            page = browser.new_page()
            requested = []

            def widget(route):
                requested.append(route.request.url)
                route.fulfill(status=200, content_type="text/javascript", body=WIDGET)

            page.route("https://challenges.cloudflare.com/turnstile/v0/api.js*", widget)
            page.goto(server.url + "/login")
            username = page.get_by_role("textbox", name="Username", exact=True)
            username.fill("owner")
            expect(page.locator("#demo-challenge")).to_be_hidden()
            assert requested == []
            username.fill("demo")
            expect(page.locator("#demo-challenge")).to_be_visible()
            expect(
                page.get_by_role("button", name="Sign in", exact=True)
            ).to_be_enabled()
            page.locator("#password").fill("synthetic-browser-demo-password")
            assert page.evaluate("window.challengeRenderCount") == 1
            page.get_by_role("button", name="Show password", exact=True).click()
            expect(page.locator("#password")).to_have_attribute("type", "text")
            page.evaluate("window.challengeOptions['expired-callback']()")
            expect(
                page.get_by_role("button", name="Sign in", exact=True)
            ).to_be_disabled()
            page.get_by_role("button", name="Retry verification", exact=True).click()
            expect(
                page.get_by_role("button", name="Sign in", exact=True)
            ).to_be_enabled()
            username.fill("owner")
            expect(page.locator("#demo-challenge")).to_be_hidden()
            page.evaluate("window.challengeOptions.callback('synthetic-stale-token')")
            username.fill("demo")
            expect(
                page.get_by_role("button", name="Sign in", exact=True)
            ).to_be_enabled()
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(
                page.get_by_role("button", name="Analyze update", exact=True)
            ).to_be_enabled()
            stored = page.evaluate(
                "JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)])"
            )
            assert "synthetic-browser-" not in stored
            assert "synthetic-stale-token" not in stored
            assert "synthetic-browser-demo-password" not in stored
            browser.close()
    finally:
        server.stop()


def test_widget_outage_keeps_personal_form_usable_and_allows_explicit_retry(
    db_url, seeded_provider, tmp_path
):
    server = AppServer(
        db_url,
        tmp_path / "challenge-unavailable.log",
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
                lambda route: route.abort(),
            )
            page.goto(server.url + "/login")
            username = page.get_by_role("textbox", name="Username", exact=True)
            username.fill("demo")
            expect(page.locator("#challenge-status")).to_contain_text("unavailable")
            expect(
                page.get_by_role("button", name="Retry verification", exact=True)
            ).to_be_visible()
            username.fill("owner")
            expect(
                page.get_by_role("button", name="Sign in", exact=True)
            ).to_be_enabled()
            page.unroute("https://challenges.cloudflare.com/turnstile/v0/api.js*")
            page.route(
                "https://challenges.cloudflare.com/turnstile/v0/api.js*",
                lambda route: route.fulfill(
                    status=200, content_type="text/javascript", body=WIDGET
                ),
            )
            username.fill("demo")
            page.get_by_role("button", name="Retry verification", exact=True).click()
            expect(
                page.get_by_role("button", name="Sign in", exact=True)
            ).to_be_enabled()
            browser.close()
    finally:
        server.stop()


def test_failed_login_clears_token_and_password_until_explicit_verification_retry(
    db_url, seeded_provider, tmp_path
):
    server = AppServer(
        db_url,
        tmp_path / "challenge-failed-login.log",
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
            attempts = []
            page.on(
                "request",
                lambda request: (
                    attempts.append(request.post_data_json)
                    if request.method == "POST" and request.url.endswith("/auth/login")
                    else None
                ),
            )
            page.goto(server.url + "/login")
            page.get_by_role("textbox", name="Username", exact=True).fill("demo")
            page.locator("#password").fill("synthetic-wrong-password")
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page.locator("#login-status")).to_contain_text(
                "Authentication required"
            )
            expect(page.locator("#password")).to_have_value("")
            expect(
                page.get_by_role("button", name="Sign in", exact=True)
            ).to_be_disabled()
            page.get_by_role("button", name="Retry verification", exact=True).click()
            page.locator("#password").fill("synthetic-browser-demo-password")
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(
                page.get_by_role("button", name="Analyze update", exact=True)
            ).to_be_enabled()
            assert len(attempts) == 2
            assert attempts[0]["turnstile_token"] != attempts[1]["turnstile_token"]
            browser.close()
    finally:
        server.stop()


def test_stalled_widget_script_offers_explicit_retry(db_url, seeded_provider, tmp_path):
    server = AppServer(
        db_url,
        tmp_path / "challenge-stalled-script.log",
        demo_password="synthetic-browser-demo-password",
        challenge=True,
    )
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            page = browser.new_page()
            page.clock.install()
            pending = []
            page.route(
                "https://challenges.cloudflare.com/turnstile/v0/api.js*",
                lambda route: pending.append(route),
            )
            page.goto(server.url + "/login")
            page.get_by_role("textbox", name="Username", exact=True).fill("demo")
            page.clock.fast_forward(10001)
            expect(page.locator("#challenge-status")).to_contain_text("unavailable")
            expect(
                page.get_by_role("button", name="Retry verification", exact=True)
            ).to_be_visible()
            page.get_by_role("textbox", name="Username", exact=True).fill("owner")
            expect(
                page.get_by_role("button", name="Sign in", exact=True)
            ).to_be_enabled()
            browser.close()
    finally:
        server.stop()
