"""Immutable status options, contextual applicability and vocabulary identity."""

from collections import defaultdict
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection

from app.auth_models import WorkspaceAccess
from app.database import DatabasePool
from app.models import DemoRole, StoredProvider
from app.repository import RecordNotFound, lock_provider, lock_retry
from app.repository.demo_usage import charge_demo_write
from app.repository.workspaces import scoped_connection
from app.rules.provider_state import require_active
from app.rules.status_choices import (
    StatusChoiceConflict,
    require_same_choice,
    require_status_choice_manager,
)
from app.status_choice_models import StatusChoice, StatusChoiceRequest
from db.queries import fetch_provider

Conn = AsyncConnection[dict[str, Any]]
CHOICES_QUERY = "SELECT id, label, requirement_id FROM status_choices"


async def global_choices(conn: Conn, *, workspace_id: int) -> list[str]:
    rows = await (
        await conn.execute(
            CHOICES_QUERY + " WHERE scope='global' AND workspace_id=%s ORDER BY id",
            (workspace_id,),
        )
    ).fetchall()
    return [item["label"] for item in rows]


async def _find_choices(
    conn: Conn, provider_id: int, requirement_id: int | None = None
) -> list[dict[str, Any]]:
    return await (
        await conn.execute(
            CHOICES_QUERY
            + """ WHERE (scope='global' AND workspace_id=(SELECT workspace_id FROM providers WHERE id=%s)) OR (scope='requirement' AND provider_id=%s
            AND (%s::integer IS NULL OR requirement_id=%s))
            ORDER BY requirement_id NULLS LAST,id""",
            (provider_id, provider_id, requirement_id, requirement_id),
        )
    ).fetchall()


def _choices_by_label(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    choices: dict[str, dict[str, Any]] = {}
    for item in rows:
        choices.setdefault(item["label"].casefold(), item)
    return choices


async def applicable_choices(
    conn: Conn, provider_id: int, requirement_id: int
) -> list[str]:
    rows = await _find_choices(conn, provider_id, requirement_id)
    return [item["label"] for item in _choices_by_label(rows).values()]


async def provider_with_choices(
    conn: Conn, provider: StoredProvider
) -> tuple[StoredProvider, dict[int, list[str]], dict[int, dict[str, str]]]:
    rows = await _find_choices(conn, provider.id)
    choices_by_requirement = defaultdict(list)
    for item in rows:
        choices_by_requirement[item["requirement_id"]].append(item)
    global_rows = choices_by_requirement[None]
    options: dict[int, list[str]] = {}
    aliases: dict[int, dict[str, str]] = {}
    requirements = []
    for requirement in provider.requirements:
        applicable_rows = [*choices_by_requirement[requirement.id], *global_rows]
        applicable = _choices_by_label(applicable_rows)
        options[requirement.id] = [item["label"] for item in applicable.values()]
        aliases[requirement.id] = {
            item["label"]: applicable[item["label"].casefold()]["label"]
            for item in applicable_rows
        }
        match = applicable.get(requirement.status.strip().casefold())
        requirements.append(
            requirement.model_copy(
                update={"status_choice_id": match["id"] if match is not None else None}
            )
        )
    return provider.model_copy(update={"requirements": requirements}), options, aliases


async def hydrate_status_choices(
    conn: Conn, provider: StoredProvider
) -> StoredProvider:
    hydrated, _, _ = await provider_with_choices(conn, provider)
    return hydrated


async def _saved_choice(
    conn: Conn, operation_id: UUID, *, workspace_id: int
) -> StatusChoice | None:
    row = await (
        await conn.execute(
            "SELECT * FROM status_choices WHERE operation_id=%s AND workspace_id=%s",
            (operation_id, workspace_id),
        )
    ).fetchone()
    return StatusChoice.model_validate(row) if row is not None else None


async def _require_active_owner(
    conn: Conn, provider_id: int, requirement_id: int, *, workspace_id: int
) -> None:
    await lock_provider(conn, provider_id, workspace_id=workspace_id)
    provider = await fetch_provider(conn, provider_id, workspace_id=workspace_id)
    require_active(provider)
    if not any(item.id == requirement_id for item in provider.requirements):
        raise RecordNotFound("Requirement not found for this provider.")


class StatusChoiceRepository:
    def __init__(self, pool: DatabasePool, access: WorkspaceAccess) -> None:
        self.pool = pool
        self.access = access

    async def get(self, operation_id: UUID) -> StatusChoice:
        async with scoped_connection(self.pool, self.access) as conn:
            result = await _saved_choice(
                conn, operation_id, workspace_id=self.access.workspace_id
            )
            if result is None:
                raise RecordNotFound("Saved status choice not found.")
            return result

    async def add(self, request: StatusChoiceRequest, role: DemoRole) -> StatusChoice:
        require_status_choice_manager(role)
        async with scoped_connection(self.pool, self.access, demo_write=True) as conn:
            await lock_retry(conn, request.operation_id)
            existing = await _saved_choice(
                conn, request.operation_id, workspace_id=self.access.workspace_id
            )
            if existing is not None:
                require_same_choice(existing, request)
                return existing
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtext('onboarding'),hashtext('status_choices'))"
            )
            if request.provider_id is not None and request.requirement_id is not None:
                await _require_active_owner(
                    conn,
                    request.provider_id,
                    request.requirement_id,
                    workspace_id=self.access.workspace_id,
                )
            await charge_demo_write(conn, self.access, "choices")
            row = await (
                await conn.execute(
                    """INSERT INTO status_choices(operation_id,label,scope,provider_id,requirement_id,reviewer_role,workspace_id)
                    VALUES (%s,%s,%s,%s,%s,'manager',%s) ON CONFLICT DO NOTHING RETURNING *""",
                    (
                        request.operation_id,
                        request.label,
                        request.scope,
                        request.provider_id,
                        request.requirement_id,
                        self.access.workspace_id,
                    ),
                )
            ).fetchone()
            if row is None:
                raise StatusChoiceConflict(
                    "This status name already exists in the selected scope."
                )
            return StatusChoice.model_validate(row)
