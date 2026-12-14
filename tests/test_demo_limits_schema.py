"""Operational demo tables enforce scope and lease integrity without question data."""

import shutil

import psycopg
import pytest

from tests.database import ROOT, disposable_database, migrate_test_database
from tests.demo_fixtures import demo_control_exists
from tests.fixtures.legacy_database import dbmate


def test_initial_demo_control_fails_closed():
    with disposable_database() as url:
        migrate_test_database(url)
        with psycopg.connect(url) as conn:
            assert demo_control_exists(conn), "Shared demo control is missing"
            assert conn.execute("SELECT enabled,generation FROM auth_demo_control").fetchone() == (False, 1)


def test_schema_rejects_owner_usage_and_duplicate_demo_slots(db_url):
    with psycopg.connect(db_url) as conn:
        assert demo_control_exists(conn), "Shared demo schema is missing"
        owner = conn.execute("SELECT id FROM workspaces WHERE kind='permanent'").fetchone()[0]
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute("INSERT INTO demo_usage(workspace_id) VALUES (%s)", (owner,))
        workspace = conn.execute("INSERT INTO workspaces(kind) VALUES ('demo') RETURNING id").fetchone()[0]
        conn.execute("INSERT INTO demo_usage(workspace_id) VALUES (%s)", (workspace,))
        conn.execute("UPDATE demo_ai_slots SET workspace_id=%s,leased_until=clock_timestamp()+interval '2 minutes' WHERE slot_id=1", (workspace,))
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("UPDATE demo_ai_slots SET workspace_id=%s,leased_until=clock_timestamp()+interval '2 minutes' WHERE slot_id=2", (workspace,))
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("UPDATE demo_usage SET providers_count=-1 WHERE workspace_id=%s", (workspace,))
        conn.execute("DELETE FROM workspaces WHERE id=%s", (workspace,))
        assert conn.execute("SELECT count(*) FROM demo_usage").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM demo_ai_slots WHERE workspace_id IS NOT NULL").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM demo_ai_slots").fetchone() == (4,)


def test_upgrade_preserves_owner_and_rejects_generation_zero(tmp_path):
    migrations = tmp_path / "before-demo-limits"
    migrations.mkdir()
    for source in sorted((ROOT / "db/migrations").glob("*.sql")):
        if source.name < "20261213000100":
            shutil.copy(source, migrations / source.name)
    with disposable_database() as url:
        result = dbmate(url, "up", migrations=migrations)
        assert result.returncode == 0, result.stderr
        with psycopg.connect(url) as conn:
            owner_ws = conn.execute("SELECT id FROM workspaces WHERE kind='permanent'").fetchone()[0]
            owner = conn.execute("INSERT INTO owner_accounts(username,password_hash,workspace_id) VALUES ('synthetic.owner','synthetic-hash',%s) RETURNING id", (owner_ws,)).fetchone()[0]
            demo = conn.execute("INSERT INTO workspaces(kind) VALUES ('demo') RETURNING id").fetchone()[0]
            for scope, kind, account, token in [(owner_ws, "permanent", owner, bytes([1]) * 32), (demo, "demo", None, bytes([2]) * 32)]:
                conn.execute("INSERT INTO auth_sessions(workspace_id,workspace_kind,owner_account_id,credential_version,token_digest,expires_at) VALUES (%s,%s,%s,%s,%s,clock_timestamp()+interval '8 hours')", (scope, kind, account, 1 if account else None, token))
            before = conn.execute("SELECT id,context_id,workspace_id,token_digest FROM auth_sessions ORDER BY id").fetchall()
        result = dbmate(url, "up")
        assert result.returncode == 0, result.stderr
        with psycopg.connect(url) as conn:
            assert demo_control_exists(conn), "Upgrade did not install demo protection"
            assert conn.execute("SELECT id,context_id,workspace_id,token_digest FROM auth_sessions ORDER BY id").fetchall() == before
            assert conn.execute("SELECT workspace_kind,demo_generation FROM auth_sessions ORDER BY id").fetchall() == [("permanent", None), ("demo", 0)]
            assert conn.execute("SELECT enabled,generation FROM auth_demo_control").fetchone() == (False, 1)
