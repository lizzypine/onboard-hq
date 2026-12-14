"""Atomic aggregate charges inside the caller's already-scoped write transaction."""

from typing import Literal

from psycopg import sql

from app.auth_models import WorkspaceAccess
from app.demo_models import DEMO_LIMITS, DemoLimitExceeded, is_demo
from app.repository.workspaces import Conn

DemoResource = Literal["providers", "updates", "comments", "edits", "choices"]
_RESOURCES: dict[DemoResource, tuple[str, int]] = {
    "providers": ("providers_count", DEMO_LIMITS.max_providers),
    "updates": ("updates_count", DEMO_LIMITS.max_updates),
    "comments": ("comments_count", DEMO_LIMITS.max_comments),
    "edits": ("edits_count", DEMO_LIMITS.max_edits),
    "choices": ("choices_count", DEMO_LIMITS.max_choices),
}


async def charge_demo_write(
    conn: Conn, access: WorkspaceAccess, resource: DemoResource
) -> None:
    if not is_demo(access):
        return
    column, limit = _RESOURCES[resource]
    field = sql.Identifier(column)
    row = await (
        await conn.execute(
            sql.SQL(
                "UPDATE demo_usage SET {}={}+1 WHERE workspace_id=%s AND {}<%s RETURNING workspace_id"
            ).format(field, field, field),
            (access.workspace_id, limit),
        )
    ).fetchone()
    if row is None:
        raise DemoLimitExceeded(
            "demo_storage_limit",
            f"This demo session has reached its limit of {limit} {resource}. You can still view saved work.",
        )
