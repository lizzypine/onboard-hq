"""Deadline and cancellation-safe release of temporary demo AI admission."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import anyio

from app.database import DatabasePool, DatabaseUnavailable
from app.demo_models import DEMO_LIMITS, DemoAiLease
from app.generation_limits import demo_generation_active
from app.repository.demo_admission import release_demo_ai

logger = logging.getLogger(__name__)


def remaining_demo_seconds(lease: DemoAiLease) -> float:
    return min(
        DEMO_LIMITS.operation_seconds,
        max(0, (lease.operation_deadline - datetime.now(UTC)).total_seconds()),
    )


async def release_admission(pool: DatabasePool, lease: DemoAiLease | None) -> None:
    if lease is None:
        return
    with anyio.move_on_after(2, shield=True):
        try:
            await release_demo_ai(pool, lease)
        except DatabaseUnavailable:
            logger.warning("Demo AI release unavailable; lease will expire.")


@asynccontextmanager
async def demo_ai_scope(
    pool: DatabasePool, lease: DemoAiLease | None
) -> AsyncIterator[None]:
    token = demo_generation_active.set(lease is not None)
    seconds = remaining_demo_seconds(lease) if lease else None
    try:
        async with asyncio.timeout(seconds):
            yield
    finally:
        demo_generation_active.reset(token)
        await release_admission(pool, lease)
