"""A browser view never adopts a replacement cookie for its pending writes."""

from playwright.sync_api import expect, sync_playwright

from tests.e2e.conftest import AppServer
from tests.e2e.test_login_sessions import sign_in


def test_two_tabs_logout_and_cached_view_cannot_reuse_replacement_session(db_url, seeded_provider, tmp_path):
    server = AppServer(db_url, tmp_path / "stale-session.log", demo_password="synthetic-browser-demo-password")
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            context = browser.new_context()
            try:
                first, second = context.new_page(), context.new_page()
                sign_in(first, server.url)
                second.goto(server.url)
                expect(second.get_by_role("button", name="Analyze update", exact=True)).to_be_enabled()
                old = context.request.get(server.url + "/auth/session").json()
                second.evaluate("""async () => {
                    const {recoveryStorage} = await import('/static/session-storage.js');
                    recoveryStorage().setItem('onboard-hq:pending-comment:v1', '{"synthetic":"old"}');
                }""")
                first.get_by_role("button", name="Log out", exact=True).click()
                expect(first.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
                second.bring_to_front()
                expect(second.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
                assert second.evaluate("sessionStorage.getItem('onboard-hq:pending-comment:v1')") is None
                sign_in(first, server.url)
                current = context.request.get(server.url + "/auth/session").json()
                assert current["context_id"] != old["context_id"]
                result = context.request.post(server.url + "/providers", data={}, headers={
                    "Origin": server.url, "Content-Type": "application/json", "X-Onboard-Request": "1", "X-Session-Context": old["context_id"]})
                assert result.status == 409 and result.json()["code"] == "session_changed"
                first.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))")
                expect(first.get_by_role("button", name="Analyze update", exact=True)).to_be_enabled()
                assert context.request.get(server.url + "/auth/session").json()["context_id"] == current["context_id"]
            finally:
                context.close()
                browser.close()
    finally:
        server.stop()


def test_unbound_recovery_is_cleared_and_unavailable_browser_storage_is_supported(db_url, seeded_provider, tmp_path):
    server = AppServer(db_url, tmp_path / "storage-unavailable.log", demo_password="synthetic-browser-demo-password")
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            page = browser.new_page()
            try:
                page.goto(server.url + "/login")
                page.evaluate("""() => {
                    sessionStorage.setItem('onboard-hq:pending-comment:v1', '{"synthetic":"unbound"}');
                    sessionStorage.setItem('unrelated-app-key', 'keep');
                }""")
                sign_in(page, server.url)
                assert page.evaluate("[sessionStorage.getItem('onboard-hq:pending-comment:v1'),sessionStorage.getItem('unrelated-app-key')]") == [None, "keep"]
                page.add_init_script("""Object.defineProperty(window, 'sessionStorage', {get(){throw new DOMException('Denied','SecurityError')}});
                    window.BroadcastChannel = class { constructor(){throw new DOMException('Denied','SecurityError')} };""")
                page.reload()
                expect(page.get_by_role("button", name="Analyze update", exact=True)).to_be_enabled()
                page.get_by_role("button", name="Log out", exact=True).click()
                expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
            finally:
                browser.close()
    finally:
        server.stop()
