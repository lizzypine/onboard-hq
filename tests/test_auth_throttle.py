"""Bounded shared login windows do not grow keys with attacker usernames."""

import asyncio

import psycopg
import pytest

from app.database import create_pool


def test_attempt_buckets_are_bounded_and_shared_between_instances(db_url):
    from app.repository.auth_throttle import reserve_login_attempt
    from app.rules.auth import LoginLimited

    async def scenario():
        async with create_pool(db_url) as a, create_pool(db_url) as b:
            for index in range(10):
                await reserve_login_attempt(a if index % 2 else b, exact_demo=False)
            with pytest.raises(LoginLimited):
                await reserve_login_attempt(b, exact_demo=False)
            await reserve_login_attempt(a, exact_demo=True)

    asyncio.run(scenario())
    with psycopg.connect(db_url) as conn:
        assert {
            row[0] for row in conn.execute("SELECT bucket FROM auth_login_windows")
        } == {"all", "owner", "demo"}
