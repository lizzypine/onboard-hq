"""Runtime grants allow real workflows and deny database administration."""

import asyncio
from uuid import uuid4

import psycopg
import pytest

from tests.app_role_fixtures import GRANTS, local_app_role
from tests.test_assistant import (
    test_progress_without_guidance_or_embeddings_is_temporary as progress_scenario,
)
from tests.test_checklist_edits import (
    test_deadline_only_edit_and_date_clearing_update_saved_monitoring as edit_scenario,
)
from tests.test_comments import (
    test_comment_only_is_durable_retryable_and_does_not_change_values as comment_scenario,
)
from tests.test_knowledge import (
    test_source_roles_and_draft_retry as licensing_scenario,
)
from tests.test_knowledge import (
    test_supersede_withdraw_retain_original_and_retry_receipt as publication_scenario,
)
from tests.test_provider_creation import (
    test_catalog_and_creation_copy_the_selected_template as creation_scenario,
)
from tests.test_provider_lifecycle import (
    test_archive_restore_preserves_entire_graph_and_original_checklist as lifecycle_scenario,
)
from tests.test_qa import (
    test_exact_citation_response_and_retained_source_survive_withdrawal as citation_scenario,
)
from tests.test_reviews import (
    test_only_manager_can_apply_saved_suggestion as review_scenario,
)
from tests.test_status_choices import (
    test_only_manager_can_create_and_retry_choice as choice_scenario,
)


def test_app_grants_refuse_administrator_role(db_url):
    with local_app_role(db_url, administrator=True) as admin:
        with pytest.raises(psycopg.errors.RaiseException, match="administrator"):
            admin.execute(GRANTS.read_text())
        admin.rollback()
        assert not admin.execute(
            "SELECT has_table_privilege('onboard_hq_app','public.providers','SELECT')"
        ).fetchone()[0]


def test_app_grants_refuse_missing_role(db_url):
    with psycopg.connect(db_url, autocommit=True) as admin:
        with pytest.raises(
            psycopg.errors.RaiseException, match="Create the restricted"
        ):
            admin.execute(GRANTS.read_text())
        admin.rollback()


def test_app_grants_are_idempotent(db_url, app_role_url):
    with psycopg.connect(db_url, autocommit=True) as admin:
        admin.execute(GRANTS.read_text())
    with psycopg.connect(app_role_url) as conn:
        assert conn.execute("SELECT current_user").fetchone()[0] == "onboard_hq_app"
        assert conn.execute("SELECT count(*) FROM providers").fetchone()[0] == 0


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE public.unexpected_runtime_table(id integer)",
        "CREATE SCHEMA unexpected_runtime_schema",
        "CREATE ROLE unexpected_runtime_role",
        "ALTER TABLE providers ADD COLUMN unexpected integer",
        "TRUNCATE providers",
        "DELETE FROM template_requirements",
        "INSERT INTO provider_types(name) VALUES ('Unexpected')",
        "UPDATE owner_accounts SET password_hash='changed'",
        "UPDATE auth_demo_control SET enabled=false",
        "UPDATE suggestions SET proposed_status='Changed'",
        "UPDATE suggestions SET id=DEFAULT WHERE false",
        "UPDATE provider_types SET id=DEFAULT WHERE false",
        "UPDATE requirement_definitions SET id=DEFAULT WHERE false",
        "INSERT INTO knowledge_documents(source_key,title,source_kind,publisher) VALUES ('unreviewed','Unreviewed','internal','Synthetic')",
        "INSERT INTO embedding_spaces(model,version,dimensions) VALUES ('unexpected','1',1536)",
        "UPDATE knowledge_state SET active_space_id=active_space_id",
        "SELECT * FROM schema_migrations",
        "SELECT * FROM qa_runs",
        "INSERT INTO qa_progress_snapshots(run_id) VALUES (1)",
        "SELECT setval('public.providers_id_seq',1)",
    ],
)
def test_app_role_denies_non_runtime_operations(app_role_url, statement):
    with (
        psycopg.connect(app_role_url) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute(statement)


def test_app_role_has_no_access_to_future_tables(db_url, app_role_url):
    with psycopg.connect(db_url, autocommit=True) as admin:
        admin.execute("CREATE TABLE public.future_runtime_test(id integer)")
        try:
            with (
                psycopg.connect(app_role_url) as conn,
                pytest.raises(psycopg.errors.InsufficientPrivilege),
            ):
                conn.execute("SELECT * FROM public.future_runtime_test")
        finally:
            admin.execute("DROP TABLE public.future_runtime_test")


def test_restricted_role_provider_creation(restricted_client, seeded_provider):
    creation_scenario(restricted_client, seeded_provider)


def test_lock_grants_preserve_catalog_names(app_role_url, seeded_provider):
    with psycopg.connect(app_role_url) as conn:
        for table in ("provider_types", "requirement_definitions"):
            with (
                pytest.raises(psycopg.errors.RaiseException, match="immutable"),
                conn.transaction(),
            ):
                conn.execute(f"UPDATE {table} SET name='Changed'")


def test_restricted_role_review(restricted_client, seeded_provider, extraction_model):
    review_scenario(restricted_client, seeded_provider, extraction_model)


def test_restricted_role_comments(restricted_client, seeded_provider):
    comment_scenario(restricted_client, seeded_provider, "manager")


def test_restricted_role_licensing_draft(restricted_client):
    licensing_scenario(restricted_client)


def test_restricted_role_licensing_publication(restricted_client, db_url):
    publication_scenario(restricted_client, db_url)


def test_restricted_role_checklist_edit(restricted_client, seeded_provider):
    edit_scenario(restricted_client, seeded_provider)


@pytest.mark.parametrize("scoped", [False, True])
def test_restricted_role_status_choice(restricted_client, seeded_provider, scoped):
    choice_scenario(restricted_client, seeded_provider, scoped)


def test_restricted_role_sessions_admission_and_cleanup(
    app_role_url, db_url, seeded_provider
):
    from app.auth_models import VerifiedLogin
    from app.database import create_pool
    from app.repository.auth_accounts import OwnerAccountRepository
    from app.repository.auth_sessions import SessionRepository
    from app.repository.demo_admission import release_demo_ai, reserve_demo_ai
    from app.repository.workspaces import scoped_connection
    from app.rules.auth import AuthenticationRequired
    from app.session_cleanup import cleanup_expired

    async def scenario():
        async with create_pool(db_url) as admin_pool:
            owner = await OwnerAccountRepository(admin_pool).create("owner", "hash")
        async with create_pool(app_role_url) as pool:
            sessions = SessionRepository(pool)
            issued = await sessions.replace(
                VerifiedLogin(
                    kind="permanent",
                    owner_account_id=owner.id,
                    workspace_id=owner.workspace_id,
                    credential_version=1,
                ),
                None,
                "anonymous",
            )
            access = await sessions.resolve(issued.token.get_secret_value())
            assert (await sessions.info(access)).kind == "permanent"
            await sessions.logout(access)
            with pytest.raises(AuthenticationRequired):
                await sessions.resolve(issued.token.get_secret_value())
            demo = await sessions.replace(VerifiedLogin(kind="demo"), None, "anonymous")
            demo_access = await sessions.resolve(demo.token.get_secret_value())
            async with scoped_connection(pool, demo_access) as conn:
                lease = await reserve_demo_ai(conn, demo_access)
            assert lease is not None
            assert await release_demo_ai(pool, lease)
            await sessions.logout(demo_access)
            with pytest.raises(AuthenticationRequired):
                await sessions.resolve(demo.token.get_secret_value())
            expired = await sessions.replace(
                VerifiedLogin(kind="demo"), None, "anonymous"
            )
            expired_access = await sessions.resolve(expired.token.get_secret_value())
            with psycopg.connect(db_url) as admin:
                admin.execute(
                    "UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours', expires_at=clock_timestamp()-interval '1 hour' WHERE id=%s",
                    (expired_access.session_id,),
                )
            result = await cleanup_expired(pool)
            assert result.demo_workspaces == 1
            with psycopg.connect(db_url) as admin:
                assert admin.execute(
                    "SELECT id FROM providers WHERE id=%s", (seeded_provider.id,)
                ).fetchone()

    asyncio.run(scenario())


def test_app_grants_refuse_public_legacy_access(db_url):
    with local_app_role(db_url) as admin:
        admin.execute("GRANT SELECT ON public.qa_runs TO PUBLIC")
        try:
            with pytest.raises(
                psycopg.errors.RaiseException, match="unexpected effective"
            ):
                admin.execute(GRANTS.read_text())
            admin.rollback()
        finally:
            admin.execute("REVOKE SELECT ON public.qa_runs FROM PUBLIC")


def test_restricted_role_progress_qa(restricted_client, seeded_provider, db_url):
    progress_scenario(restricted_client, seeded_provider, db_url)


def test_restricted_role_licensing_citations(restricted_client, seeded_provider):
    citation_scenario(restricted_client, seeded_provider)


def test_restricted_role_lifecycle(
    restricted_client, seeded_provider, extraction_model
):
    lifecycle_scenario(restricted_client, seeded_provider, extraction_model)


def test_app_role_inspection_queries(db_url, app_role_url):
    with psycopg.connect(db_url) as admin:
        cursor = admin.execute((GRANTS.parent / "inspect_app_role.sql").read_text())
        identity = cursor.fetchone()
        assert identity[1:9] == (
            "onboard_hq_app",
            True,
            False,
            False,
            False,
            False,
            False,
            [],
        )
        assert cursor.nextset()
        columns = [column.name for column in cursor.description]
        rows = {
            row[0]: dict(zip(columns, row, strict=True)) for row in cursor.fetchall()
        }
        assert rows["requirements"]["updatable_columns"] == [
            "status",
            "scheduled_date",
            "deadline",
            "version",
        ]
        assert not rows["requirements"]["can_update_all_columns"]
        assert not rows["schema_migrations"]["can_select"]
        assert cursor.nextset()
        assert all(not row[2] for row in cursor.fetchall())


@pytest.mark.parametrize(
    "grant",
    [
        "UPDATE(password_hash) ON public.owner_accounts TO PUBLIC",
        "SELECT(id) ON public.qa_runs TO PUBLIC",
        "INSERT(id) ON public.qa_runs TO PUBLIC",
        "UPDATE(id) ON public.qa_runs TO PUBLIC",
        "UPDATE ON SEQUENCE public.providers_id_seq TO PUBLIC",
        "USAGE ON SEQUENCE public.owner_accounts_id_seq TO PUBLIC",
        "SELECT ON public.providers TO onboard_hq_app WITH GRANT OPTION",
        "UPDATE(status) ON public.requirements TO onboard_hq_app WITH GRANT OPTION",
    ],
)
def test_app_grants_refuse_excess_effective_permissions(db_url, grant):
    with local_app_role(db_url) as admin:
        admin.execute("GRANT " + grant)
        try:
            with pytest.raises(
                psycopg.errors.RaiseException, match="unexpected effective"
            ):
                admin.execute(GRANTS.read_text())
            admin.rollback()
        finally:
            admin.rollback()
            privilege, target = grant.split(" TO ")
            recipient = target.split(" WITH ")[0]
            admin.execute("REVOKE " + privilege + " FROM " + recipient)


def test_inspection_reveals_column_only_legacy_access(db_url, app_role_url):
    with psycopg.connect(db_url) as admin:
        admin.execute(
            "GRANT SELECT(id), INSERT(id), REFERENCES(id) ON public.qa_runs TO onboard_hq_app"
        )
        admin.execute(
            "GRANT SELECT(id) ON public.qa_runs TO onboard_hq_app WITH GRANT OPTION"
        )
        cursor = admin.execute((GRANTS.parent / "inspect_app_role.sql").read_text())
        assert cursor.nextset()
        columns = [column.name for column in cursor.description]
        rows = {
            row[0]: dict(zip(columns, row, strict=True)) for row in cursor.fetchall()
        }
        assert not rows["qa_runs"]["can_select"]
        assert rows["qa_runs"]["selectable_columns"] == ["id"]
        assert rows["qa_runs"]["insertable_columns"] == ["id"]
        assert rows["qa_runs"]["referenceable_columns"] == ["id"]
        assert rows["qa_runs"]["grantable_column_privileges"] == ["id: SELECT"]


def test_restricted_role_http_demo_login_and_quotas(
    app_role_url, seeded_provider, monkeypatch
):
    from tests.auth_fixtures import authenticated_client

    with authenticated_client(monkeypatch, app_role_url) as signed_in:
        providers = signed_in.get("/providers")
        assert providers.status_code == 200
        provider_id = providers.json()[0]["id"]
        provider = signed_in.get(f"/providers/{provider_id}").json()
        requirement_id = provider["requirements"][0]["id"]
        comment = signed_in.post(
            f"/providers/{provider_id}/requirements/{requirement_id}/comments",
            json={
                "operation_id": str(uuid4()),
                "comment": "Synthetic staff follow-up.",
            },
        )
        assert comment.status_code == 201, comment.text
        choice = signed_in.post(
            "/status-choices",
            headers={"X-Demo-Role": "manager"},
            json={
                "operation_id": str(uuid4()),
                "label": "Awaiting synthetic response",
                "scope": "global",
            },
        )
        assert choice.status_code == 201, choice.text
