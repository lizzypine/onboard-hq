"""Shared demo validity and operator revocation, with bounded transaction locks."""

from typing import Any

from psycopg import AsyncConnection

from app.auth_models import WorkspaceAccess
from app.database import DatabasePool
from app.repository import connection
from app.rules.auth import AuthenticationRequired

Conn = AsyncConnection[dict[str, Any]]


async def lock_demo_control(conn: Conn) -> None:
    await conn.execute("SELECT pg_advisory_xact_lock_shared(11004,0)")


async def read_demo_generation(conn: Conn) -> int:
    row = await (await conn.execute(
        "SELECT enabled,generation FROM auth_demo_control WHERE singleton FOR SHARE"
    )).fetchone()
    if row is None or not row["enabled"]:
        raise AuthenticationRequired("Authentication required.")
    return int(row["generation"])


async def check_demo_control(conn: Conn, access: WorkspaceAccess) -> None:
    if access.mode != "session" or access.kind != "demo":
        return
    if await read_demo_generation(conn) != access.demo_generation:
        raise AuthenticationRequired("Authentication required.")


async def set_demo_enabled(pool: DatabasePool, *, enabled: bool) -> int:
    async with connection(pool) as conn:
        await conn.execute("SELECT pg_advisory_xact_lock(11004,0)")
        row = await (await conn.execute(
            "UPDATE auth_demo_control SET enabled=%s,generation=generation+%s WHERE singleton RETURNING generation",
            (enabled, 0 if enabled else 1),
        )).fetchone()
        if row is None:
            raise AuthenticationRequired("Authentication is unavailable.")
        return int(row["generation"])
