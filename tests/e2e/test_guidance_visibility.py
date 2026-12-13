"""Published guidance stays readable without exposing source administration."""

import asyncio
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from app import knowledge
from app.database import create_pool
from app.knowledge_models import DraftRequest, PublishRequest, WithdrawRequest
from app.repository.knowledge import KnowledgeRepository
from app.repository.workspaces import permanent_access
from tests.e2e.test_login_sessions import sign_in
from tests.fixtures.current_database import run_async
from tests.knowledge_fixtures import SyntheticEmbeddings
from tests.test_knowledge import content
from tests.test_login_http import create_owner

PUBLISHED = 'Synthetic published guidance. <img src=x onerror="window.injected=true">'
PRIVATE_DRAFT = "Unpublished synthetic owner-only instructions."


@pytest.fixture
def source_versions(db_url, seeded_provider):
    create_owner(db_url)

    async def seed():
        async with create_pool(db_url) as pool:
            repo = KnowledgeRepository(pool, await permanent_access(pool))
            doc = next(d.id for d in await repo.list_documents() if d.source_kind == "internal")
            published = await knowledge.create_draft(repo, doc, DraftRequest(**content(PUBLISHED)), "manager")
            await knowledge.publish(repo, published.version_id, PublishRequest(
                operation_id=uuid4(), expected_revision=1, confirmed_review=True,
            ), "manager", SyntheticEmbeddings())
            draft = await knowledge.create_draft(repo, doc, DraftRequest(**content(PRIVATE_DRAFT)), "manager")
            return published.version_id, draft.version_id

    return asyncio.run(seed())


@pytest.fixture
def guidance_page(source_versions, protected_page):
    return protected_page


def open_published(page):
    section = page.get_by_role("region", name="Manage licensing guidance")
    expect(section).to_be_visible()
    section.locator("summary").first.click()
    expect(section.locator("#source-view-mode")).to_be_visible()
    expect(section.get_by_role("button", name="Review draft")).to_have_count(0)
    expect(section.get_by_role("button", name="Create internal draft")).to_have_count(0)
    section.get_by_role("button", name="View published version", exact=True).click()
    dialog = page.get_by_role("dialog", name="Review licensing source", exact=True)
    expect(dialog).to_contain_text(PUBLISHED)
    expect(dialog.locator("input,textarea,select,form")).to_have_count(0)
    expect(dialog.get_by_role("button", name="Withdraw version")).to_have_count(0)
    expect(dialog.locator("img")).to_have_count(0)
    assert PRIVATE_DRAFT not in page.content()
    return dialog


@pytest.mark.parametrize("role", ["manager", "proposer"])
def test_demo_reads_published_original_in_both_roles_after_reload(guidance_page, source_versions, role):
    page, server = guidance_page
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    sign_in(page, server.url)
    page.get_by_label("Simulated role", exact=True).select_option(role)
    expect(page.locator("#source-view-mode")).to_have_text("Read-only in demo mode.")
    dialog = open_published(page)
    with page.expect_download() as downloaded:
        dialog.get_by_role("link", name="Download original", exact=True).click()
    assert downloaded.value.path().read_text() == PUBLISHED
    page.reload()
    expect(page.get_by_role("button", name="Analyze update", exact=True)).to_be_enabled()
    open_published(page)
    assert not any("/review-options" in url or "/operations/" in url or f"/versions/{source_versions[1]}" in url for url in requests)


def test_owner_nonmanager_reads_published_and_manager_keeps_drafts(guidance_page):
    page, server = guidance_page
    sign_in(page, server.url, "personal", "synthetic personal password")
    section = page.get_by_role("region", name="Manage licensing guidance")
    section.locator("summary").first.click()
    section.get_by_role("button", name="Review draft", exact=True).click()
    dialog = page.get_by_role("dialog", name="Review licensing source", exact=True)
    expect(dialog.get_by_label("Internal instructions", exact=True)).to_have_value(PRIVATE_DRAFT)
    expect(dialog.get_by_role("button", name="Publish reviewed version")).to_be_visible()
    dialog.get_by_role("button", name="Close source review").click()
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.get_by_label("Simulated role", exact=True).select_option("proposer")
    expect(page.locator("#source-view-mode")).to_have_text("Read-only in Non-manager mode.")
    open_published(page)
    assert not any("/review-options" in url or "/operations/" in url for url in requests)


def test_delayed_draft_cannot_reappear_after_role_change(guidance_page, source_versions):
    page, server = guidance_page
    sign_in(page, server.url, "personal", "synthetic personal password")
    section = page.get_by_role("region", name="Manage licensing guidance")
    section.locator("summary").first.click()
    held = []
    page.route(f"**/knowledge/versions/{source_versions[1]}", lambda route: held.append(route))
    section.get_by_role("button", name="Review draft", exact=True).click()
    expect(page.locator("#source-editor-status")).to_have_text("Loading saved source…")
    # Exercise the accepted-role boundary while the old native dialog is open.
    page.locator("#demo-role").evaluate("node => { node.value='proposer'; node.dispatchEvent(new Event('change')); }")
    expect(page.locator("#source-dialog")).not_to_have_attribute("open", "")
    for route in held:
        route.continue_()
    page.unroute(f"**/knowledge/versions/{source_versions[1]}")
    expect(page.locator("#source-view-mode")).to_have_text("Read-only in Non-manager mode.")
    open_published(page)
    assert PRIVATE_DRAFT not in page.content()


@pytest.mark.parametrize("change", ["supersede", "withdraw"])
def test_reader_refreshes_guidance_retired_after_catalog_load(guidance_page, source_versions, change):
    page, server = guidance_page
    sign_in(page, server.url)
    section = page.get_by_role("region", name="Manage licensing guidance")
    section.locator("summary").first.click()
    old_entry = section.get_by_role("button", name="View published version", exact=True)
    expect(old_entry).to_have_count(1)

    async def change_publication():
        async with create_pool(server.database_url) as pool:
            repo = KnowledgeRepository(pool, await permanent_access(pool))
            if change == "supersede":
                await knowledge.publish(repo, source_versions[1], PublishRequest(
                    operation_id=uuid4(), expected_revision=1, confirmed_review=True,
                ), "manager", SyntheticEmbeddings())
            else:
                version = await repo.get_version(source_versions[0])
                await knowledge.withdraw(repo, version.id, WithdrawRequest(
                    operation_id=uuid4(), expected_revision=version.draft_revision,
                ), "manager")

    run_async(change_publication)
    old_entry.click()
    expect(page.locator("#source-dialog")).not_to_have_attribute("open", "")
    expect(section.locator("#source-catalog-status")).to_contain_text("no longer published")
    if change == "supersede":
        new_entry = section.get_by_role("button", name="View published version", exact=True)
        expect(new_entry).to_have_attribute("data-source-version", str(source_versions[1]))
        expect(new_entry).to_be_focused()
        new_entry.click()
        dialog = page.get_by_role("dialog", name="Review licensing source", exact=True)
        expect(dialog).to_contain_text(PRIVATE_DRAFT)
        expect(dialog.locator("input,textarea,select,form")).to_have_count(0)
    else:
        expect(section.get_by_role("button", name="View published version", exact=True)).to_have_count(0)
        expect(section.get_by_text("No published licensing guidance is available yet.")).to_be_visible()
        expect(section.locator("summary").first).to_be_focused()
