"""Real database ownership constraints; no model or application credentials."""

from contextlib import contextmanager
from uuid import uuid4

import psycopg
import pytest

from tests.database import disposable_database, migrate_test_database


@contextmanager
def migrated():
    with disposable_database() as url:
        migrate_test_database(url)
        with psycopg.connect(url) as conn:
            yield conn


def demo(conn):
    workspace = conn.execute(
        "INSERT INTO workspaces(kind) VALUES ('demo') RETURNING id"
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO auth_sessions(workspace_id,workspace_kind,token_digest,expires_at,demo_generation)
        VALUES (%s,'demo',%s,clock_timestamp()+interval '1 hour',1)""",
        (workspace, uuid4().bytes + uuid4().bytes),
    )
    return workspace


def template(conn):
    kind = conn.execute(
        "INSERT INTO provider_types(name) VALUES (%s) RETURNING id", (str(uuid4()),)
    ).fetchone()[0]
    return conn.execute(
        "INSERT INTO checklist_templates(provider_type_id,template_version) VALUES (%s,1) RETURNING id",
        (kind,),
    ).fetchone()[0]


def test_scoped_receipts_allow_same_uuid_in_independent_workspaces():
    with migrated() as conn:
        a, b = demo(conn), demo(conn)
        version, key = template(conn), uuid4()
        ids = []
        for workspace in (a, b):
            ids.append(
                conn.execute(
                    """INSERT INTO providers(workspace_id,creation_request_id,name,checklist_template_id)
                VALUES (%s,%s,'Synthetic provider',%s) RETURNING id""",
                    (workspace, key, version),
                ).fetchone()[0]
            )
        assert ids[0] != ids[1]
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute(
                """INSERT INTO providers(workspace_id,creation_request_id,name,checklist_template_id)
                VALUES (%s,%s,'Duplicate',%s)""",
                (a, key, version),
            )


def test_session_kind_and_owner_links_cannot_mismatch():
    with migrated() as conn:
        permanent = conn.execute(
            "SELECT id FROM workspaces WHERE kind='permanent'"
        ).fetchone()[0]
        owner = conn.execute(
            "INSERT INTO owner_accounts(username,password_hash,workspace_id) VALUES ('owner','synthetic-hash',%s) RETURNING id",
            (permanent,),
        ).fetchone()[0]
        a = demo(conn)
        with pytest.raises(psycopg.IntegrityError), conn.transaction():
            conn.execute(
                """INSERT INTO auth_sessions(workspace_id,workspace_kind,owner_account_id,token_digest,expires_at)
                VALUES (%s,'demo',%s,%s,clock_timestamp()+interval '1 hour')""",
                (a, owner, b"x" * 32),
            )
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute(
                "INSERT INTO owner_accounts(username,password_hash,workspace_id) VALUES ('second','synthetic-hash',%s)",
                (permanent,),
            )
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("INSERT INTO workspaces(kind) VALUES ('permanent')")


def test_private_definitions_cannot_enter_shared_templates_or_licensing_links():
    with migrated() as conn:
        a = demo(conn)
        definition = conn.execute(
            "INSERT INTO requirement_definitions(name,workspace_id) VALUES ('Private synthetic name',%s) RETURNING id",
            (a,),
        ).fetchone()[0]
        version = template(conn)
        with pytest.raises(psycopg.IntegrityError), conn.transaction():
            conn.execute(
                "INSERT INTO template_requirements VALUES (%s,%s)",
                (version, definition),
            )
        kind = conn.execute(
            "SELECT provider_type_id FROM checklist_templates WHERE id=%s", (version,)
        ).fetchone()[0]
        with pytest.raises(psycopg.IntegrityError), conn.transaction():
            conn.execute(
                "INSERT INTO requirement_knowledge_links VALUES (%s,%s,'licensing')",
                (kind, definition),
            )


def test_private_definition_and_child_owner_cannot_cross_workspaces():
    with migrated() as conn:
        a, b, version = demo(conn), demo(conn), template(conn)
        provider = conn.execute(
            """INSERT INTO providers(workspace_id,creation_request_id,name,checklist_template_id)
            VALUES (%s,%s,'Synthetic owner',%s) RETURNING id""",
            (a, uuid4(), version),
        ).fetchone()[0]
        definition = conn.execute(
            "INSERT INTO requirement_definitions(name,workspace_id) VALUES ('Private row',%s) RETURNING id",
            (b,),
        ).fetchone()[0]
        with pytest.raises(psycopg.IntegrityError), conn.transaction():
            conn.execute(
                "INSERT INTO requirements(provider_id,requirement_definition_id,status,initial_status) VALUES (%s,%s,'Outstanding','Outstanding')",
                (provider, definition),
            )
        with pytest.raises(psycopg.IntegrityError), conn.transaction():
            conn.execute(
                "INSERT INTO updates(workspace_id,request_id,provider_id,original_text,processing_state,message) VALUES (%s,%s,%s,'Synthetic','processing','Processing')",
                (b, uuid4(), provider),
            )


def test_auth_schema_has_no_permanent_write_default_or_default_account():
    with migrated() as conn:
        assert conn.execute("SELECT count(*) FROM owner_accounts").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM auth_sessions").fetchone() == (0,)
        assert conn.execute(
            """SELECT column_default FROM information_schema.columns WHERE table_schema='public'
            AND table_name='providers' AND column_name='workspace_id'"""
        ).fetchone() == (None,)


def test_permanent_session_requires_an_explicit_credential_version():
    with migrated() as conn:
        workspace = conn.execute("SELECT id FROM workspaces WHERE kind='permanent'").fetchone()[0]
        owner = conn.execute("INSERT INTO owner_accounts(username,password_hash,workspace_id) VALUES ('owner','synthetic',%s) RETURNING id", (workspace,)).fetchone()[0]
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("""INSERT INTO auth_sessions(workspace_id,workspace_kind,owner_account_id,credential_version,token_digest,expires_at)
                VALUES (%s,'permanent',%s,NULL,%s,clock_timestamp()+interval '1 hour')""", (workspace, owner, b'n' * 32))


def test_session_identity_cannot_move_and_leave_an_orphan_demo():
    with migrated() as conn:
        original = demo(conn)
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            replacement = conn.execute("INSERT INTO workspaces(kind) VALUES ('demo') RETURNING id").fetchone()[0]
            conn.execute("UPDATE auth_sessions SET workspace_id=%s WHERE workspace_id=%s", (replacement, original))
        assert conn.execute("SELECT workspace_id FROM auth_sessions WHERE workspace_id=%s", (original,)).fetchone() == (original,)
