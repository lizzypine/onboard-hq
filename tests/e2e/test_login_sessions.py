"""Real browser sessions use independent demo workspaces and a clear banner."""

from playwright.sync_api import expect, sync_playwright

from tests.e2e.conftest import AppServer


def sign_in(page, url, username="demo", password="synthetic-browser-demo-password"):
    page.goto(url + "/login")
    page.get_by_label("Username", exact=True).fill(username)
    page.get_by_label("Password", exact=True).fill(password)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.get_by_role("button", name="Analyze update", exact=True)).to_be_enabled()


def test_independent_demo_browsers_banner_role_reload_and_logout(db_url, seeded_provider, tmp_path):
    server = AppServer(db_url, tmp_path / "protected-browser.log", demo_password="synthetic-browser-demo-password")
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            a, b = browser.new_context(), browser.new_context()
            try:
                pa, pb = a.new_page(), b.new_page()
                sign_in(pa, server.url)
                sign_in(pb, server.url)
                banner = "You are in demo mode. Logging out will remove any changes made during this session."
                expect(pa.get_by_text(banner, exact=True)).to_be_visible()
                pa.get_by_label("Simulated role").select_option("proposer")
                expect(pa.get_by_text(banner, exact=True)).to_be_visible()
                pa.reload()
                expect(pa.get_by_role("button", name="Analyze update", exact=True)).to_be_enabled()
                expect(pa.get_by_text(banner, exact=True)).to_be_visible()
                info_a = a.request.get(server.url + "/auth/session").json()
                info_b = b.request.get(server.url + "/auth/session").json()
                assert info_a["workspace_id"] != info_b["workspace_id"]
                pa.get_by_role("button", name="Log out", exact=True).click()
                expect(pa.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
                assert b.request.get(server.url + "/auth/session").status == 200
                sign_in(pa, server.url)
                assert a.request.get(server.url + "/auth/session").json()["workspace_id"] != info_a["workspace_id"]
            finally:
                a.close()
                b.close()
                browser.close()
    finally:
        server.stop()


def test_unconfirmed_logout_discards_recovery_and_blocks_late_draft_writes(db_url, seeded_provider, tmp_path):
    server = AppServer(db_url, tmp_path / "logout-recovery.log", demo_password="synthetic-browser-demo-password")
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            page = browser.new_page()
            try:
                sign_in(page, server.url)
                page.evaluate("""async () => {
                    sessionStorage.setItem('unrelated-app-key', 'keep');
                    const {recoveryStorage} = await import('/static/session-storage.js');
                    recoveryStorage().setItem('onboard-hq:pending-comment:v1', JSON.stringify({synthetic: 'draft'}));
                }""")
                page.route("**/auth/logout", lambda route: route.abort())
                page.get_by_role("button", name="Log out", exact=True).click()
                expect(page.get_by_role("button", name="Try logout again", exact=True)).to_be_visible()
                result = page.evaluate("""async () => {
                    const {recoveryStorage} = await import('/static/session-storage.js');
                    try { recoveryStorage().setItem('onboard-hq:pending-comment:v1', JSON.stringify({synthetic: 'late'})); } catch {}
                    return [sessionStorage.getItem('onboard-hq:pending-comment:v1'), sessionStorage.getItem('unrelated-app-key')];
                }""")
                assert result == [None, "keep"]
                page.unroute("**/auth/logout")
                page.get_by_role("button", name="Try logout again", exact=True).click()
                expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
            finally:
                browser.close()
    finally:
        server.stop()
