"""Private provider creation, vocabulary and definition ownership."""

import asyncio
from uuid import uuid4

import pytest

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.provider_models import CreateProviderRequest
from app.repository import RecordNotFound
from app.repository.catalog import CatalogRepository
from app.repository.providers import ProviderRepository
from app.repository.status_choices import StatusChoiceRepository
from app.status_choice_models import StatusChoiceRequest
from db.seed import INITIAL_STATUSES
from tests.test_auth_sessions import no_baseline


def test_providers_choices_and_copied_retry_keys_stay_in_workspace(db_url):
    from app.repository.auth_sessions import SessionRepository

    async def scenario():
        async with create_pool(db_url) as pool:
            template = await CatalogRepository(pool).ensure_version(
                "Dentist", list(INITIAL_STATUSES), template_version=1
            )
            sessions = SessionRepository(pool, initializer=no_baseline)
            a = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            b = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            access_a = await sessions.resolve(a.token.get_secret_value())
            access_b = await sessions.resolve(b.token.get_secret_value())
            repo_a, repo_b = (
                ProviderRepository(pool, access_a),
                ProviderRepository(pool, access_b),
            )
            key = uuid4()
            request = CreateProviderRequest(
                creation_request_id=key,
                name="Synthetic A",
                provider_type_id=template.id,
                checklist_template_id=template.checklist_template_id,
                template_fingerprint=template.template_fingerprint,
                additional_requirements=[
                    {"name": "Private synthetic row", "status": "Outstanding"}
                ],
            )
            pa = await repo_a.create_from_template(
                request, initial_status="Outstanding"
            )
            pb = await repo_b.create_from_template(
                request.model_copy(update={"name": "Synthetic B"}),
                initial_status="Outstanding",
            )
            assert pa.id != pb.id
            assert [p.id for p in await repo_a.list_providers()] == [pa.id]
            with pytest.raises(RecordNotFound):
                await repo_b.get_provider(pa.id)
            private_a = next(
                r for r in pa.requirements if r.name == "Private synthetic row"
            )
            private_b = next(
                r for r in pb.requirements if r.name == "Private synthetic row"
            )
            assert (
                private_a.requirement_definition_id
                != private_b.requirement_definition_id
            )
            choice = StatusChoiceRequest(
                operation_id=uuid4(),
                scope="global",
                label="Waiting on synthetic review",
            )
            await StatusChoiceRepository(pool, access_a).add(choice, "manager")
            assert (
                "Waiting on synthetic review"
                in (await repo_a.list_provider_types())[0].global_statuses
            )
            assert (
                "Waiting on synthetic review"
                not in (await repo_b.list_provider_types())[0].global_statuses
            )
            with pytest.raises(RecordNotFound):
                await StatusChoiceRepository(pool, access_b).get(choice.operation_id)
            await StatusChoiceRepository(pool, access_b).add(choice, "manager")

    asyncio.run(scenario())
