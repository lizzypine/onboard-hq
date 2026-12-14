"""Atomic application of one terminal manager decision."""

from app.auth_models import WorkspaceAccess
from app.database import DatabasePool
from app.models import ReviewDecision, ReviewRequest, StoredRequirement
from app.repository import RecordNotFound, lock_provider
from app.repository.updates import fetch_update
from app.repository.workspaces import scoped_connection
from app.rules.demo_limits import require_demo_input
from app.rules.provider_state import require_active
from app.rules.review import ReviewConflict, resolve_review
from db.queries import fetch_provider


class ReviewRepository:
    def __init__(self, pool: DatabasePool, access: WorkspaceAccess) -> None:
        self.pool = pool
        self.access = access

    async def decide(
        self, suggestion_id: int, request: ReviewRequest
    ) -> ReviewDecision:
        async with scoped_connection(self.pool, self.access) as conn:
            owner = await (
                await conn.execute(
                    "SELECT s.provider_id FROM suggestions s JOIN providers p ON p.id=s.provider_id WHERE s.id=%s AND p.workspace_id=%s",
                    (suggestion_id, self.access.workspace_id),
                )
            ).fetchone()
            if owner is None:
                raise RecordNotFound("Suggestion not found.")
            await lock_provider(
                conn, owner["provider_id"], workspace_id=self.access.workspace_id
            )
            require_active(
                await fetch_provider(
                    conn, owner["provider_id"], workspace_id=self.access.workspace_id
                )
            )
            row = await (
                await conn.execute(
                    "SELECT id,update_id,requirement_id FROM suggestions WHERE id=%s FOR UPDATE",
                    (suggestion_id,),
                )
            ).fetchone()
            if row is None:
                raise RecordNotFound("Suggestion not found.")
            update = await fetch_update(
                conn, row["update_id"], workspace_id=self.access.workspace_id
            )
            if update.processing_state != "completed":
                raise ReviewConflict("Analysis is unfinished and cannot be reviewed.")
            suggestion = next(s for s in update.suggestions if s.id == suggestion_id)
            current = await (
                await conn.execute(
                    "SELECT r.*,d.name FROM requirements r JOIN requirement_definitions d ON d.id=r.requirement_definition_id WHERE r.id=%s FOR UPDATE OF r",
                    (row["requirement_id"],),
                )
            ).fetchone()
            requirement = StoredRequirement.model_validate(current)
            change = resolve_review(requirement, suggestion, request)
            require_demo_input(self.access, request)
            if change.outcome != "rejected":
                await conn.execute(
                    "UPDATE requirements SET status=%s,scheduled_date=%s,version=version+1 WHERE id=%s",
                    (
                        change.applied_status,
                        change.applied_scheduled_date,
                        requirement.id,
                    ),
                )
            decision = await (
                await conn.execute(
                    "INSERT INTO review_decisions(suggestion_id,outcome,previous_status,previous_scheduled_date,applied_status,applied_scheduled_date,comment,reviewer_role) VALUES (%s,%s,%s,%s,%s,%s,%s,'manager') RETURNING *",
                    (
                        suggestion_id,
                        change.outcome,
                        requirement.status,
                        requirement.scheduled_date,
                        change.applied_status,
                        change.applied_scheduled_date,
                        request.comment,
                    ),
                )
            ).fetchone()
            return ReviewDecision.model_validate(decision)
