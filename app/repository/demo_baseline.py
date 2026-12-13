"""Initialize the reviewed sample inside the caller's atomic login transaction."""

from app.auth_config import AuthConfigurationError
from app.demo_baseline import (
    INITIAL_STATUSES,
    KEKOA_CREATION_REQUEST_ID,
    SAMPLE_START_DATE,
)
from app.models import Requirement, StoredProvider
from app.provider_models import CreateProviderRequest, ProviderTypeTemplate
from app.repository.catalog import CATALOG_QUERY
from app.repository.provider_creation import initialize_checklist, insert_provider
from app.repository.workspaces import Conn
from db.queries import fetch_provider


async def initialize_demo(conn: Conn, workspace_id: int) -> StoredProvider:
    row = await (
        await conn.execute(
            CATALOG_QUERY
            + " WHERE lower(btrim(t.name))='dentist' AND c.template_version=1",
        )
    ).fetchone()
    if row is None:
        raise AuthConfigurationError("The reviewed demo catalog is not configured.")
    template = ProviderTypeTemplate.model_validate(row)
    expected = {name.lower(): status for name, status in INITIAL_STATUSES.items()}
    if {name.strip().lower() for name in template.requirements} != set(expected):
        raise AuthConfigurationError("The reviewed demo catalog is incompatible.")
    request = CreateProviderRequest(
        creation_request_id=KEKOA_CREATION_REQUEST_ID,
        name="Dr. Kekoa Ejemplo",
        provider_type_id=template.id,
        checklist_template_id=template.checklist_template_id,
        template_fingerprint=template.template_fingerprint,
        proposed_start_date=SAMPLE_START_DATE,
    )
    provider_id = await insert_provider(
        conn, request, template, workspace_id=workspace_id
    )
    await initialize_checklist(
        conn,
        provider_id,
        template,
        {
            name: Requirement(name=name, status=expected[name.strip().lower()])
            for name in template.requirements
        },
    )
    await conn.execute("UPDATE demo_usage SET providers_count=1 WHERE workspace_id=%s", (workspace_id,))
    return await fetch_provider(conn, provider_id, workspace_id=workspace_id)
