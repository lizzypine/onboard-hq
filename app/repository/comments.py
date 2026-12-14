"""Append-only provider-scoped comments with serialized retry identities."""

from uuid import UUID

from app.auth_models import WorkspaceAccess
from app.comment_models import CommentRequest, RequirementComment
from app.database import DatabasePool
from app.models import DemoRole
from app.repository import RecordNotFound, lock_provider, lock_retry
from app.repository.demo_usage import charge_demo_write
from app.repository.workspaces import scoped_connection
from app.rules.provider_state import require_active
from db.queries import fetch_provider

COMMENT_QUERY = """SELECT c.id,c.operation_id,c.provider_id,c.requirement_id,c.comment,c.author_role,c.created_at,d.name AS requirement_name FROM requirement_comments c
 JOIN requirements r ON r.id=c.requirement_id AND r.provider_id=c.provider_id
 JOIN requirement_definitions d ON d.id=r.requirement_definition_id"""


class CommentConflict(ValueError):
    """A comment identity already belongs to a different immutable request."""


class CommentRepository:
    def __init__(self, pool: DatabasePool, access: WorkspaceAccess) -> None:
        self.pool = pool
        self.access = access

    async def list_for_provider(self, provider_id: int) -> list[RequirementComment]:
        async with scoped_connection(self.pool, self.access) as conn:
            await fetch_provider(
                conn, provider_id, workspace_id=self.access.workspace_id
            )
            rows = await (
                await conn.execute(
                    COMMENT_QUERY
                    + " WHERE c.provider_id=%s ORDER BY c.created_at DESC,c.id DESC",
                    (provider_id,),
                )
            ).fetchall()
            return [RequirementComment.model_validate(row) for row in rows]

    async def get(self, provider_id: int, operation_id: UUID) -> RequirementComment:
        async with scoped_connection(self.pool, self.access) as conn:
            row = await (
                await conn.execute(
                    COMMENT_QUERY
                    + " WHERE c.provider_id=%s AND c.operation_id=%s AND c.workspace_id=%s",
                    (provider_id, operation_id, self.access.workspace_id),
                )
            ).fetchone()
            if row is None:
                raise RecordNotFound("Saved comment not found for this provider.")
            return RequirementComment.model_validate(row)

    async def add(
        self,
        provider_id: int,
        requirement_id: int,
        request: CommentRequest,
        role: DemoRole,
    ) -> RequirementComment:
        async with scoped_connection(self.pool, self.access, demo_write=True) as conn:
            await lock_retry(conn, request.operation_id)
            previous = await (
                await conn.execute(
                    COMMENT_QUERY + " WHERE c.operation_id=%s AND c.workspace_id=%s",
                    (request.operation_id, self.access.workspace_id),
                )
            ).fetchone()
            if previous is not None:
                saved = RequirementComment.model_validate(previous)
                if (
                    saved.provider_id,
                    saved.requirement_id,
                    saved.comment,
                    saved.author_role,
                ) != (provider_id, requirement_id, request.comment, role):
                    raise CommentConflict(
                        "This comment attempt already saved different input."
                    )
                return saved
            await lock_provider(
                conn, provider_id, workspace_id=self.access.workspace_id
            )
            provider = await fetch_provider(
                conn, provider_id, workspace_id=self.access.workspace_id
            )
            require_active(provider)
            requirement = next(
                (r for r in provider.requirements if r.id == requirement_id), None
            )
            if requirement is None:
                raise RecordNotFound("Requirement not found for this provider.")
            await charge_demo_write(conn, self.access, "comments")
            row = await (
                await conn.execute(
                    """INSERT INTO requirement_comments
                    (operation_id,provider_id,requirement_id,comment,author_role)
                    VALUES (%s,%s,%s,%s,%s) RETURNING id,operation_id,provider_id,requirement_id,comment,author_role,created_at""",
                    (
                        request.operation_id,
                        provider_id,
                        requirement_id,
                        request.comment,
                        role,
                    ),
                )
            ).fetchone()
            if row is None:
                raise RecordNotFound("Saved comment not found.")
            return RequirementComment.model_validate(
                {**row, "requirement_name": requirement.name}
            )
