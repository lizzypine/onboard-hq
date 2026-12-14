"""Explicit workspace transactions and immutable session validity boundaries."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from psycopg import AsyncConnection
from psycopg.errors import SerializationFailure

from app.auth_models import OperatorAccess, WorkspaceAccess
from app.database import DatabasePool
from app.repository import connection
from app.repository.demo_control import check_demo_control, lock_demo_control
from app.rules.auth import AuthenticationRequired, AuthForbidden, SessionChanged

Conn = AsyncConnection[dict[str, Any]]


async def permanent_access(pool: DatabasePool) -> OperatorAccess:
    async with connection(pool) as conn:
        row = await (
            await conn.execute("SELECT id FROM workspaces WHERE kind='permanent'")
        ).fetchone()
        if row is None:
            raise AuthenticationRequired("Authentication required.")
        return OperatorAccess(workspace_id=row["id"])


async def lock_access(
    conn: Conn, access: WorkspaceAccess, *, exclusive: bool = False
) -> None:
    if access.mode == "session" and access.kind == "demo":
        await lock_demo_control(conn)
    if access.mode == "session" and access.owner_account_id is not None:
        await conn.execute(
            "SELECT pg_advisory_xact_lock_shared(11001,%s)", (access.owner_account_id,)
        )
    query = (
        "SELECT pg_advisory_xact_lock(11002,%s)"
        if exclusive
        else "SELECT pg_advisory_xact_lock_shared(11002,%s)"
    )
    await conn.execute(query, (access.workspace_id,))


async def check_access(
    conn: Conn, access: WorkspaceAccess, *, allow_expired: bool = False
) -> None:
    try:
        await check_demo_control(conn, access)
        if access.mode == "operator":
            row = await (
                await conn.execute(
                    "SELECT id FROM workspaces WHERE id=%s AND kind='permanent' FOR SHARE",
                    (access.workspace_id,),
                )
            ).fetchone()
            if row is None:
                raise AuthenticationRequired("Authentication required.")
            return
        if access.owner_account_id is not None:
            owner = await (
                await conn.execute(
                    "SELECT credential_version,workspace_id FROM owner_accounts WHERE id=%s FOR SHARE",
                    (access.owner_account_id,),
                )
            ).fetchone()
            if (
                owner is None
                or owner["credential_version"] != access.credential_version
                or owner["workspace_id"] != access.workspace_id
            ):
                raise AuthenticationRequired("Authentication required.")
        row = await (
            await conn.execute(
            """SELECT context_id,workspace_id,workspace_kind,owner_account_id,credential_version,demo_generation,
            expires_at>clock_timestamp() AS alive FROM auth_sessions WHERE id=%s FOR SHARE""",
                (access.session_id,),
            )
        ).fetchone()
        if row is None or (not allow_expired and not row["alive"]):
            raise AuthenticationRequired("Authentication required.")
        if (
            row["context_id"],
            row["workspace_id"],
            row["workspace_kind"],
            row["owner_account_id"],
            row["credential_version"],
            row["demo_generation"],
        ) != (
            access.context_id,
            access.workspace_id,
            access.kind,
            access.owner_account_id,
            access.credential_version,
            access.demo_generation,
        ):
            raise SessionChanged("The session changed. Reload before continuing.")
    except SerializationFailure:
        raise SessionChanged("The session changed. Reload before continuing.") from None


@asynccontextmanager
async def scoped_connection(
    pool: DatabasePool, access: WorkspaceAccess, *, repeatable_read: bool = False,
    demo_write: bool = False,
) -> AsyncIterator[Conn]:
    async with connection(pool) as conn:
        if repeatable_read:
            await conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        await lock_access(conn, access)
        await check_access(conn, access)
        if demo_write and access.mode == "session" and access.kind == "demo":
            row = await (await conn.execute(
                "SELECT workspace_id FROM demo_usage WHERE workspace_id=%s FOR UPDATE", (access.workspace_id,),
            )).fetchone()
            if row is None:
                raise AuthenticationRequired("Authentication required.")
        yield conn


async def delete_demo_workspace(conn: Conn, workspace_id: int) -> None:
    row = await (
        await conn.execute(
            "SELECT kind FROM workspaces WHERE id=%s FOR UPDATE", (workspace_id,)
        )
    ).fetchone()
    if row is None:
        return
    if row["kind"] != "demo":
        raise AuthForbidden("Permanent data cannot be removed by session cleanup.")
    await conn.execute("DELETE FROM providers WHERE workspace_id=%s", (workspace_id,))
    await conn.execute(
        "DELETE FROM requirement_definitions WHERE workspace_id=%s", (workspace_id,)
    )
    await conn.execute(
        "DELETE FROM workspaces WHERE id=%s AND kind='demo'", (workspace_id,)
    )
