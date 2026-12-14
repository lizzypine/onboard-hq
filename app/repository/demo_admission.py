"""Atomic public demo workspace admission; no outbound work or visitor payloads."""

from datetime import timedelta
from math import ceil
from typing import Any

from psycopg import AsyncConnection

from app.auth_models import SessionAccess, WorkspaceAccess
from app.database import DatabasePool
from app.demo_models import (
    DEMO_LIMITS,
    DemoAiLease,
    DemoCapacityUnavailable,
    DemoChallengeInvalid,
    DemoLimitExceeded,
    VerifiedChallenge,
    is_demo,
)
from app.repository import connection
from app.repository.demo_control import read_demo_generation

Conn = AsyncConnection[dict[str, Any]]


async def admit_demo_workspace(conn: Conn, prior: SessionAccess | None) -> int:
    generation = await read_demo_generation(conn)
    await conn.execute("SELECT pg_advisory_xact_lock(11005,0)")
    count = await (
        await conn.execute("SELECT count(*) AS count FROM workspaces WHERE kind='demo'")
    ).fetchone()
    credit = int(prior is not None and prior.kind == "demo")
    if count is None or int(count["count"]) - credit >= DEMO_LIMITS.max_workspaces:
        raise DemoCapacityUnavailable()
    return generation


async def claim_demo_challenge(conn: Conn, challenge: VerifiedChallenge | None) -> None:
    if challenge is None:
        return
    # The caller already owns the login capacity gate. Commit the digest and
    # workspace together, after remote verification and credential comparison.
    await conn.execute(
        "DELETE FROM demo_challenge_claims WHERE expires_at<=clock_timestamp()"
    )
    count = await (
        await conn.execute("SELECT count(*) AS count FROM demo_challenge_claims")
    ).fetchone()
    if count is None or count["count"] >= 180:
        raise DemoCapacityUnavailable()
    claimed = await (
        await conn.execute(
            "INSERT INTO demo_challenge_claims(token_digest,expires_at) VALUES (%s,clock_timestamp()+interval '5 minutes') ON CONFLICT DO NOTHING RETURNING token_digest",
            (challenge.token_digest,),
        )
    ).fetchone()
    if claimed is None:
        raise DemoChallengeInvalid("Complete demo verification and try again.")


async def reserve_demo_ai(conn: Conn, access: WorkspaceAccess) -> DemoAiLease | None:
    """Caller owns its usage lock and transaction; never holds it during AI work."""
    if not is_demo(access):
        return None
    usage = await (
        await conn.execute(
            "SELECT *,clock_timestamp() AS current_time,date_trunc('minute',clock_timestamp()) AS minute FROM demo_usage WHERE workspace_id=%s FOR UPDATE",
            (access.workspace_id,),
        )
    ).fetchone()
    if usage is None:
        raise DemoCapacityUnavailable()
    if usage["ai_submissions"] >= DEMO_LIMITS.max_ai_submissions:
        raise DemoLimitExceeded(
            "demo_ai_allowance",
            "This demo session has used its 20 AI requests. You can still view and review saved work.",
        )
    minute_count = (
        usage["ai_minute_count"] if usage["ai_minute_start"] == usage["minute"] else 0
    )
    if minute_count >= DEMO_LIMITS.max_ai_per_minute:
        retry = max(
            1,
            ceil(
                (
                    usage["minute"] + timedelta(minutes=1) - usage["current_time"]
                ).total_seconds()
            ),
        )
        raise DemoLimitExceeded(
            "demo_ai_rate",
            "This demo session has reached its AI request limit for this minute. Please try again shortly.",
            retry_after=retry,
        )
    await conn.execute("SELECT pg_advisory_xact_lock(11006,0)")
    await conn.execute(
        "UPDATE demo_ai_slots SET workspace_id=NULL,leased_until=NULL WHERE leased_until<=clock_timestamp()"
    )
    own = await (
        await conn.execute(
            "SELECT leased_until FROM demo_ai_slots WHERE workspace_id=%s",
            (access.workspace_id,),
        )
    ).fetchone()
    if own is not None:
        raise DemoLimitExceeded(
            "demo_ai_busy",
            "An AI request is already running in this demo session. Please try again after it finishes.",
            retry_after=max(
                1, ceil((own["leased_until"] - usage["current_time"]).total_seconds())
            ),
        )
    slot = await (
        await conn.execute(
            "SELECT slot_id FROM demo_ai_slots WHERE leased_until IS NULL ORDER BY slot_id LIMIT 1 FOR UPDATE"
        )
    ).fetchone()
    if slot is None:
        expiry = await (
            await conn.execute(
                "SELECT greatest(1,ceil(extract(epoch FROM min(leased_until)-clock_timestamp())))::integer AS retry_after FROM demo_ai_slots"
            )
        ).fetchone()
        raise DemoLimitExceeded(
            "demo_ai_busy",
            "The demo's AI requests are busy. Please try again shortly.",
            retry_after=expiry["retry_after"] if expiry else None,
        )
    admitted = await (
        await conn.execute(
            "UPDATE demo_ai_slots SET workspace_id=%s,lease_generation=lease_generation+1,leased_until=clock_timestamp()+make_interval(secs=>%s) WHERE slot_id=%s RETURNING slot_id,lease_generation,leased_until",
            (access.workspace_id, DEMO_LIMITS.lease_seconds, slot["slot_id"]),
        )
    ).fetchone()
    if admitted is None:
        raise DemoCapacityUnavailable()
    await conn.execute(
        "UPDATE demo_usage SET ai_submissions=ai_submissions+1,ai_minute_start=%s,ai_minute_count=%s WHERE workspace_id=%s",
        (usage["minute"], minute_count + 1, access.workspace_id),
    )
    return DemoAiLease(
        workspace_id=access.workspace_id,
        slot_id=admitted["slot_id"],
        generation=admitted["lease_generation"],
        operation_deadline=admitted["leased_until"]
        - timedelta(seconds=DEMO_LIMITS.lease_seconds - DEMO_LIMITS.operation_seconds),
    )


async def release_demo_ai(pool: DatabasePool, lease: DemoAiLease) -> bool:
    """Exact generation owns release, including a deleted workspace's tombstone."""
    async with connection(pool) as conn:
        await conn.execute("SELECT pg_advisory_xact_lock(11006,0)")
        row = await (
            await conn.execute(
                "UPDATE demo_ai_slots SET workspace_id=NULL,leased_until=NULL WHERE slot_id=%s AND lease_generation=%s AND (workspace_id=%s OR workspace_id IS NULL) AND leased_until IS NOT NULL RETURNING slot_id",
                (lease.slot_id, lease.generation, lease.workspace_id),
            )
        ).fetchone()
        return row is not None
