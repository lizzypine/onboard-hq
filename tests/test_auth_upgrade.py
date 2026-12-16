"""Workspace migration preserves immutable historical records in place."""

import asyncio
import shutil

import psycopg

from app.auth_models import VerifiedLogin
from app.database import create_pool
from app.repository.auth_sessions import SessionRepository
from tests.auth_fixtures import run_private_cli
from tests.database import ROOT, disposable_database
from tests.demo_fixtures import enable_demo
from tests.fixtures.cutover import dump_database, restore_database
from tests.fixtures.legacy_database import dbmate, migrate_legacy, seed_legacy_graph
from tests.fixtures.preworkspace_database import initialize_preworkspace_history
from tests.test_provider_additions_upgrade import stored_rows


def test_upgrade_preserves_permanent_ids_and_history():
    with disposable_database() as url:
        migrate_legacy(url)
        graph = seed_legacy_graph(url)
        result = dbmate(url, "up")
        assert result.returncode == 0, result.stderr
        with psycopg.connect(url) as conn:
            owner = conn.execute(
                "SELECT id FROM workspaces WHERE kind='permanent'"
            ).fetchone()[0]
            provider = conn.execute(
                "SELECT id,workspace_id FROM providers WHERE creation_request_id=%s",
                (graph.provider_key,),
            ).fetchone()
            assert provider is not None and provider[1] == owner
            assert conn.execute(
                "SELECT workspace_id,resulting_version FROM checklist_edits"
            ).fetchone() == (owner, 7)
            assert conn.execute(
                "SELECT workspace_id,original_text FROM updates"
            ).fetchone() == (owner, "Drug screening completed")
            assert conn.execute("SELECT count(*) FROM owner_accounts").fetchone() == (
                0,
            )


def test_existing_database_backup_restore_owner_and_demo_cutover(tmp_path):
    migrations = tmp_path / "preworkspace"
    migrations.mkdir()
    for source in sorted((ROOT / "db/migrations").glob("*.sql")):
        if source.name < "20261212000100":
            shutil.copy(source, migrations / source.name)
    with disposable_database() as source, disposable_database() as restored:
        assert dbmate(source, "up", migrations=migrations).returncode == 0
        initialize_preworkspace_history(source)
        original = stored_rows(source)
        archive = tmp_path / "synthetic-before-auth.dump"
        dump_database(source, archive)
        restore_database(restored, archive)
        assert stored_rows(restored) == original
        assert dbmate(restored, "up").returncode == 0
        assert stored_rows(restored, historical=original) == original
        assert "Personal account created" in run_private_cli(restored, "create-owner", "synthetic.owner", "synthetic cutover password")
        enable_demo(restored)
        async def demo_roundtrip():
            async with create_pool(restored) as pool:
                sessions = SessionRepository(pool)
                issued = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
                await sessions.logout(await sessions.resolve(issued.token.get_secret_value()))
        asyncio.run(demo_roundtrip())
        assert stored_rows(restored, historical=original) == original
        status = dbmate(restored, "status")
        assert status.returncode == 0 and "Pending: 0" in status.stdout
        # Removing the account-slot extension preserves the primary account.
        assert dbmate(restored, "down").returncode == 0
        assert stored_rows(restored, historical=original) == original
        # The older public-demo-protection rollback remains guarded.
        assert dbmate(restored, "down").returncode != 0
        assert stored_rows(restored, historical=original) == original
