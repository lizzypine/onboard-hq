"""Private demo revocation/enable/status commands; no public HTTP interface."""

import argparse
import asyncio
import json
from typing import Never

from pydantic import Field

from app.auth_config import AuthConfigurationError
from app.auth_models import FrozenAuth
from app.database import (
    DatabaseConfigurationError,
    DatabasePool,
    DatabaseUnavailable,
    create_pool,
    database_url,
)
from app.repository import connection
from app.repository.demo_control import set_demo_enabled
from app.rules.auth import AuthenticationRequired


class DemoStatus(FrozenAuth):
    enabled: bool
    generation: int = Field(gt=0)
    retained_demos: int = Field(ge=0)
    expired_demos: int = Field(ge=0)
    revoked_demos: int = Field(ge=0)
    busy_ai: int = Field(ge=0, le=4)


async def demo_status(pool: DatabasePool) -> DemoStatus:
    async with connection(pool) as conn:
        row = await (
            await conn.execute(
                """SELECT c.enabled,c.generation,
            (SELECT count(*) FROM workspaces WHERE kind='demo') AS retained_demos,
            (SELECT count(*) FROM auth_sessions WHERE workspace_kind='demo' AND expires_at<=clock_timestamp()) AS expired_demos,
            (SELECT count(*) FROM auth_sessions WHERE workspace_kind='demo' AND (NOT c.enabled OR demo_generation<>c.generation)) AS revoked_demos,
            (SELECT count(*) FROM demo_ai_slots WHERE leased_until>clock_timestamp()) AS busy_ai
            FROM auth_demo_control c WHERE singleton"""
            )
        ).fetchone()
        if row is None:
            raise AuthConfigurationError("Demo control is unavailable.")
        return DemoStatus.model_validate(row)


class PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        self.exit(
            2, "Invalid demo control command. Use --help for supported commands.\n"
        )


async def _operate(operation: str) -> dict[str, object]:
    async with create_pool(database_url()) as pool:
        if operation == "status":
            return (await demo_status(pool)).model_dump()
        enabled = operation == "enable"
        generation = await set_demo_enabled(pool, enabled=enabled)
        return {"enabled": enabled, "generation": generation}


def main() -> int:
    parser = PrivateArgumentParser(
        description="Privately inspect or revoke the public demo."
    )
    parser.add_argument("operation", choices=("disable", "enable", "status"))
    args = parser.parse_args()
    try:
        result = asyncio.run(_operate(args.operation))
    except (
        DatabaseConfigurationError,
        DatabaseUnavailable,
        AuthConfigurationError,
        AuthenticationRequired,
    ):
        print("Demo control is unavailable.")
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
