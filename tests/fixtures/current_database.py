"""Configure test catalogs without assigning database-generated IDs in fixtures."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import psycopg

from app.database import create_pool
from app.repository.catalog import CatalogRepository
from app.repository.providers import ProviderRepository
from tests.auth_fixtures import operator_access
from tests.database import configured_test_url


def provider_type_id(name="Dentist", *, url=None):
    with psycopg.connect(url or configured_test_url()) as conn:
        row = conn.execute(
            "SELECT id FROM provider_types WHERE lower(btrim(name))=lower(btrim(%s))",
            (name,),
        ).fetchone()
        assert row is not None
        return row[0]


def configure_catalog(name, requirements, version=1, *, url=None):
    async def configure():
        async with create_pool(url or configured_test_url()) as pool:
            return await CatalogRepository(pool).ensure_version(
                name, requirements, template_version=version
            )

    return run_async(configure)


def run_async(factory):
    """Playwright sync tests already own a running loop; isolate async DB work."""
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(lambda: asyncio.run(factory())).result()


def catalog_preview(type_id=None):
    """Supply real preview metadata to creation inputs, including invalid-input tests."""

    async def read():
        async with create_pool(configured_test_url()) as pool:
            return await ProviderRepository(pool, operator_access(pool)).list_provider_types()

    kinds = run_async(read)
    selected = next(
        (kind for kind in kinds if kind.id == type_id), next(iter(kinds), None)
    )
    if selected is None:
        return {"id": 1, "checklist_template_id": 1, "template_fingerprint": "0" * 64}
    return selected.model_dump()
