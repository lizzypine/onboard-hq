"""Bounded retryable expiry cleanup; permanent saved data is never removed."""

import asyncio
import json
import logging

from app.auth_models import FrozenAuth
from app.database import (
    DatabaseConfigurationError,
    DatabasePool,
    DatabaseUnavailable,
    create_pool,
    database_url,
)
from app.repository import connection
from app.repository.workspaces import Conn, delete_demo_workspace

logger = logging.getLogger(__name__)


class CleanupResult(FrozenAuth):
    demo_workspaces: int = 0
    owner_sessions: int = 0
    login_windows: int = 0


async def _try_locks(conn: Conn, owner_id: int | None, workspace_id: int) -> bool:
    if owner_id is not None:
        row = await (await conn.execute("SELECT pg_try_advisory_xact_lock_shared(11001,%s) AS locked", (owner_id,))).fetchone()
        if row is None or not row["locked"]:
            return False
    row = await (await conn.execute("SELECT pg_try_advisory_xact_lock(11002,%s) AS locked", (workspace_id,))).fetchone()
    return row is not None and bool(row["locked"])


async def cleanup_expired(pool: DatabasePool, *, batch_size: int = 25) -> CleanupResult:
    if not 1 <= batch_size <= 100:
        raise ValueError("Cleanup batch size must be between 1 and 100.")
    async with connection(pool) as conn:
        candidates = await (await conn.execute(
            "SELECT id,workspace_id,owner_account_id FROM auth_sessions WHERE expires_at<=clock_timestamp() ORDER BY expires_at,id LIMIT %s", (batch_size,),
        )).fetchall()
    demos = owners = 0
    for candidate in candidates:
        async with connection(pool) as conn:
            if not await _try_locks(conn, candidate["owner_account_id"], candidate["workspace_id"]):
                continue
            current = await (await conn.execute(
                "SELECT workspace_kind,workspace_id FROM auth_sessions WHERE id=%s AND expires_at<=clock_timestamp() FOR UPDATE", (candidate["id"],),
            )).fetchone()
            if current is None:
                continue
            if current["workspace_kind"] == "demo":
                await delete_demo_workspace(conn, current["workspace_id"])
                demos += 1
            else:
                await conn.execute("DELETE FROM auth_sessions WHERE id=%s", (candidate["id"],))
                owners += 1
    async with connection(pool) as conn:
        windows = await (await conn.execute(
            """DELETE FROM auth_login_windows WHERE (bucket,window_start) IN
            (SELECT bucket,window_start FROM auth_login_windows WHERE window_start<clock_timestamp()-interval '2 minutes'
            ORDER BY window_start,bucket LIMIT %s) RETURNING bucket""", (batch_size,),
        )).fetchall()
    return CleanupResult(demo_workspaces=demos, owner_sessions=owners, login_windows=len(windows))


async def run_cleanup_loop(pool: DatabasePool, *, interval_seconds: float = 300) -> None:
    while True:
        try:
            result = await cleanup_expired(pool)
            if result.demo_workspaces or result.owner_sessions:
                logger.info("Session cleanup demos=%s owner_sessions=%s", result.demo_workspaces, result.owner_sessions)
        except DatabaseUnavailable:
            logger.warning("Session cleanup unavailable; will retry.")
        await asyncio.sleep(interval_seconds)


async def _run_once() -> CleanupResult:
    async with create_pool(database_url()) as pool:
        return await cleanup_expired(pool)


def main() -> int:
    try:
        result = asyncio.run(_run_once())
    except (DatabaseUnavailable, DatabaseConfigurationError):
        print("Session cleanup is unavailable.")
        return 1
    print(json.dumps(result.model_dump()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
