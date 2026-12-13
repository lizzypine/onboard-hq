"""Expiry removes only temporary data and owner session credentials."""

import asyncio
from uuid import uuid4

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.models import SubmitUpdateRequest
from app.repository.auth_accounts import OwnerAccountRepository
from app.repository.auth_sessions import SessionRepository
from app.repository.providers import ProviderRepository
from app.repository.status_choices import StatusChoiceRepository
from app.repository.updates import UpdateRepository
from app.status_choice_models import StatusChoiceRequest


def test_cleanup_expired_demo_and_owner_session_keeps_permanent_data(db_url, seeded_provider):
    from app.session_cleanup import cleanup_expired

    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool)
            expired = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            live = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(expired.token.get_secret_value())
            provider = (await ProviderRepository(pool, access).list_providers())[0]
            await UpdateRepository(pool, access).claim(SubmitUpdateRequest(provider_id=provider.id, request_id=uuid4(), update_text="Temporary synthetic update"))
            await StatusChoiceRepository(pool, access).add(StatusChoiceRequest(operation_id=uuid4(), scope="global", label="Temporary review"), "manager")
            owner = await OwnerAccountRepository(pool).create("owner", "hash")
            personal = await sessions.replace(VerifiedLogin(kind="permanent", owner_account_id=owner.id,
                workspace_id=owner.workspace_id, credential_version=1), None, "anonymous")
            async with pool.connection() as conn:
                await conn.execute("INSERT INTO requirement_definitions(name,workspace_id) VALUES ('Private temporary name',%s)", (access.workspace_id,))
                await conn.execute("UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours',expires_at=clock_timestamp()-interval '1 hour' WHERE context_id=ANY(%s)", ([expired.info.context_id, personal.info.context_id],))
            result = await cleanup_expired(pool)
            assert result.demo_workspaces == 1 and result.owner_sessions == 1
            assert (await sessions.resolve(live.token.get_secret_value())).workspace_id == live.info.workspace_id
            async with pool.connection() as conn:
                for table in ("providers", "updates", "status_choices", "requirement_definitions"):
                    assert (await (await conn.execute(f"SELECT count(*) AS n FROM {table} WHERE workspace_id=%s", (access.workspace_id,))).fetchone())["n"] == 0
                assert await (await conn.execute("SELECT id FROM providers WHERE id=%s", (seeded_provider.id,))).fetchone()
                assert await (await conn.execute("SELECT id FROM owner_accounts WHERE id=%s", (owner.id,))).fetchone()
    asyncio.run(scenario())


def test_cleanup_preserves_guards_with_legacy_captured_global_vocabulary(db_url, seeded_provider):
    from app.checklist_models import ChecklistEditRequest
    from app.repository.checklist import ChecklistRepository
    from app.repository.qa_progress import capture_progress
    from app.repository.workspaces import scoped_connection
    from app.session_cleanup import cleanup_expired
    from tests.test_qa_progress import AS_OF, new_run
    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(issued.token.get_secret_value())
            repo = ProviderRepository(pool, access)
            provider = await repo.get_provider((await repo.list_providers())[0].id)
            item = next(r for r in provider.requirements if r.name == "Drug screening")
            choice = await StatusChoiceRepository(pool, access).add(StatusChoiceRequest(operation_id=uuid4(), scope="global", label="Temporary captured progress"), "manager")
            await ChecklistRepository(pool, access).edit(provider.id, item.id, ChecklistEditRequest(operation_id=uuid4(), expected_version=0, status=choice.label, scheduled_date=None, deadline=None))
            provider = await repo.get_provider(provider.id)
            async with scoped_connection(pool, access) as conn:
                run = await new_run(conn, provider)
                await capture_progress(conn, run, provider, AS_OF)
            async with pool.connection() as conn:
                await conn.execute("UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours',expires_at=clock_timestamp()-interval '1 hour'")
            assert (await cleanup_expired(pool)).demo_workspaces == 1
            async with pool.connection() as conn:
                assert (await (await conn.execute("SELECT count(*) AS n FROM qa_runs WHERE id=%s", (run,))).fetchone())["n"] == 0
                assert (await (await conn.execute("SELECT count(*) AS n FROM status_choices WHERE id=%s", (choice.id,))).fetchone())["n"] == 0
    asyncio.run(scenario())
