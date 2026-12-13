"""Request-local progress reads and publication cannot cross the session fence."""

import asyncio
from datetime import date
from uuid import uuid4

import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.qa_models import AnswerDraft, AskRequest
from app.repository import RecordNotFound
from app.repository.auth_sessions import SessionRepository
from app.repository.providers import ProviderRepository
from app.repository.qa import QARepository
from app.rules.auth import AuthenticationRequired, SessionChanged


def test_qa_capture_rejects_foreign_provider_before_evidence_load(db_url, seeded_provider):
    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(issued.token.get_secret_value())
            request = AskRequest(request_id=uuid4(), provider_id=seeded_provider.id, question="What remains?", mode="unified")
            with pytest.raises(RecordNotFound):
                await QARepository(pool, access).capture(request, date(2026, 12, 12))
    asyncio.run(scenario())


def test_checked_answer_sink_cannot_publish_after_logout(db_url, seeded_provider):
    from app.auth_stream import scoped_sink
    async def scenario():
        async with create_pool(db_url) as pool:
            sessions = SessionRepository(pool)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(issued.token.get_secret_value())
            provider = (await ProviderRepository(pool, access).list_providers())[0]
            repo = QARepository(pool, access)
            capture = await repo.capture(AskRequest(request_id=uuid4(), provider_id=provider.id, question="What remains?", mode="unified"), date(2026, 12, 12))
            answer = await repo.finalize(capture, AnswerDraft(outcome="cannot_answer", explanation="Synthetic abstention."), None, date(2026, 12, 12))
            published = []
            async def publish(value):
                published.append(value)
            sink = scoped_sink(repo, publish)
            await sessions.logout(access)
            with pytest.raises((AuthenticationRequired, SessionChanged)):
                await sink(answer)
            assert published == []
    asyncio.run(scenario())
