"""Bounded expiry/revocation cleanup; permanent saved data is never removed."""

import argparse
import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from math import floor
from time import monotonic
from typing import Any, Never

from pydantic import Field

from app.auth_models import FrozenAuth
from app.database import (
    DatabaseConfigurationError,
    DatabasePool,
    DatabaseUnavailable,
    create_pool,
    database_url,
)
from app.demo_models import DEMO_LIMITS
from app.repository import connection
from app.repository.workspaces import Conn, delete_demo_workspace

logger = logging.getLogger(__name__)
ELIGIBLE = "(s.expires_at<=clock_timestamp() OR (s.workspace_kind='demo' AND (NOT c.enabled OR s.demo_generation<>c.generation)))"
Candidate = dict[str, Any]
Backlog = tuple[int, int]


class CleanupResult(FrozenAuth):
    demo_workspaces: int = 0
    owner_sessions: int = 0
    login_windows: int = 0


class CleanupDrainResult(FrozenAuth):
    attempted: int = Field(default=0, ge=0)
    deleted: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    remaining_expired: int = Field(ge=0)
    remaining_revoked: int = Field(ge=0)


class CleanupDeadlineReached(Exception):
    """No more cleanup work may begin in this invocation."""


def _seconds_left(deadline: float) -> float:
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise CleanupDeadlineReached()
    return seconds


@asynccontextmanager
async def _bounded_connection(
    pool: DatabasePool, deadline: float
) -> AsyncIterator[Conn]:
    try:
        async with asyncio.timeout(_seconds_left(deadline)), connection(pool) as conn:
            milliseconds = max(1, floor(_seconds_left(deadline) * 1000))
            await conn.execute(
                "SELECT set_config('statement_timeout',%s,true)", (str(milliseconds),)
            )
            yield conn
    except TimeoutError:
        raise DatabaseUnavailable("Session cleanup is unavailable.") from None


async def _backlog(conn: Conn) -> Backlog:
    row = await (
        await conn.execute(
            """SELECT
        (SELECT count(*) FROM auth_sessions WHERE workspace_kind='demo' AND expires_at<=clock_timestamp()) AS expired,
        (SELECT count(*) FROM auth_sessions WHERE workspace_kind='demo' AND (NOT c.enabled OR demo_generation<>c.generation)) AS revoked
        FROM auth_demo_control c WHERE singleton"""
        )
    ).fetchone()
    if row is None:
        raise DatabaseUnavailable("Session cleanup is unavailable.")
    return int(row["expired"]), int(row["revoked"])


async def _read_backlog(pool: DatabasePool, deadline: float) -> Backlog:
    async with _bounded_connection(pool, deadline) as conn:
        return await _backlog(conn)


async def _candidates(
    pool: DatabasePool,
    deadline: float,
    limit: int,
    *,
    after: int = 0,
    kind: str | None = None,
) -> list[Candidate]:
    async with _bounded_connection(pool, deadline) as conn:
        return await (
            await conn.execute(
                "SELECT s.id,s.workspace_id,s.workspace_kind,s.owner_account_id FROM auth_sessions s CROSS JOIN auth_demo_control c "
                "WHERE s.id>%s AND (%s::text IS NULL OR s.workspace_kind=%s) AND "
                + ELIGIBLE
                + " ORDER BY s.id LIMIT %s",
                (after, kind, kind, limit),
            )
        ).fetchall()


async def _try_locks(conn: Conn, candidate: Candidate) -> bool:
    if candidate["workspace_kind"] == "demo":
        control = await (
            await conn.execute(
                "SELECT pg_try_advisory_xact_lock_shared(11004,0) AS locked"
            )
        ).fetchone()
        if control is None or not control["locked"]:
            return False
        await conn.execute(
            "SELECT singleton FROM auth_demo_control WHERE singleton FOR SHARE"
        )
    if candidate["owner_account_id"] is not None:
        owner = await (
            await conn.execute(
                "SELECT pg_try_advisory_xact_lock_shared(11001,%s) AS locked",
                (candidate["owner_account_id"],),
            )
        ).fetchone()
        if owner is None or not owner["locked"]:
            return False
    workspace = await (
        await conn.execute(
            "SELECT pg_try_advisory_xact_lock(11002,%s) AS locked",
            (candidate["workspace_id"],),
        )
    ).fetchone()
    return workspace is not None and bool(workspace["locked"])


async def _attempt(
    pool: DatabasePool, deadline: float, candidate: Candidate
) -> tuple[str | None, Backlog]:
    async with _bounded_connection(pool, deadline) as conn:
        deleted = None
        if await _try_locks(conn, candidate):
            current = await (
                await conn.execute(
                    "SELECT s.workspace_kind,s.workspace_id FROM auth_sessions s CROSS JOIN auth_demo_control c "
                    "WHERE s.id=%s AND s.workspace_id=%s AND "
                    + ELIGIBLE
                    + " FOR UPDATE OF s",
                    (candidate["id"], candidate["workspace_id"]),
                )
            ).fetchone()
            if current is not None:
                deleted = current["workspace_kind"]
                if deleted == "demo":
                    await delete_demo_workspace(conn, current["workspace_id"])
                else:
                    await conn.execute(
                        "DELETE FROM auth_sessions WHERE id=%s", (candidate["id"],)
                    )
        return deleted, await _backlog(conn)


async def _prune(pool: DatabasePool, deadline: float, limit: int) -> int:
    async with _bounded_connection(pool, deadline) as conn:
        windows = await conn.execute(
            """DELETE FROM auth_login_windows WHERE (bucket,window_start) IN
            (SELECT bucket,window_start FROM auth_login_windows WHERE window_start<clock_timestamp()-interval '2 minutes'
            ORDER BY window_start,bucket LIMIT %s FOR UPDATE SKIP LOCKED)""",
            (limit,),
        )
        await conn.execute(
            """DELETE FROM demo_challenge_claims WHERE token_digest IN
            (SELECT token_digest FROM demo_challenge_claims WHERE expires_at<=clock_timestamp()
            ORDER BY expires_at,token_digest LIMIT 180 FOR UPDATE SKIP LOCKED)"""
        )
        return windows.rowcount


async def cleanup_expired(pool: DatabasePool, *, batch_size: int = 25) -> CleanupResult:
    if not 1 <= batch_size <= DEMO_LIMITS.cleanup_attempts:
        raise ValueError("Cleanup batch size must be between 1 and 100.")
    deadline = monotonic() + DEMO_LIMITS.cleanup_seconds
    demos = owners = windows = 0
    try:
        for candidate in await _candidates(pool, deadline, batch_size):
            deleted, _ = await _attempt(pool, deadline, candidate)
            demos += int(deleted == "demo")
            owners += int(deleted == "permanent")
        windows = await _prune(pool, deadline, batch_size)
    except CleanupDeadlineReached:
        pass
    return CleanupResult(
        demo_workspaces=demos, owner_sessions=owners, login_windows=windows
    )


async def _expired_owners(
    pool: DatabasePool, deadline: float, backlog: Backlog
) -> Backlog:
    owners = 0
    for candidate in await _candidates(
        pool, deadline, DEMO_LIMITS.cleanup_attempts, kind="permanent"
    ):
        deleted, backlog = await _attempt(pool, deadline, candidate)
        owners += int(deleted == "permanent")
    if owners:
        logger.info("Session cleanup owner_sessions=%s", owners)
    return backlog


async def _drain_demos(
    pool: DatabasePool, deadline: float, maximum: int, state: CleanupDrainResult
) -> CleanupDrainResult:
    cursor = 0
    try:
        while state.attempted < maximum:
            batch = await _candidates(
                pool,
                deadline,
                min(25, maximum - state.attempted),
                after=cursor,
                kind="demo",
            )
            if not batch:
                expired, revoked = await _read_backlog(pool, deadline)
                return state.model_copy(
                    update={"remaining_expired": expired, "remaining_revoked": revoked}
                )
            for candidate in batch:
                deleted, (expired, revoked) = await _attempt(pool, deadline, candidate)
                cursor = candidate["id"]
                state = CleanupDrainResult(
                    attempted=state.attempted + 1,
                    deleted=state.deleted + int(deleted == "demo"),
                    skipped=state.skipped + int(deleted != "demo"),
                    remaining_expired=expired,
                    remaining_revoked=revoked,
                )
    except CleanupDeadlineReached:
        pass
    return state


async def drain_cleanup(
    pool: DatabasePool, *, max_attempts: int = 100, deadline_seconds: float = 60
) -> CleanupDrainResult:
    if (
        not 1 <= max_attempts <= DEMO_LIMITS.cleanup_attempts
        or not 0 < deadline_seconds <= DEMO_LIMITS.cleanup_seconds
    ):
        raise ValueError("Cleanup exceeds its bounded policy.")
    deadline = monotonic() + deadline_seconds
    try:
        expired, revoked = await _read_backlog(pool, deadline)
    except CleanupDeadlineReached:
        raise DatabaseUnavailable("Session cleanup is unavailable.") from None
    state = CleanupDrainResult(remaining_expired=expired, remaining_revoked=revoked)
    try:
        await _prune(pool, deadline, DEMO_LIMITS.cleanup_attempts)
        expired, revoked = await _expired_owners(pool, deadline, (expired, revoked))
        state = state.model_copy(
            update={"remaining_expired": expired, "remaining_revoked": revoked}
        )
    except CleanupDeadlineReached:
        return state
    return await _drain_demos(pool, deadline, max_attempts, state)


async def run_cleanup_loop(
    pool: DatabasePool, *, interval_seconds: float = 300
) -> None:
    while True:
        try:
            result = await cleanup_expired(pool)
            if result.demo_workspaces or result.owner_sessions:
                logger.info(
                    "Session cleanup demos=%s owner_sessions=%s",
                    result.demo_workspaces,
                    result.owner_sessions,
                )
        except DatabaseUnavailable:
            logger.warning("Session cleanup unavailable; will retry.")
        await asyncio.sleep(interval_seconds)


async def _run_once(*, drain: bool = False) -> CleanupResult | CleanupDrainResult:
    async with create_pool(database_url()) as pool:
        return await drain_cleanup(pool) if drain else await cleanup_expired(pool)


class PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        self.exit(2, "Invalid cleanup command. Use --help for supported commands.\n")


def main() -> int:
    parser = PrivateArgumentParser(
        description="Privately clean expired or revoked sessions."
    )
    parser.add_argument(
        "--drain",
        action="store_true",
        help="Drain up to 100 demo workspaces under a 60-second deadline.",
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(_run_once(drain=args.drain))
    except (DatabaseUnavailable, DatabaseConfigurationError):
        print("Session cleanup is unavailable.")
        return 1
    print(result.model_dump_json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
