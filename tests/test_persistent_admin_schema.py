"""Two bounded permanent identities preserve the existing shared workspace."""

import json
import shutil
from uuid import uuid4

import psycopg
import pytest

from tests.database import ROOT, disposable_database, migrate_test_database
from tests.fixtures.legacy_database import dbmate, migrate_legacy, seed_legacy_graph
from tests.test_provider_additions_upgrade import stored_rows

VERSION = "20261215000100"


def account(conn, kind, username):
    return conn.execute(
        """INSERT INTO owner_accounts(account_kind,username,password_hash,workspace_id)
        SELECT %s,%s,'synthetic-hash',id FROM workspaces WHERE kind='permanent'
        RETURNING id,workspace_id""",
        (kind, username),
    ).fetchone()


def test_two_named_slots_share_one_permanent_workspace(db_url):
    with psycopg.connect(db_url) as conn:
        primary = account(conn, "primary", "lizzypine")
        admin = account(conn, "persistent_demo_admin", "demo-persistent-storage")
        assert primary[0] != admin[0] and primary[1] == admin[1]
        assert conn.execute("SELECT count(*) FROM owner_accounts").fetchone() == (2,)
        assert conn.execute("SELECT count(*) FROM workspaces WHERE kind='permanent'").fetchone() == (1,)
        for kind, name in [("primary", "another"), ("persistent_demo_admin", "demo-persistent-storage")]:
            with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
                account(conn, kind, name)


@pytest.mark.parametrize("kind,name", [
    ("unknown", "another"), ("primary", "demo-persistent-storage"),
    ("persistent_demo_admin", "another"),
])
def test_account_kind_and_reserved_name_must_match(db_url, kind, name):
    with psycopg.connect(db_url) as conn:
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            account(conn, kind, name)
        assert conn.execute("SELECT count(*) FROM owner_accounts").fetchone() == (0,)


def test_account_kind_is_immutable_but_password_reset_is_allowed(db_url):
    with psycopg.connect(db_url) as conn:
        primary = account(conn, "primary", "lizzypine")
        # A second trigger makes kind immutability independent of name constraints.
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("UPDATE owner_accounts SET account_kind='persistent_demo_admin' WHERE id=%s", (primary[0],))
        conn.execute("UPDATE owner_accounts SET password_hash='changed-hash',credential_version=2 WHERE id=%s", (primary[0],))
        assert conn.execute("SELECT id,workspace_id,password_hash,credential_version FROM owner_accounts").fetchone() == (*primary, "changed-hash", 2)


def previous_migrations(directory):
    directory.mkdir()
    for source in (ROOT / "db/migrations").glob("*.sql"):
        if source.name < VERSION:
            shutil.copy(source, directory / source.name)
    return directory


def test_upgrade_preserves_existing_account_session_and_saved_history(tmp_path):
    migrations = previous_migrations(tmp_path / "previous")
    with disposable_database() as url:
        migrate_legacy(url)
        seed_legacy_graph(url)
        assert dbmate(url, "up", migrations=migrations).returncode == 0
        with psycopg.connect(url) as conn:
            original = conn.execute(
                """INSERT INTO owner_accounts(username,password_hash,workspace_id,credential_version)
                SELECT 'lizzypine','unchanged-synthetic-hash',id,7 FROM workspaces WHERE kind='permanent'
                RETURNING id,username,password_hash,workspace_id,credential_version"""
            ).fetchone()
            conn.execute(
                """INSERT INTO auth_sessions(workspace_id,workspace_kind,owner_account_id,credential_version,token_digest,expires_at)
                VALUES (%s,'permanent',%s,7,%s,clock_timestamp()+interval '1 hour')""",
                (original[3], original[0], uuid4().bytes + uuid4().bytes),
            )
            sessions = conn.execute("SELECT * FROM auth_sessions ORDER BY id").fetchall()
        history = stored_rows(url)
        migrate_test_database(url)
        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT id,username,password_hash,workspace_id,credential_version FROM owner_accounts").fetchone() == original
            assert conn.execute("SELECT account_kind FROM owner_accounts").fetchone() == ("primary",)
            assert conn.execute("SELECT * FROM auth_sessions ORDER BY id").fetchall() == sessions
        upgraded = stored_rows(url, historical=history)
        migrated_account = json.loads(upgraded["owner_accounts"][0])
        assert migrated_account.pop("account_kind") == "primary"
        migrated_account["singleton"] = True
        upgraded["owner_accounts"] = [json.dumps(migrated_account, sort_keys=True)]
        assert upgraded == history


def test_upgrade_refuses_conflicting_reserved_identity_without_rewriting_it(tmp_path):
    migrations = previous_migrations(tmp_path / "previous")
    with disposable_database() as url:
        assert dbmate(url, "up", migrations=migrations).returncode == 0
        with psycopg.connect(url) as conn:
            original = conn.execute(
                """INSERT INTO owner_accounts(username,password_hash,workspace_id)
                SELECT 'demo-persistent-storage','unchanged-hash',id FROM workspaces WHERE kind='permanent'
                RETURNING id,username,password_hash,workspace_id"""
            ).fetchone()
        assert dbmate(url, "up").returncode != 0
        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT id,username,password_hash,workspace_id FROM owner_accounts").fetchone() == original
            assert conn.execute("SELECT count(*) FROM schema_migrations WHERE version=%s", (VERSION,)).fetchone() == (0,)


def test_downgrade_refuses_when_persistent_administrator_exists():
    with disposable_database() as url:
        migrate_test_database(url)
        with psycopg.connect(url) as conn:
            primary = account(conn, "primary", "lizzypine")
            admin = account(conn, "persistent_demo_admin", "demo-persistent-storage")
        assert dbmate(url, "down").returncode != 0
        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT id,workspace_id FROM owner_accounts ORDER BY id").fetchall() == [primary, admin]
            assert conn.execute("SELECT count(*) FROM schema_migrations WHERE version=%s", (VERSION,)).fetchone() == (1,)


def test_primary_only_downgrade_and_reapply_preserve_account():
    with disposable_database() as url:
        migrate_test_database(url)
        with psycopg.connect(url) as conn:
            original = account(conn, "primary", "lizzypine")
        assert dbmate(url, "down").returncode == 0
        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT id,workspace_id,singleton FROM owner_accounts").fetchone() == (*original, True)
        migrate_test_database(url)
        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT id,workspace_id,account_kind FROM owner_accounts").fetchone() == (*original, "primary")
