"""Fixed bounded login buckets shared by all application instances."""

from app.database import DatabasePool
from app.repository import connection
from app.rules.auth import LoginLimited


async def reserve_login_attempt(pool: DatabasePool, *, exact_demo: bool) -> None:
    limited = False
    async with connection(pool) as conn:
        clock = await (
            await conn.execute("SELECT date_trunc('minute',clock_timestamp()) AS start")
        ).fetchone()
        if clock is None:
            raise LoginLimited("Please try again later.")
        for bucket, limit in (
            ("all", 100),
            ("demo", 30) if exact_demo else ("owner", 10),
        ):
            row = await (
                await conn.execute(
                    """INSERT INTO auth_login_windows(bucket,window_start,attempts) VALUES (%s,%s,1)
                ON CONFLICT(bucket,window_start) DO UPDATE SET attempts=auth_login_windows.attempts+1
                RETURNING attempts""",
                    (bucket, clock["start"]),
                )
            ).fetchone()
            limited = limited or row is None or row["attempts"] > limit
        await conn.execute(
            "DELETE FROM auth_login_windows WHERE window_start<clock_timestamp()-interval '2 minutes'"
        )
    if limited:
        raise LoginLimited("Too many login attempts. Please try again later.")
