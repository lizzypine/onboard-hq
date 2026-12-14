"""Public demo protections compose without retaining temporary questions."""

import asyncio
from uuid import uuid4

import psycopg
from psycopg import sql
from pydantic_ai.models.test import TestModel

from app.agent import build_agent
from app.assistant_agent import (
    build_progress_agent,
    build_question_planner,
    get_progress_agent_factory,
    get_question_planner_factory,
)
from app.auth_models import IssuedSession, VerifiedLogin
from app.database import create_pool
from app.generation import AgentConfigurationError
from app.main import get_agent_factory
from app.repository.auth_sessions import SessionRepository
from app.repository.demo_admission import release_demo_ai, reserve_demo_ai
from app.repository.demo_control import set_demo_enabled
from app.repository.workspaces import scoped_connection
from app.session_cleanup import drain_cleanup
from tests.assistant_fixtures import PlanningTestModel, ProgressTestModel
from tests.demo_fixtures import (
    demo_client,
    demo_counts,
    fill_demos,
    selected_demo_provider,
)
from tests.test_question_retention import QUESTION_TABLES


def install_progress_models(client):
    client.app.dependency_overrides[get_question_planner_factory] = lambda: (
        lambda: build_question_planner(PlanningTestModel())
    )
    client.app.dependency_overrides[get_progress_agent_factory] = lambda: (
        lambda: build_progress_agent(ProgressTestModel())
    )


def question_counts(url):
    with psycopg.connect(url) as conn:
        return {
            table: conn.execute(
                sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
            ).fetchone()[0]
            for table in QUESTION_TABLES
        }


def body(provider):
    return {
        "request_id": str(uuid4()),
        "provider_id": provider["id"],
        "question": "What remains in onboarding?",
        "mode": "unified",
    }


def test_question_admission_does_not_persist_question_records(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        install_progress_models(client)
        provider = selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        before = question_counts(db_url)
        response = client.post("/qa/ask", json=body(provider))
        assert response.status_code == 200, response.text
        answer = response.json()
        assert answer["outcome"] == "supported"
        assert answer["evidence_scope"] == "onboarding"
        assert answer["claims"] and answer["claims"][0]["progress_citations"]
        assert question_counts(db_url) == before
        with psycopg.connect(db_url) as conn:
            assert conn.execute(
                "SELECT ai_submissions FROM demo_usage WHERE workspace_id=%s",
                (workspace,),
            ).fetchone() == (1,)
            assert conn.execute(
                "SELECT count(*) FROM demo_ai_slots WHERE leased_until IS NOT NULL"
            ).fetchone() == (0,)


def test_ai_denial_rolls_back_new_update_and_matching_receipt_still_works(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        request = {
            "request_id": str(uuid4()),
            "provider_id": provider["id"],
            "update_text": "Synthetic administrative update.",
        }
        saved = client.post("/updates/analyze", json=request)
        assert saved.status_code == 200
        with psycopg.connect(db_url) as conn:
            conn.execute(
                "UPDATE demo_usage SET ai_submissions=20 WHERE workspace_id=%s",
                (workspace,),
            )
        before = demo_counts(db_url, workspace)
        denied = client.post(
            "/updates/analyze", json={**request, "request_id": str(uuid4())}
        )
        assert denied.status_code == 429
        assert denied.json()["code"] == "demo_ai_allowance"
        assert demo_counts(db_url, workspace) == before
        assert client.post("/updates/analyze", json=request).json() == saved.json()
        assert (
            client.post(
                "/updates/analyze",
                json={**request, "update_text": "Different synthetic input."},
            ).status_code
            == 409
        )
        assert demo_counts(db_url, workspace) == before
        assert all(count == 0 for count in question_counts(db_url).values())


def test_new_operational_tables_have_only_aggregate_lease_and_digest_fields(db_url):
    expected = {
        "auth_demo_control": {"singleton", "enabled", "generation"},
        "demo_usage": {
            "workspace_id",
            "workspace_kind",
            "providers_count",
            "updates_count",
            "comments_count",
            "edits_count",
            "choices_count",
            "ai_submissions",
            "ai_minute_count",
            "ai_minute_start",
        },
        "demo_ai_slots": {
            "slot_id",
            "workspace_id",
            "lease_generation",
            "leased_until",
        },
        "demo_challenge_claims": {"token_digest", "expires_at"},
    }
    with psycopg.connect(db_url) as conn:
        for table, columns in expected.items():
            actual = {
                row[0]
                for row in conn.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s",
                    (table,),
                )
            }
            assert actual == columns
        assert conn.execute("SELECT count(*) FROM demo_ai_slots").fetchone() == (4,)


def test_capacity_replacement_cleanup_revocation_and_stale_release_compose(
    db_url, seeded_provider
):
    async def scenario():
        async with create_pool(db_url) as one, create_pool(db_url) as two:
            sessions = SessionRepository(one)
            initial = await sessions.replace(
                VerifiedLogin(kind="demo"), None, "anonymous"
            )
            expired = await sessions.replace(
                VerifiedLogin(kind="demo"), None, "anonymous"
            )
            prior = await sessions.resolve(initial.token.get_secret_value())
            old_access = await sessions.resolve(expired.token.get_secret_value())
            async with scoped_connection(one, old_access, demo_write=True) as conn:
                old_lease = await reserve_demo_ai(conn, old_access)
            with psycopg.connect(db_url) as conn:
                fill_demos(conn, 48)
                conn.execute(
                    "UPDATE auth_sessions SET created_at=clock_timestamp()-interval '9 hours',expires_at=clock_timestamp()-interval '1 hour' WHERE workspace_id=%s",
                    (old_access.workspace_id,),
                )
            results = await asyncio.wait_for(
                asyncio.gather(
                    sessions.replace(
                        VerifiedLogin(kind="demo"), prior, str(prior.context_id)
                    ),
                    drain_cleanup(two),
                    set_demo_enabled(one, enabled=False),
                    return_exceptions=True,
                ),
                10,
            )
            from app.rules.auth import AuthenticationRequired, SessionChanged

            assert isinstance(
                results[0], (IssuedSession, AuthenticationRequired, SessionChanged)
            )
            assert not isinstance(results[2], BaseException)
            assert not isinstance(results[1], BaseException)
            with psycopg.connect(db_url) as conn:
                assert (
                    conn.execute(
                        "SELECT count(*) FROM workspaces WHERE kind='demo'"
                    ).fetchone()[0]
                    <= 50
                )
                assert conn.execute(
                    "SELECT count(*) FROM providers WHERE id=%s", (seeded_provider.id,)
                ).fetchone() == (1,)
            await drain_cleanup(two)
            await set_demo_enabled(one, enabled=True)
            with psycopg.connect(db_url) as conn:
                assert conn.execute(
                    "SELECT count(*) FROM workspaces WHERE kind='demo'"
                ).fetchone() == (0,)
                conn.execute(
                    "UPDATE demo_ai_slots SET leased_until=clock_timestamp()-interval '1 second' WHERE slot_id=%s",
                    (old_lease.slot_id,),
                )
            fresh = await sessions.replace(
                VerifiedLogin(kind="demo"), None, "anonymous"
            )
            fresh_access = await sessions.resolve(fresh.token.get_secret_value())
            async with scoped_connection(one, fresh_access, demo_write=True) as conn:
                new_lease = await reserve_demo_ai(conn, fresh_access)
            assert new_lease.slot_id == old_lease.slot_id
            assert new_lease.generation > old_lease.generation
            assert await release_demo_ai(two, old_lease) is False
            assert await release_demo_ai(two, new_lease) is True

    asyncio.run(scenario())


def test_unavailable_answer_invites_manual_retry_without_guessing_cause(
    monkeypatch, db_url, seeded_provider
):
    with demo_client(monkeypatch, db_url) as client:

        def unavailable():
            raise AgentConfigurationError("private synthetic failure")

        client.app.dependency_overrides[get_question_planner_factory] = lambda: (
            unavailable
        )
        response = client.post("/qa/ask", json=body(selected_demo_provider(client)))
        assert response.status_code == 200
        answer = response.json()
        assert answer["outcome"] == "service_unavailable"
        assert (
            answer["failure_message"]
            == "Ask AI is temporarily unavailable. Please try again in a minute."
        )
        assert "database" not in answer["failure_message"].lower()
        assert "private synthetic failure" not in response.text


def test_owner_question_bypasses_exhausted_demo_and_all_four_busy_slots(
    monkeypatch, db_url, seeded_provider
):
    from fastapi.testclient import TestClient
    from pydantic import SecretStr

    from app.main import create_app
    from app.passwords import hash_owner_password
    from app.repository.auth_accounts import OwnerAccountRepository
    from tests.test_demo_auth import ORIGIN, sign_in

    monkeypatch.setenv("APP_ENV", "production")
    with demo_client(monkeypatch, db_url) as demo:
        demo_workspace = demo.get("/auth/session").json()["workspace_id"]

        async def prepare():
            async with create_pool(db_url) as pool:
                sessions = SessionRepository(pool)
                # Resolve the current demo via its authenticated server context,
                # then provision three more trusted synthetic sessions.
                accesses = []
                for _ in range(3):
                    issued = await sessions.replace(
                        VerifiedLogin(kind="demo"), None, "anonymous"
                    )
                    accesses.append(
                        await sessions.resolve(issued.token.get_secret_value())
                    )
                from app.auth_models import SessionAccess

                async with pool.connection() as conn:
                    row = await (
                        await conn.execute(
                            "SELECT id,context_id,workspace_id,demo_generation FROM auth_sessions WHERE workspace_id=%s",
                            (demo_workspace,),
                        )
                    ).fetchone()
                accesses.append(
                    SessionAccess(
                        session_id=row["id"],
                        context_id=row["context_id"],
                        workspace_id=demo_workspace,
                        kind="demo",
                        demo_generation=row["demo_generation"],
                    )
                )
                leases = []
                for access in accesses:
                    async with scoped_connection(pool, access, demo_write=True) as conn:
                        leases.append(await reserve_demo_ai(conn, access))
                await OwnerAccountRepository(pool).create(
                    "private.owner",
                    await hash_owner_password(SecretStr("synthetic owner passphrase")),
                )
                return leases

        leases = asyncio.run(prepare())
        with psycopg.connect(db_url) as conn:
            conn.execute(
                "UPDATE demo_usage SET ai_submissions=20 WHERE workspace_id=%s",
                (demo_workspace,),
            )
            before = conn.execute(
                "SELECT sum(ai_submissions) FROM demo_usage"
            ).fetchone()[0]
        before_questions = question_counts(db_url)
        with TestClient(create_app(), base_url=ORIGIN) as owner:
            result = sign_in(
                owner, username="private.owner", password="synthetic owner passphrase"
            )
            assert result.status_code == 200, result.text
            context = result.json()
            owner.headers.update(
                {
                    "Origin": ORIGIN,
                    "X-Onboard-Request": "1",
                    "X-Session-Context": context["context_id"],
                }
            )
            install_progress_models(owner)
            response = owner.post("/qa/ask", json=body({"id": seeded_provider.id}))
            assert response.status_code == 200, response.text
            assert response.json()["outcome"] == "supported"
        assert question_counts(db_url) == before_questions
        with psycopg.connect(db_url) as conn:
            assert conn.execute(
                "SELECT sum(ai_submissions) FROM demo_usage"
            ).fetchone() == (before,)
            assert conn.execute(
                "SELECT count(*) FROM demo_ai_slots WHERE leased_until>clock_timestamp()"
            ).fetchone() == (4,)

        async def release():
            async with create_pool(db_url) as pool:
                for lease in leases:
                    assert await release_demo_ai(pool, lease)

        asyncio.run(release())


def test_private_control_missing_singleton_returns_generic_error(db_url):
    from tests.test_demo_control_cli import command

    with psycopg.connect(db_url) as conn:
        conn.execute("DELETE FROM auth_demo_control")
    result = command(db_url, "disable")
    assert result.returncode == 1
    assert result.stdout.strip() == "Demo control is unavailable."
    assert "Traceback" not in result.stderr


def test_saved_review_with_comment_remains_available_at_every_demo_limit(
    monkeypatch, db_url, seeded_provider
):
    from tests.demo_fixtures import fill_resource

    with demo_client(monkeypatch, db_url) as client:
        provider = selected_demo_provider(client)
        workspace = client.get("/auth/session").json()["workspace_id"]
        for resource, limit in [
            ("edits", 100),
            ("comments", 100),
            ("choices", 30),
            ("providers", 10),
        ]:
            fill_resource(client, provider, resource, limit)
        model = TestModel(
            custom_output_args={
                "suggestions": [
                    {
                        "requirement": "Drug screening",
                        "proposed_status": "Completed",
                        "supporting_text": "Drug screening completed.",
                    }
                ],
                "ambiguities": [],
            }
        )
        client.app.dependency_overrides[get_agent_factory] = lambda: (
            lambda: build_agent(model)
        )
        saved = None
        for index in range(20):
            if index % 5 == 0:
                with psycopg.connect(db_url) as conn:
                    conn.execute(
                        "UPDATE demo_usage SET ai_minute_start=clock_timestamp()-interval '2 minutes' WHERE workspace_id=%s",
                        (workspace,),
                    )
            response = client.post(
                "/updates/analyze",
                json={
                    "request_id": str(uuid4()),
                    "provider_id": provider["id"],
                    "update_text": "Drug screening completed.",
                },
            )
            assert response.status_code == 200, response.text
            saved = saved or response.json()
        before = demo_counts(db_url, workspace)
        assert before["usage"] == (10, 20, 100, 100, 30)
        denied = client.post("/qa/ask", json=body(provider))
        assert (
            denied.status_code == 429 and denied.json()["code"] == "demo_ai_allowance"
        )
        reviewed = client.post(
            f"/suggestions/{saved['suggestions'][0]['id']}/review",
            json={
                "action": "approve",
                "comment": "Synthetic review after demo allowance exhaustion.",
            },
        )
        assert reviewed.status_code == 200, reviewed.text
        current = client.get(f"/providers/{provider['id']}").json()
        assert (
            next(r for r in current["requirements"] if r["name"] == "Drug screening")[
                "status"
            ]
            == "Completed"
        )
        assert demo_counts(db_url, workspace)["usage"] == before["usage"]
        with psycopg.connect(db_url) as conn:
            assert conn.execute(
                "SELECT status FROM requirements WHERE id=%s",
                (
                    next(
                        r.id
                        for r in seeded_provider.requirements
                        if r.name == "Drug screening"
                    ),
                ),
            ).fetchone() == ("Scheduled",)
