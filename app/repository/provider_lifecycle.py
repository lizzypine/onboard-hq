"""Serialized provider lifecycle changes preserve all checklist and audit rows."""

from app.auth_models import WorkspaceAccess
from app.database import DatabasePool
from app.models import StoredProvider
from app.repository import lock_provider
from app.repository.status_choices import hydrate_status_choices
from app.repository.workspaces import scoped_connection
from db.queries import fetch_provider


class ProviderLifecycleRepository:
    def __init__(self, pool: DatabasePool, access: WorkspaceAccess) -> None:
        self.pool = pool
        self.access = access

    async def set_archived(self, provider_id: int, archived: bool) -> StoredProvider:
        async with scoped_connection(self.pool, self.access) as conn:
            await lock_provider(
                conn, provider_id, workspace_id=self.access.workspace_id
            )
            await conn.execute(
                """UPDATE providers SET archived_at=
                CASE WHEN %s THEN COALESCE(archived_at,now()) ELSE NULL END
                WHERE id=%s""",
                (archived, provider_id),
            )
            return await hydrate_status_choices(
                conn,
                await fetch_provider(
                    conn, provider_id, workspace_id=self.access.workspace_id
                ),
            )
