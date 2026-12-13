"""Saved update and immutable receipt reads are scoped before comparison."""

import asyncio
from uuid import uuid4

import pytest

from app.auth_models import VerifiedLogin
from app.checklist_models import ChecklistEditRequest
from app.comment_models import CommentRequest
from app.database import create_pool
from app.models import (
    AnalyzeUpdateResponse,
    ReviewRequest,
    SubmitUpdateRequest,
    SuggestedChange,
)
from app.repository import RecordNotFound
from app.repository.catalog import CatalogRepository
from app.repository.checklist import ChecklistRepository
from app.repository.comments import CommentRepository
from app.repository.providers import ProviderRepository
from app.repository.reviews import ReviewRepository
from app.repository.updates import UpdateRepository
from db.seed import INITIAL_STATUSES


def test_updates_and_receipts_reject_foreign_ids_but_allow_same_uuid(db_url):
    from app.repository.auth_sessions import SessionRepository

    async def scenario():
        async with create_pool(db_url) as pool:
            await CatalogRepository(pool).ensure_version(
                "Dentist", list(INITIAL_STATUSES), template_version=1
            )
            sessions = SessionRepository(pool)
            issued_a = await sessions.replace(
                VerifiedLogin(kind="demo"), None, "anonymous"
            )
            issued_b = await sessions.replace(
                VerifiedLogin(kind="demo"), None, "anonymous"
            )
            a, b = (
                await sessions.resolve(issued_a.token.get_secret_value()),
                await sessions.resolve(issued_b.token.get_secret_value()),
            )
            pa = (await ProviderRepository(pool, a).list_providers())[0]
            pb = (await ProviderRepository(pool, b).list_providers())[0]
            repo_a, repo_b = UpdateRepository(pool, a), UpdateRepository(pool, b)
            key = uuid4()
            saved_a = await repo_a.claim(
                SubmitUpdateRequest(
                    provider_id=pa.id, request_id=key, update_text="Synthetic A"
                )
            )
            with pytest.raises(RecordNotFound):
                await repo_b.get(saved_a.update.id)
            with pytest.raises(RecordNotFound):
                await repo_b.claim(
                    SubmitUpdateRequest(
                        provider_id=pa.id, request_id=key, update_text="Synthetic A"
                    )
                )
            saved_b = await repo_b.claim(
                SubmitUpdateRequest(
                    provider_id=pb.id, request_id=key, update_text="Synthetic B"
                )
            )
            assert saved_a.update.id != saved_b.update.id
            assert [u.update_text for u in await repo_b.list_for_provider(pb.id)] == [
                "Synthetic B"
            ]
            full_a = await ProviderRepository(pool, a).get_provider(pa.id)
            full_b = await ProviderRepository(pool, b).get_provider(pb.id)
            ra = next(r for r in full_a.requirements if r.name == "Drug screening")
            rb = next(r for r in full_b.requirements if r.name == "Drug screening")
            comment_key, edit_key = uuid4(), uuid4()
            ca, cb = CommentRepository(pool, a), CommentRepository(pool, b)
            await ca.add(pa.id, ra.id, CommentRequest(operation_id=comment_key, comment="Synthetic A"), "manager")
            with pytest.raises(RecordNotFound):
                await cb.get(pa.id, comment_key)
            with pytest.raises(RecordNotFound):
                await cb.add(pb.id, ra.id, CommentRequest(operation_id=comment_key, comment="Synthetic B"), "proposer")
            await cb.add(pb.id, rb.id, CommentRequest(operation_id=comment_key, comment="Synthetic B"), "proposer")
            assert [c.comment for c in await cb.list_for_provider(pb.id)] == ["Synthetic B"]
            edit = ChecklistEditRequest(operation_id=edit_key, expected_version=ra.version, status="Completed", scheduled_date=None, deadline=None, comment="Synthetic audit")
            await ChecklistRepository(pool, a).edit(pa.id, ra.id, edit)
            with pytest.raises(RecordNotFound):
                await ChecklistRepository(pool, b).edit(pa.id, ra.id, edit)
            with pytest.raises(RecordNotFound):
                await ChecklistRepository(pool, b).list_for_provider(pa.id)
            await ChecklistRepository(pool, b).edit(pb.id, rb.id, edit.model_copy(update={"expected_version": rb.version}))
            assert len(await ChecklistRepository(pool, b).list_for_provider(pb.id)) == 1
            saved = await repo_a.complete(saved_a.update.id, AnalyzeUpdateResponse(message="Synthetic", suggestions=[SuggestedChange(requirement="Drug screening", proposed_status="Completed", supporting_text="Synthetic A")]))
            with pytest.raises(RecordNotFound):
                await ReviewRepository(pool, b).decide(saved.suggestions[0].id, ReviewRequest(action="reject"))
            await ReviewRepository(pool, a).decide(saved.suggestions[0].id, ReviewRequest(action="reject"))

    asyncio.run(scenario())
