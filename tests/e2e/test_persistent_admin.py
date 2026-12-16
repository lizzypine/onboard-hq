"""Shared permanent records survive account logout and application restart."""

import asyncio

import psycopg
from playwright.sync_api import expect, sync_playwright

from app.database import create_pool
from tests.e2e.conftest import AppServer
from tests.e2e.requirement_ui import close_requirement
from tests.e2e.test_checklist_edits import (
    editor,
    history,
    open_history,
    row,
    save_editor,
)
from tests.e2e.test_login_sessions import sign_in
from tests.e2e.test_owner_account import add_in_browser
from tests.persistent_admin_fixtures import (
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
    PRIMARY_PASSWORD,
    PRIMARY_USERNAME,
    create_shared_admins,
)


def assert_admin(page, server):
    expect(page.locator("#demo-session-banner")).to_be_hidden()
    expect(page.get_by_role("button", name="Add provider", exact=True)).to_be_visible()
    info = page.request.get(server.url + "/auth/session").json()
    assert info["kind"] == "permanent" and info["can_manage_sources"]
    assert page.request.get(server.url + "/knowledge/review-options", headers={
        "X-Session-Context": info["context_id"], "X-Demo-Role": "manager",
    }).status == 200
    return info


def test_shared_admin_edits_survive_logout_and_restart_for_both_accounts(db_url, seeded_provider, tmp_path):
    async def seed():
        async with create_pool(db_url) as pool:
            await create_shared_admins(pool)
    asyncio.run(seed())
    server = AppServer(db_url, tmp_path / "persistent-admin.log", demo_password="synthetic-browser-demo-password")
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            primary, admin, demo = [browser.new_context() for _ in range(3)]
            try:
                owner_page, admin_page, visitor = primary.new_page(), admin.new_page(), demo.new_page()
                sign_in(owner_page, server.url, PRIMARY_USERNAME, PRIMARY_PASSWORD)
                owner_info = assert_admin(owner_page, server)
                sign_in(admin_page, server.url, ADMIN_USERNAME, ADMIN_PASSWORD)
                admin_info = assert_admin(admin_page, server)
                assert owner_info["workspace_id"] == admin_info["workspace_id"]
                assert owner_info["context_id"] != admin_info["context_id"]

                row(admin_page).get_by_role("button", name="Drug screening", exact=True).click()
                group = editor(admin_page)
                group.get_by_role("combobox", name="Checklist status", exact=True).select_option("Completed")
                save_editor(admin_page, group)
                close_requirement(admin_page)
                created = add_in_browser(admin_page, server, "Dr. Shared Persistent")
                admin_page.get_by_role("button", name="Log out", exact=True).click()
                expect(admin_page.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()

                owner_page.reload()
                expect(owner_page.get_by_label("Provider", exact=True)).to_contain_text("Dr. Shared Persistent")
                owner_page.get_by_label("Provider", exact=True).select_option(str(seeded_provider.id))
                expect(row(owner_page)).to_contain_text("Completed")
                open_history(owner_page)
                expect(history(owner_page)).to_contain_text("Scheduled → Completed")
                close_requirement(owner_page)
                owner_page.get_by_role("button", name="Log out", exact=True).click()
                expect(owner_page.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()

                server.restart()
                sign_in(admin_page, server.url, ADMIN_USERNAME, ADMIN_PASSWORD)
                assert_admin(admin_page, server)
                expect(admin_page.get_by_label("Provider", exact=True)).to_contain_text("Dr. Shared Persistent")
                admin_page.get_by_label("Provider", exact=True).select_option(str(seeded_provider.id))
                expect(row(admin_page)).to_contain_text("Completed")
                open_history(admin_page)
                expect(history(admin_page)).to_contain_text("Manager checklist edit")
                close_requirement(admin_page)

                sign_in(visitor, server.url)
                expect(visitor.locator("#demo-session-banner")).to_be_visible()
                expect(visitor.get_by_label("Provider", exact=True)).not_to_contain_text("Dr. Shared Persistent")
                demo_info = demo.request.get(server.url + "/auth/session").json()
                assert demo_info["workspace_id"] != owner_info["workspace_id"]
                assert demo.request.get(server.url + f"/providers/{created['id']}", headers={
                    "X-Session-Context": demo_info["context_id"],
                }).status == 404
                temporary = add_in_browser(visitor, server, "Dr. Temporary Visitor")
                visitor.get_by_role("button", name="Log out", exact=True).click()
                expect(visitor.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
                with psycopg.connect(db_url) as conn:
                    assert conn.execute("SELECT id FROM providers WHERE id=%s", (temporary["id"],)).fetchone() is None
                    assert conn.execute("SELECT id FROM providers WHERE id=%s", (created["id"],)).fetchone() == (created["id"],)
            finally:
                primary.close()
                admin.close()
                demo.close()
                browser.close()
    finally:
        server.stop()
