"""Explicit, repeatable synthetic development seed; never run at startup."""

import asyncio

from app.auth_models import OperatorAccess
from app.database import DatabasePool, create_pool, database_url
from app.demo_baseline import (
    INITIAL_STATUSES,
    KEKOA_CREATION_REQUEST_ID,
    SAMPLE_START_DATE,
)
from app.models import Requirement, StoredProvider
from app.provider_models import CreateProviderRequest
from app.repository import connection
from app.repository.catalog import CatalogRepository
from app.repository.providers import ProviderRepository
from app.repository.workspaces import permanent_access
from db.queries import fetch_provider


async def seed_synthetic(pool: DatabasePool) -> StoredProvider:
    provider = await _seed_provider(pool, await permanent_access(pool))
    async with connection(pool) as conn:
        # Preserve repeatable seeding on the earlier normalized onboarding schema.
        installed = await (
            await conn.execute(
                "SELECT to_regclass('public.requirement_knowledge_links') AS table_name"
            )
        ).fetchone()
        if installed and installed["table_name"]:
            await conn.execute("SELECT configure_synthetic_knowledge_links()")
    return provider


async def _seed_provider(pool: DatabasePool, access: OperatorAccess) -> StoredProvider:
    async with connection(pool) as conn:
        existing = await (
            await conn.execute(
                "SELECT id FROM providers WHERE creation_request_id=%s AND workspace_id=%s",
                (KEKOA_CREATION_REQUEST_ID, access.workspace_id),
            )
        ).fetchone()
        if existing is not None:
            return await fetch_provider(
                conn, existing["id"], workspace_id=access.workspace_id
            )
        latest = await (
            await conn.execute("""SELECT c.template_version FROM checklist_templates c
            JOIN provider_types t ON t.id=c.provider_type_id WHERE lower(btrim(t.name))='dentist'
            ORDER BY c.template_version DESC LIMIT 1""")
        ).fetchone()
        if latest is not None and latest["template_version"] != 1:
            raise ValueError(
                "Existing Dentist catalog differs from the synthetic seed; no changes made."
            )
    template = await CatalogRepository(pool).ensure_version(
        "Dentist", list(INITIAL_STATUSES), template_version=1
    )
    return await ProviderRepository(pool, access).initialize_provider(
        CreateProviderRequest(
            creation_request_id=KEKOA_CREATION_REQUEST_ID,
            name="Dr. Kekoa Ejemplo",
            provider_type_id=template.id,
            checklist_template_id=template.checklist_template_id,
            template_fingerprint=template.template_fingerprint,
            proposed_start_date=SAMPLE_START_DATE,
        ),
        {
            name: Requirement(
                name=name,
                status={key.lower(): value for key, value in INITIAL_STATUSES.items()}[
                    name.strip(" ").lower()
                ],
            )
            for name in template.requirements
        },
    )


async def main() -> None:
    async with create_pool(database_url()) as pool:
        await seed_synthetic(pool)
    print("Synthetic provider seed complete.")


if __name__ == "__main__":
    asyncio.run(main())
