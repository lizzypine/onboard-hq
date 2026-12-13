"""Protected browser workflows preserve owner progress and discard demo additions."""

import psycopg
from playwright.sync_api import expect, sync_playwright

from tests.e2e.conftest import AppServer
from tests.e2e.requirement_ui import close_requirement
from tests.e2e.test_checklist_edits import editor, row, save_editor
from tests.e2e.test_login_sessions import sign_in
from tests.e2e.test_provider_creation import fill_form, save_form
from tests.test_login_http import create_owner


def add_in_browser(page, server, name):
    page.get_by_role("button", name="Add provider", exact=True).click()
    form = page.locator("#provider-form")
    fill_form(form, name=name)
    return save_form(page, server, form)


def test_owner_records_survive_logout_and_demo_changes_never_enter_owner_workspace(db_url, seeded_provider, tmp_path):
    create_owner(db_url)
    server = AppServer(db_url, tmp_path / "owner-browser.log", demo_password="synthetic-browser-demo-password")
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            owner, other, demo = browser.new_context(), browser.new_context(), browser.new_context(viewport={"width": 390, "height": 844})
            try:
                page, second, visitor = owner.new_page(), other.new_page(), demo.new_page()
                sign_in(page, server.url, "personal", "synthetic personal password")
                expect(page.locator("#demo-session-banner")).to_be_hidden()
                row(page).get_by_role("button", name="Drug screening", exact=True).click()
                group = editor(page)
                group.get_by_role("combobox", name="Checklist status", exact=True).select_option("Completed")
                save_editor(page, group)
                close_requirement(page)
                created = add_in_browser(page, server, "Dr. Owner Synthetic")
                sign_in(second, server.url, "personal", "synthetic personal password")
                expect(second.get_by_label("Provider", exact=True)).to_contain_text("Dr. Owner Synthetic")
                page.get_by_role("button", name="Log out", exact=True).click()
                expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
                assert other.request.get(server.url + "/auth/session").status == 200
                sign_in(page, server.url, "personal", "synthetic personal password")
                page.get_by_label("Provider", exact=True).select_option(str(seeded_provider.id))
                expect(row(page)).to_contain_text("Completed")
                sign_in(visitor, server.url)
                expect(visitor.locator("#demo-session-banner")).to_be_visible()
                expect(row(visitor)).to_contain_text("Scheduled")
                temporary = add_in_browser(visitor, server, "Dr. Temporary Synthetic")
                visitor.get_by_role("button", name="Log out", exact=True).click()
                expect(visitor.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
                with psycopg.connect(db_url) as conn:
                    assert conn.execute("SELECT id FROM providers WHERE id=%s", (temporary["id"],)).fetchone() is None
                    assert conn.execute("SELECT id FROM providers WHERE id=%s", (created["id"],)).fetchone() == (created["id"],)
            finally:
                owner.close()
                other.close()
                demo.close()
                browser.close()
    finally:
        server.stop()
