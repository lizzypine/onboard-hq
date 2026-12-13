"""A simulated demo Manager cannot obtain shared-corpus administration."""

import asyncio
from uuid import uuid4

import pytest

from app import knowledge
from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.knowledge_models import DraftRequest, PublishRequest
from app.repository.catalog import CatalogRepository
from app.repository.knowledge import KnowledgeRepository
from tests.knowledge_fixtures import SyntheticEmbeddings
from tests.test_auth_sessions import no_baseline
from tests.test_knowledge import content


def test_demo_manager_cannot_read_drafts_or_publish_sources(db_url):
    from app.repository.auth_sessions import SessionRepository
    from app.repository.workspaces import permanent_access
    from app.rules.auth import AuthForbidden

    async def scenario():
        async with create_pool(db_url) as pool:
            await CatalogRepository(pool).ensure_version("Dentist", ["Hawaii dental license"], template_version=1)
            owner = KnowledgeRepository(pool, await permanent_access(pool))
            documents = await owner.list_documents()
            doc = next(d.id for d in documents if d.source_kind == "internal")
            draft = await knowledge.create_draft(owner, doc, DraftRequest(**content()), "manager")
            sessions = SessionRepository(pool, initializer=no_baseline)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access = await sessions.resolve(issued.token.get_secret_value())
            demo = KnowledgeRepository(pool, access)
            assert all(v.status != "draft" for d in await demo.list_documents() for v in d.versions)
            with pytest.raises(AuthForbidden):
                await knowledge.create_draft(demo, doc, DraftRequest(**content()), "manager")
            with pytest.raises(AuthForbidden):
                await demo.get_version(draft.version_id)
            with pytest.raises(AuthForbidden):
                await demo.original(draft.version_id)
    asyncio.run(scenario())


def test_demo_can_read_published_exact_original_without_admin_capability(db_url):
    from app.repository.auth_sessions import SessionRepository
    from app.repository.workspaces import permanent_access
    async def scenario():
        async with create_pool(db_url) as pool:
            await CatalogRepository(pool).ensure_version("Dentist", ["Hawaii dental license"], template_version=1)
            owner = KnowledgeRepository(pool, await permanent_access(pool))
            doc = next(d.id for d in await owner.list_documents() if d.source_kind == "internal")
            text = "Synthetic published policy with an exact retained original."
            draft = await knowledge.create_draft(owner, doc, DraftRequest(**content(text)), "manager")
            await knowledge.publish(owner, draft.version_id, PublishRequest(operation_id=uuid4(), expected_revision=1, confirmed_review=True), "manager", SyntheticEmbeddings())
            sessions = SessionRepository(pool, initializer=no_baseline)
            issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            demo = KnowledgeRepository(pool, await sessions.resolve(issued.token.get_secret_value()))
            assert (await demo.get_version(draft.version_id)).text == text
            assert (await demo.original(draft.version_id))[2] == text.encode()
    asyncio.run(scenario())
