"""Outbound TestModel work cannot finalize after its session is revoked."""

import asyncio
from uuid import uuid4

import pytest
from pydantic_ai.models.test import TestModel

from app.agent import build_agent
from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.models import SubmitUpdateRequest
from app.repository.auth_accounts import OwnerAccountRepository
from app.repository.auth_sessions import SessionRepository
from app.repository.providers import ProviderRepository
from app.repository.updates import UpdateRepository
from app.reviews import submit_update
from app.rules.auth import AuthenticationRequired, SessionChanged


@pytest.mark.parametrize("kind,action", [("demo", "logout"), ("permanent", "logout"), ("permanent", "reset"), ("demo", "expire"), ("permanent", "expire")])
def test_revocation_during_model_work_cannot_save_results(db_url, seeded_provider, kind, action):
    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()
        class PausedTestModel(TestModel):
            async def request(self, *args, **kwargs):
                started.set()
                await release.wait()
                return await super().request(*args, **kwargs)
        async with create_pool(db_url) as pool:
            await pool.resize(0, 1)
            sessions = SessionRepository(pool)
            candidate = VerifiedLogin(kind="demo")
            if kind == "permanent":
                owner = await OwnerAccountRepository(pool).create("owner", "hash")
                candidate = VerifiedLogin(kind="permanent", owner_account_id=owner.id, workspace_id=owner.workspace_id, credential_version=1)
            issued = await sessions.replace(candidate, None, "anonymous")
            access = await sessions.resolve(issued.token.get_secret_value())
            provider = (await ProviderRepository(pool, access).list_providers())[0]
            model = PausedTestModel(custom_output_args={"suggestions": [{"requirement": "Drug screening", "proposed_status": "Completed", "supporting_text": "Drug screening completed."}], "ambiguities": []})
            task = asyncio.create_task(submit_update(UpdateRepository(pool, access), SubmitUpdateRequest(provider_id=provider.id,
                request_id=uuid4(), update_text="Drug screening completed."), lambda: build_agent(model)))
            await asyncio.wait_for(started.wait(), 3)
            try:
                if action == "logout":
                    await asyncio.wait_for(sessions.logout(access), 3)
                elif action == "reset":
                    await asyncio.wait_for(OwnerAccountRepository(pool).reset_password("owner", "new-hash"), 3)
                else:
                    async with pool.connection() as conn:
                        await conn.execute("UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours',expires_at=clock_timestamp()-interval '1 hour' WHERE id=%s", (access.session_id,))
            finally:
                release.set()
            with pytest.raises((AuthenticationRequired, SessionChanged)):
                await asyncio.wait_for(task, 3)
            async with pool.connection() as conn:
                assert (await (await conn.execute("SELECT count(*) AS n FROM suggestions s JOIN providers p ON p.id=s.provider_id WHERE p.workspace_id=%s", (access.workspace_id,))).fetchone())["n"] == 0
                assert (await (await conn.execute("SELECT count(*) AS n FROM updates WHERE workspace_id=%s AND processing_state='completed'", (access.workspace_id,))).fetchone())["n"] == 0
    asyncio.run(scenario())
