"""Atomic public demo workspace admission; no outbound work or visitor payloads."""

from typing import Any

from psycopg import AsyncConnection

from app.auth_models import SessionAccess
from app.demo_models import DEMO_LIMITS, DemoCapacityUnavailable
from app.repository.demo_control import read_demo_generation

Conn = AsyncConnection[dict[str, Any]]


async def admit_demo_workspace(conn: Conn, prior: SessionAccess | None) -> int:
    generation = await read_demo_generation(conn)
    await conn.execute("SELECT pg_advisory_xact_lock(11005,0)")
    count = await (await conn.execute(
        "SELECT count(*) AS count FROM workspaces WHERE kind='demo'"
    )).fetchone()
    credit = int(prior is not None and prior.kind == "demo")
    if count is None or int(count["count"]) - credit >= DEMO_LIMITS.max_workspaces:
        raise DemoCapacityUnavailable()
    return generation
