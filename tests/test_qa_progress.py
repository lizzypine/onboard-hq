"""Retained unified-question evidence against disposable PostgreSQL."""

import asyncio
from datetime import date, timedelta
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

from app.assistant_models import QuestionPlan
from app.qa_models import ClaimDraft, ProgressCitationRef
from app.repository import lock_provider
from tests.auth_fixtures import workspace_id

AS_OF = date(2026, 11, 29)


def test_clipped_history_cannot_establish_a_handoff(db_url, seeded_provider):
    async def check():
        from app.repository.qa_progress import capture_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            await lock_provider(conn, seeded_provider.id, workspace_id=await workspace_id(conn))
            await add_update(
                conn,
                seeded_provider.id,
                "Sam in HR is waiting for the drug screening result. "
                + "x" * 25000
                + " Actually, Sam has no role in this.",
            )
            run = await new_run(conn, seeded_provider)
            capture = await capture_progress(conn, run, seeded_provider, AS_OF)
            source = next(e for e in capture.evidence if e.kind == "update")
            assert capture.history_truncated and source.clipped
            assert source.attribution_text is None

    asyncio.run(check())


async def new_run(conn, provider, mode="unified"):
    record = await (
        await conn.execute(
            """INSERT INTO qa_runs(request_id,provider_id,provider_type_id,provider_name,
            provider_type,jurisdiction,question,as_of,corpus_revision,embedding_space_id,mode)
            SELECT %s,p.id,c.provider_type_id,p.name,%s,'HI','What remains?',%s,0,
            s.active_space_id,%s FROM providers p
            JOIN checklist_templates c ON c.id=p.checklist_template_id
            CROSS JOIN knowledge_state s WHERE p.id=%s RETURNING id""",
            (uuid4(), provider.provider_type, AS_OF, mode, provider.id),
        )
    ).fetchone()
    return record["id"]


async def add_update(
    conn, provider_id, text="HR is waiting for Sam's form.", state="completed"
):
    result = await (
        await conn.execute(
            """INSERT INTO updates(request_id,provider_id,original_text,processing_state,message,
            failure_category) VALUES (%s,%s,%s,%s,'',%s) RETURNING id""",
            (uuid4(), provider_id, text, state, "model" if state == "failed" else None),
        )
    ).fetchone()
    return result["id"]


def test_progress_capture_preserves_profile_and_complete_checklist(
    db_url, seeded_provider
):
    async def check():
        from app.repository.qa_progress import capture_progress, load_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            await lock_provider(conn, seeded_provider.id, workspace_id=await workspace_id(conn))
            run = await new_run(conn, seeded_provider)
            captured = await capture_progress(conn, run, seeded_provider, AS_OF)
            assert captured.provider == seeded_provider
            assert {
                e.requirement_id for e in captured.evidence if e.kind == "requirement"
            } == {r.id for r in seeded_provider.requirements}
            assert len({e.id for e in captured.evidence}) == len(captured.evidence)
            assert not captured.history_truncated
            assert not captured.outdated
            assert await load_progress(conn, run, AS_OF, workspace_id=await workspace_id(conn)) == captured
            await conn.execute(
                "UPDATE requirements SET status='Completed',version=version+1 WHERE id=%s",
                (seeded_provider.requirements[0].id,),
            )
            saved = await load_progress(conn, run, AS_OF, workspace_id=await workspace_id(conn))
            assert saved.outdated
            assert saved.provider == seeded_provider
            assert saved.evidence == captured.evidence
            assert (await load_progress(conn, run, AS_OF + timedelta(days=1), workspace_id=await workspace_id(conn))).outdated

    asyncio.run(check())


def test_legacy_run_has_no_progress_snapshot_or_plan(db_url, seeded_provider):
    async def check():
        from app.repository.qa_progress import load_plan, load_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            run = await new_run(conn, seeded_provider)
            assert await load_progress(conn, run, AS_OF, workspace_id=await workspace_id(conn)) is None
            assert await load_plan(conn, run) is None

    asyncio.run(check())


def test_history_keeps_review_state_actual_event_time_and_provider_scope(
    db_url, seeded_provider
):
    async def check():
        from app.repository.qa_progress import capture_progress, load_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            requirement = seeded_provider.requirements[0]
            update_id = await add_update(conn, seeded_provider.id)
            suggestion = await (
                await conn.execute(
                    """INSERT INTO suggestions(update_id,requirement_id,provider_id,requirement_version,
                proposed_status,supporting_text) VALUES (%s,%s,%s,0,'Completed','Sam will send the form.') RETURNING id""",
                    (update_id, requirement.id, seeded_provider.id),
                )
            ).fetchone()
            review = await (
                await conn.execute(
                    """INSERT INTO review_decisions(suggestion_id,outcome,previous_status,reviewer_role,reviewed_at)
                    VALUES (%s,'rejected','Outstanding','manager',now()+interval '1 day') RETURNING id,reviewed_at""",
                    (suggestion["id"],),
                )
            ).fetchone()
            await add_update(conn, seeded_provider.id, "Failed extraction", "failed")
            await add_update(
                conn, seeded_provider.id, "Unfinished extraction", "processing"
            )
            run = await new_run(conn, seeded_provider)
            captured = await capture_progress(conn, run, seeded_provider, AS_OF)
            events = [
                e for e in captured.evidence if e.kind in {"update", "review", "edit"}
            ]
            assert events[0].kind == "review"
            assert events[0].created_at == review["reviewed_at"]
            assert events[0].review_id == review["id"]
            assert events[0].review_state == "rejected"
            assert "Sam will send the form." in events[0].text
            assert "rejected" in next(
                e.text
                for e in events
                if e.update_id == update_id and e.kind == "update"
            )
            assert {"failed", "processing"} <= {e.review_state for e in events}
            await add_update(conn, seeded_provider.id, "A new saved update")
            assert (await load_progress(conn, run, AS_OF, workspace_id=await workspace_id(conn))).outdated

    asyncio.run(check())


@pytest.mark.parametrize(
    "texts,want_count", [(["report"] * 52, 50), (["x" * 13000] * 3, 2)]
)
def test_supplied_history_is_bounded_and_marks_omissions(
    db_url, seeded_provider, texts, want_count
):
    async def check():
        from app.repository.qa_progress import capture_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            for text in texts:
                await add_update(conn, seeded_provider.id, text)
            run = await new_run(conn, seeded_provider)
            captured = await capture_progress(conn, run, seeded_provider, AS_OF)
            history = [e for e in captured.evidence if e.kind == "update"]
            assert len(history) == want_count
            assert sum(len(e.text) for e in history) <= 24000
            assert captured.history_truncated

    asyncio.run(check())


def test_plan_and_progress_citations_survive_terminal_answer(db_url, seeded_provider):
    async def check():
        from app.repository.qa_progress import (
            capture_progress,
            load_plan,
            load_progress_citations,
            save_plan,
            save_progress_citations,
        )

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            run = await new_run(conn, seeded_provider)
            captured = await capture_progress(conn, run, seeded_provider, AS_OF)
            plan = QuestionPlan(scope="onboarding", responsibility_requested=True)
            await save_plan(conn, run, plan, "synthetic-planner")
            assert await load_plan(conn, run) == plan
            evidence = next(e for e in captured.evidence if e.kind == "requirement")
            claim = ClaimDraft(
                text="The saved requirement remains outstanding.",
                progress_citations=[
                    ProgressCitationRef(
                        evidence_id=evidence.id,
                        quote=evidence.text,
                        start=0,
                        end=len(evidence.text),
                    )
                ],
            )
            await conn.execute(
                "INSERT INTO qa_claims(run_id,position,text) VALUES (%s,1,%s)",
                (run, claim.text),
            )
            await save_progress_citations(conn, run, [claim])
            await conn.execute(
                "UPDATE qa_runs SET state='completed',outcome='supported',completed_at=now(),guidance_unavailable=true WHERE id=%s",
                (run,),
            )
            citations = await load_progress_citations(conn, run)
            assert citations[1][0].quote == evidence.text
            assert citations[1][0].requirement_id == evidence.requirement_id
            assert citations[1][0].kind == "requirement"
            for query in [
                "UPDATE qa_progress_snapshots SET history_truncated=true WHERE run_id=%s",
                "DELETE FROM qa_progress_requirements WHERE run_id=%s",
                "UPDATE qa_progress_evidence SET text='forged' WHERE run_id=%s",
                "DELETE FROM qa_question_plans WHERE run_id=%s",
                "DELETE FROM qa_progress_citations WHERE run_id=%s",
                "UPDATE qa_runs SET guidance_unavailable=false WHERE id=%s",
            ]:
                with pytest.raises(psycopg.Error):
                    async with conn.transaction():
                        await conn.execute(query, (run,))
            with pytest.raises(psycopg.Error):
                async with conn.transaction():
                    await save_plan(conn, run, plan, None)
            await conn.execute(
                "DELETE FROM providers WHERE id=%s", (seeded_provider.id,)
            )
            assert await load_plan(conn, run) is None
            assert await load_progress_citations(conn, run) == {}

    asyncio.run(check())


def test_progress_citations_reject_forged_spans_and_other_run_evidence(
    db_url, seeded_provider
):
    async def check():
        from app.repository.qa_progress import capture_progress, save_progress_citations

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            run = await new_run(conn, seeded_provider)
            captured = await capture_progress(conn, run, seeded_provider, AS_OF)
            await conn.execute(
                "INSERT INTO qa_claims(run_id,position,text) VALUES (%s,1,'Saved progress')",
                (run,),
            )
            item = captured.evidence[0]
            for reference in [
                ProgressCitationRef(
                    evidence_id=item.id, quote="forged", start=0, end=6
                ),
                ProgressCitationRef(evidence_id=999999, quote="x", start=0, end=1),
            ]:
                claim = ClaimDraft(
                    text="Saved progress", progress_citations=[reference]
                )
                with pytest.raises(psycopg.Error):
                    async with conn.transaction():
                        await save_progress_citations(conn, run, [claim])
            with pytest.raises(psycopg.Error):
                async with conn.transaction():
                    await conn.execute(
                        "UPDATE qa_runs SET state='completed',outcome='supported',completed_at=now() WHERE id=%s",
                        (run,),
                    )
            other = await new_run(conn, seeded_provider)
            with pytest.raises(psycopg.Error):
                async with conn.transaction():
                    await conn.execute(
                        """INSERT INTO qa_progress_evidence(run_id,provider_id,position,kind,text,label,requirement_id)
                        VALUES (%s,%s,1,'requirement','forged','forged',%s)""",
                        (other, seeded_provider.id, seeded_provider.requirements[0].id),
                    )

    asyncio.run(check())


async def other_provider(conn, provider):
    inserted = await (
        await conn.execute(
            """INSERT INTO providers(creation_request_id,name,checklist_template_id,workspace_id)
        VALUES (%s,'Dr. Other Synthetic',%s,(SELECT id FROM workspaces WHERE kind='permanent')) RETURNING id""",
            (uuid4(), provider.checklist_template_id),
        )
    ).fetchone()
    await conn.execute(
        """INSERT INTO requirements(provider_id,checklist_template_id,requirement_definition_id,status)
        SELECT %s,checklist_template_id,requirement_definition_id,status FROM requirements WHERE provider_id=%s""",
        (inserted["id"], provider.id),
    )
    from db.queries import fetch_provider

    return await fetch_provider(conn, inserted["id"], workspace_id=await workspace_id(conn))


def test_progress_rejects_cross_provider_profile_requirement_and_history(
    db_url, seeded_provider
):
    async def check():
        from app.repository.qa_progress import capture_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            other = await other_provider(conn, seeded_provider)
            outsider_update = await add_update(
                conn, other.id, "Other provider's private synthetic note"
            )
            run = await new_run(conn, seeded_provider)
            with pytest.raises(psycopg.Error):
                async with conn.transaction():
                    await capture_progress(conn, run, other, AS_OF)
            captured = await capture_progress(conn, run, seeded_provider, AS_OF)
            assert all("Other provider's" not in e.text for e in captured.evidence)
            cases = [
                ("requirement", other.requirements[0].id, None),
                ("update", None, outsider_update),
            ]
            for kind, requirement_id, update_id in cases:
                with pytest.raises(psycopg.Error):
                    async with conn.transaction():
                        await conn.execute(
                            """INSERT INTO qa_progress_evidence(run_id,provider_id,position,kind,text,label,
                            requirement_id,update_id,created_at,review_state)
                            VALUES (%s,%s,999,%s,'forged','forged',%s,%s,%s,%s)""",
                            (
                                run,
                                seeded_provider.id,
                                kind,
                                requirement_id,
                                update_id,
                                captured.captured_at if kind == "update" else None,
                                "unreviewed" if kind == "update" else None,
                            ),
                        )

    asyncio.run(check())


def test_direct_edit_history_retains_before_after_versions_and_actual_time(
    db_url, seeded_provider
):
    async def check():
        from app.repository.qa_progress import capture_progress, load_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            requirement = seeded_provider.requirements[0]
            run = await new_run(conn, seeded_provider)
            await capture_progress(conn, run, seeded_provider, AS_OF)
            record = await (
                await conn.execute(
                    """INSERT INTO checklist_edits(operation_id,provider_id,requirement_id,expected_version,
                resulting_version,previous_status,applied_status,reviewer_role,created_at)
                VALUES (%s,%s,%s,0,1,'Outstanding','Completed','manager','2026-12-01T18:30:00Z')
                RETURNING id,created_at""",
                    (uuid4(), seeded_provider.id, requirement.id),
                )
            ).fetchone()
            assert (await load_progress(conn, run, AS_OF, workspace_id=await workspace_id(conn))).outdated
            next_run = await new_run(conn, seeded_provider)
            capture = await capture_progress(conn, next_run, seeded_provider, AS_OF)
            edit = next(e for e in capture.evidence if e.kind == "edit")
            assert edit.edit_id == record["id"]
            assert edit.created_at == record["created_at"]
            assert edit.requirement_id == requirement.id
            assert '"previous_status": "Outstanding"' in edit.text
            assert '"applied_status": "Completed"' in edit.text
            assert '"resulting_version": 1' in edit.text
            assert "Simulated Manager" in edit.text

    asyncio.run(check())


def test_omitted_old_history_changes_also_make_capture_outdated(
    db_url, seeded_provider
):
    async def check():
        from app.repository.qa_progress import capture_progress, load_progress

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            oldest = await add_update(
                conn, seeded_provider.id, "Originally unfinished", "processing"
            )
            for _ in range(51):
                await add_update(conn, seeded_provider.id)
            run = await new_run(conn, seeded_provider)
            captured = await capture_progress(conn, run, seeded_provider, AS_OF)
            assert oldest not in {e.update_id for e in captured.evidence}
            await conn.execute(
                "UPDATE updates SET processing_state='completed' WHERE id=%s", (oldest,)
            )
            loaded = await load_progress(conn, run, AS_OF, workspace_id=await workspace_id(conn))
            assert loaded.outdated
            assert loaded.evidence == captured.evidence

    asyncio.run(check())


def test_unified_answer_can_cite_more_than_twelve_full_checklist_claims(
    db_url, seeded_provider
):
    async def check():
        from app.repository.qa_progress import capture_progress, save_progress_citations

        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            run = await new_run(conn, seeded_provider)
            capture = await capture_progress(conn, run, seeded_provider, AS_OF)
            evidence = capture.evidence[0]
            claims = [
                ClaimDraft(
                    text=f"Captured fact {position}",
                    progress_citations=[
                        ProgressCitationRef(
                            evidence_id=evidence.id,
                            quote=evidence.text,
                            start=0,
                            end=len(evidence.text),
                        )
                    ],
                )
                for position in range(1, 14)
            ]
            for position, claim in enumerate(claims, 1):
                await conn.execute(
                    "INSERT INTO qa_claims(run_id,position,text) VALUES (%s,%s,%s)",
                    (run, position, claim.text),
                )
            await save_progress_citations(conn, run, claims)
            with pytest.raises(psycopg.errors.CheckViolation):
                async with conn.transaction():
                    await conn.execute(
                        "INSERT INTO qa_claims(run_id,position,text) VALUES (%s,241,'Too many')",
                        (run,),
                    )
            await conn.execute(
                "UPDATE qa_runs SET state='completed',outcome='supported',completed_at=now() WHERE id=%s",
                (run,),
            )

    asyncio.run(check())


def test_legacy_answer_retains_twelve_claim_limit(db_url, seeded_provider):
    async def check():
        async with await psycopg.AsyncConnection.connect(
            db_url, row_factory=dict_row
        ) as conn:
            run = await new_run(conn, seeded_provider, mode="licensing")
            await conn.execute(
                "INSERT INTO qa_claims(run_id,position,text) VALUES (%s,13,'Excess legacy claim')",
                (run,),
            )
            with pytest.raises(psycopg.Error, match="Licensing.*12"):
                async with conn.transaction():
                    await conn.execute(
                        "UPDATE qa_runs SET state='completed',outcome='supported',completed_at=now() WHERE id=%s",
                        (run,),
                    )

    asyncio.run(check())
