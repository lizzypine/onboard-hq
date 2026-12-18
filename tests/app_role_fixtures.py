"""Restricted database logins on guarded disposable PostgreSQL only."""

from contextlib import contextmanager
from secrets import token_urlsafe
from urllib.parse import urlsplit

import psycopg
import pytest
from psycopg import sql

from app.database import create_pool
from app.main import app
from tests.database import APPLICATION_DATABASE_URL, ROOT, require_disposable_database

GRANTS = ROOT / "db/operations/grant_app_role.sql"
ROLE = "onboard_hq_app"


@contextmanager
def local_app_role(url, *, administrator=False):
    require_disposable_database(url, APPLICATION_DATABASE_URL)
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(
            "CREATE ROLE onboard_hq_app LOGIN "
            + ("CREATEDB" if administrator else "NOCREATEDB")
        )
        try:
            yield admin
        finally:
            admin.rollback()
            admin.execute("DROP OWNED BY onboard_hq_app")
            admin.execute("DROP ROLE onboard_hq_app")


@pytest.fixture
def app_role_url(db_url):
    with local_app_role(db_url) as admin:
        password = token_urlsafe(32)
        admin.execute(
            sql.SQL("ALTER ROLE onboard_hq_app PASSWORD {}").format(sql.Literal(password))
        )
        admin.execute(GRANTS.read_text())
        parsed = urlsplit(db_url)
        host = parsed.netloc.rsplit("@", 1)[-1]
        yield parsed._replace(netloc=f"{ROLE}:{password}@{host}").geturl()


@pytest.fixture
def restricted_client(client, app_role_url):
    async def replace_pool():
        pool = create_pool(app_role_url)
        await pool.open()
        previous = app.state.pool
        app.state.pool = pool
        return previous, pool

    previous, pool = client.portal.call(replace_pool)
    try:
        yield client
    finally:
        app.state.pool = previous
        client.portal.call(pool.close)
