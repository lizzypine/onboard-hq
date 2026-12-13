"""Immutable normalized progress evidence on a caller-owned connection."""

import hashlib
import json
from datetime import UTC, date, datetime
from typing import Any

from app.assistant_models import ProgressCapture, ProgressEvidence, QuestionPlan
from app.models import StoredProvider
from app.qa_models import ClaimDraft, SavedProgressCitation
from app.repository.knowledge_reads import Conn, row
from app.repository.status_choices import hydrate_status_choices
from db.queries import fetch_provider

HISTORY_LIMIT = 50
HISTORY_CHAR_LIMIT = 24000
HISTORY = """
SELECT 'update' AS kind,u.id,u.created_at AS at,
    to_jsonb(u) || jsonb_build_object('suggestions',COALESCE((
        SELECT jsonb_agg(to_jsonb(s) || jsonb_build_object('decision',to_jsonb(d)-'comment') ORDER BY s.id)
        FROM suggestions s LEFT JOIN review_decisions d ON d.suggestion_id=s.id
        WHERE s.update_id=u.id AND s.provider_id=u.provider_id
    ),'[]'::jsonb)) AS data
FROM updates u WHERE u.provider_id=%(provider_id)s
UNION ALL
SELECT 'review',d.id,d.reviewed_at,
    (to_jsonb(d)-'comment') || jsonb_build_object('requirement_id',s.requirement_id,
        'update_id',s.update_id,'original_text',u.original_text,
        'processing_state',u.processing_state,'supporting_text',s.supporting_text,
        'proposed_status',s.proposed_status,'proposed_date',s.proposed_date)
FROM review_decisions d JOIN suggestions s ON s.id=d.suggestion_id
JOIN updates u ON u.id=s.update_id AND u.provider_id=s.provider_id
WHERE s.provider_id=%(provider_id)s
UNION ALL
SELECT 'edit',e.id,e.created_at,to_jsonb(e)-'comment'
FROM checklist_edits e WHERE e.provider_id=%(provider_id)s
"""


def _serialized(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


async def _fingerprint(conn: Conn, provider: StoredProvider) -> str:
    history = await row(
        conn,
        """SELECT md5(COALESCE(string_agg(md5(to_jsonb(h)::text),''
            ORDER BY at DESC,kind,id DESC),'')) AS digest FROM ("""
        + HISTORY.replace("%(provider_id)s", "%s")
        + ") h",
        (provider.id, provider.id, provider.id),
    )
    profile = provider.model_dump(mode="json")
    profile["requirements"] = sorted(profile["requirements"], key=lambda r: r["id"])
    # Preserve fingerprints written before custom vocabulary was captured.
    for requirement in profile["requirements"]:
        if requirement["status_choice_id"] is None:
            del requirement["status_choice_id"]
    return hashlib.sha256(
        _serialized([profile, history["digest"]]).encode()
    ).hexdigest()


def _profile_evidence(provider: StoredProvider) -> list[ProgressEvidence]:
    result = [
        ProgressEvidence(
            id=1,
            kind="provider",
            label="Captured provider profile",
            text=(
                f"Provider: {provider.name}\nProvider type: {provider.provider_type}\n"
                f"Proposed start date: {provider.proposed_start_date or 'Not set'}\n"
                f"Archived at: {provider.archived_at or 'Not archived'}"
            ),
        )
    ]
    for requirement in provider.requirements:
        result.append(
            ProgressEvidence(
                id=len(result) + 1,
                kind="requirement",
                requirement_id=requirement.id,
                label=requirement.name,
                text=(
                    f"Requirement: {requirement.name}\nSaved status: {requirement.status}\n"
                    f"Expected completion date: {requirement.scheduled_date or 'Not set'}\n"
                    f"Deadline: {requirement.deadline or 'Not set'}\nVersion: {requirement.version}"
                ),
            )
        )
    return result


def _history_evidence(item: dict[str, Any], position: int) -> ProgressEvidence:
    data, kind = item["data"], item["kind"]
    shared = {"id": position, "kind": kind, "created_at": item["at"]}
    if kind == "update":
        suggestions = data["suggestions"]
        states = [
            (s["decision"] or {}).get("outcome", "unreviewed") for s in suggestions
        ]
        review_state = data["processing_state"]
        if review_state == "completed":
            review_state = states[0] if len(set(states)) == 1 else "unreviewed"
        attribution = None
        if data["processing_state"] == "completed":
            if not suggestions or (
                len(suggestions) == 1 and review_state == "unreviewed"
            ):
                attribution = data["original_text"]
            elif len(suggestions) == 1 and review_state in {"approved", "corrected"}:
                support = suggestions[0]["supporting_text"]
                if support and support in data["original_text"]:
                    attribution = support
        return ProgressEvidence(
            **shared,
            label=f"Saved update #{item['id']}",
            update_id=item["id"],
            requirement_id=suggestions[0]["requirement_id"]
            if len(suggestions) == 1
            else None,
            review_state=review_state,
            attribution_text=attribution,
            text=(
                f"Original update: {data['original_text']}\n"
                f"Analysis state: {data['processing_state']}\n"
                f"Review state: {review_state}\n"
                "Reported suggestions and their review decisions (not authoritative current progress): "
                + _serialized(suggestions)
            ),
        )
    if kind == "review":
        support = data["supporting_text"]
        attribution = (
            support
            if data["outcome"] in {"approved", "corrected"}
            and support
            and support in data["original_text"]
            else None
        )
        return ProgressEvidence(
            **shared,
            label=f"Simulated Manager review #{item['id']}",
            requirement_id=data["requirement_id"],
            update_id=data["update_id"],
            suggestion_id=data["suggestion_id"],
            review_id=item["id"],
            review_state=data["outcome"],
            attribution_text=attribution,
            text=(
                f"Original update: {data['original_text']}\n"
                f"Supporting text: {data['supporting_text']}\n"
                f"Analysis state: {data['processing_state']}\n"
                f"Simulated Manager decision: {data['outcome']}\n"
                f"Previous status: {data['previous_status']}\n"
                f"Previous expected completion date: {data['previous_scheduled_date']}\n"
                f"Applied status: {data['applied_status']}\n"
                f"Applied expected completion date: {data['applied_scheduled_date']}"
            ),
        )
    return ProgressEvidence(
        **shared,
        label=f"Simulated Manager checklist edit #{item['id']}",
        requirement_id=data["requirement_id"],
        edit_id=item["id"],
        review_state="saved",
        text="Simulated Manager direct checklist edit: " + _serialized(data),
    )


async def _supplied_history(
    conn: Conn, provider_id: int, start: int
) -> tuple[list[ProgressEvidence], bool]:
    events = await (
        await conn.execute(
            "SELECT * FROM (" + HISTORY + ") h ORDER BY at DESC,kind,id DESC LIMIT 51",
            {"provider_id": provider_id},
        )
    ).fetchall()
    result: list[ProgressEvidence] = []
    remaining = HISTORY_CHAR_LIMIT
    truncated = len(events) > HISTORY_LIMIT
    for item in events[:HISTORY_LIMIT]:
        if not remaining:
            truncated = True
            break
        evidence = _history_evidence(item, start + len(result))
        if len(evidence.text) > remaining:
            evidence.text = evidence.text[:remaining]
            evidence.attribution_text = None
            evidence.clipped = True
            truncated = True
        remaining -= len(evidence.text)
        result.append(evidence)
    return result, truncated


async def read_progress(
    conn: Conn, provider: StoredProvider, as_of: date
) -> ProgressCapture:
    """Build bounded request-local evidence inside a coherent read transaction."""
    provider = await hydrate_status_choices(conn, provider)
    evidence = _profile_evidence(provider)
    history, truncated = await _supplied_history(conn, provider.id, len(evidence) + 1)
    return ProgressCapture(
        provider=provider,
        captured_at=datetime.now(UTC),
        as_of=as_of,
        evidence=[*evidence, *history],
        history_truncated=truncated,
        fingerprint=await _fingerprint(conn, provider),
    )


async def progress_changed(
    conn: Conn, capture: ProgressCapture, as_of: date, *, workspace_id: int
) -> bool:
    current = await hydrate_status_choices(
        conn, await fetch_provider(conn, capture.provider.id, workspace_id=workspace_id)
    )
    return (
        as_of != capture.as_of
        or await _fingerprint(conn, current) != capture.fingerprint
    )


async def capture_progress(
    conn: Conn, run_id: int, provider: StoredProvider, as_of: date
) -> ProgressCapture:
    """Capture only under the provider lock held by the request-claim transaction."""
    capture = await read_progress(conn, provider, as_of)
    provider, evidence = capture.provider, capture.evidence
    truncated, fingerprint = capture.history_truncated, capture.fingerprint
    saved = await row(
        conn,
        """INSERT INTO qa_progress_snapshots(run_id,provider_id,creation_request_id,
            checklist_template_id,template_version,name,provider_type,proposed_start_date,
            archived_at,as_of,history_truncated,fingerprint)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING captured_at,monitoring_rules_version""",
        (
            run_id,
            provider.id,
            provider.creation_request_id,
            provider.checklist_template_id,
            provider.template_version,
            provider.name,
            provider.provider_type,
            provider.proposed_start_date,
            provider.archived_at,
            as_of,
            truncated,
            fingerprint,
        ),
    )
    for requirement in provider.requirements:
        await conn.execute(
            """INSERT INTO qa_progress_requirements(run_id,requirement_id,provider_id,
            checklist_template_id,requirement_definition_id,name,status,scheduled_date,deadline,version,status_choice_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                run_id,
                requirement.id,
                requirement.provider_id,
                requirement.checklist_template_id,
                requirement.requirement_definition_id,
                requirement.name,
                requirement.status,
                requirement.scheduled_date,
                requirement.deadline,
                requirement.version,
                requirement.status_choice_id,
            ),
        )
    for item in evidence:
        await conn.execute(
            """INSERT INTO qa_progress_evidence(run_id,position,provider_id,kind,text,label,
            requirement_id,update_id,suggestion_id,review_id,edit_id,created_at,review_state,attribution_text,clipped)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                run_id,
                item.id,
                provider.id,
                item.kind,
                item.text,
                item.label,
                item.requirement_id,
                item.update_id,
                item.suggestion_id,
                item.review_id,
                item.edit_id,
                item.created_at,
                item.review_state,
                item.attribution_text,
                item.clipped,
            ),
        )
    return ProgressCapture(
        provider=provider,
        captured_at=saved["captured_at"],
        as_of=as_of,
        evidence=evidence,
        history_truncated=truncated,
        fingerprint=fingerprint,
        monitoring_rules_version=saved["monitoring_rules_version"],
    )


async def load_progress(
    conn: Conn, run_id: int, as_of: date, *, workspace_id: int
) -> ProgressCapture | None:
    captured = await (
        await conn.execute(
            "SELECT q.* FROM qa_progress_snapshots q JOIN providers p ON p.id=q.provider_id WHERE run_id=%s AND p.workspace_id=%s", (run_id, workspace_id)
        )
    ).fetchone()
    if captured is None:
        return None
    requirements = await (
        await conn.execute(
            """SELECT requirement_id AS id,provider_id,checklist_template_id,requirement_definition_id,
        name,status,scheduled_date,deadline,version,status_choice_id FROM qa_progress_requirements
        WHERE run_id=%s ORDER BY name,requirement_id""",
            (run_id,),
        )
    ).fetchall()
    provider = StoredProvider.model_validate(
        {
            **{
                key: captured[key]
                for key in (
                    "creation_request_id",
                    "checklist_template_id",
                    "template_version",
                    "name",
                    "provider_type",
                    "proposed_start_date",
                    "archived_at",
                )
            },
            "id": captured["provider_id"],
            "requirements": requirements,
        }
    )
    rows = await (
        await conn.execute(
            """SELECT position AS id,kind,text,label,requirement_id,update_id,suggestion_id,
        review_id,edit_id,created_at,review_state,attribution_text,clipped FROM qa_progress_evidence WHERE run_id=%s ORDER BY position""",
            (run_id,),
        )
    ).fetchall()
    current = await hydrate_status_choices(
        conn, await fetch_provider(conn, provider.id, workspace_id=workspace_id)
    )
    fingerprint = await _fingerprint(conn, current)
    return ProgressCapture(
        provider=provider,
        captured_at=captured["captured_at"],
        as_of=captured["as_of"],
        evidence=[ProgressEvidence(**item) for item in rows],
        history_truncated=captured["history_truncated"],
        fingerprint=captured["fingerprint"],
        outdated=(
            as_of != captured["as_of"]
            or fingerprint != captured["fingerprint"]
            or captured["monitoring_rules_version"] != "2"
        ),
        monitoring_rules_version=captured["monitoring_rules_version"],
    )


async def save_plan(
    conn: Conn, run_id: int, plan: QuestionPlan, model: str | None
) -> None:
    await conn.execute(
        """INSERT INTO qa_question_plans(run_id,scope,reason,responsibility_requested,model)
        VALUES (%s,%s,%s,%s,%s)""",
        (run_id, plan.scope, plan.reason, plan.responsibility_requested, model),
    )


async def load_plan(conn: Conn, run_id: int) -> QuestionPlan | None:
    saved = await (
        await conn.execute(
            "SELECT scope,reason,responsibility_requested FROM qa_question_plans WHERE run_id=%s",
            (run_id,),
        )
    ).fetchone()
    return QuestionPlan(**saved) if saved is not None else None


async def save_progress_citations(
    conn: Conn, run_id: int, claims: list[ClaimDraft]
) -> None:
    for claim_position, claim in enumerate(claims, 1):
        for position, citation in enumerate(claim.progress_citations, 1):
            await conn.execute(
                """INSERT INTO qa_progress_citations(run_id,claim_position,position,evidence_position,
                quote,quote_start,quote_end) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (
                    run_id,
                    claim_position,
                    position,
                    citation.evidence_id,
                    citation.quote,
                    citation.start,
                    citation.end,
                ),
            )


async def load_progress_citations(
    conn: Conn, run_id: int
) -> dict[int, list[SavedProgressCitation]]:
    rows = await (
        await conn.execute(
            """SELECT c.claim_position,c.evidence_position AS evidence_id,c.quote,
        c.quote_start AS start,c.quote_end AS end,e.kind,e.label,e.requirement_id,
        e.update_id,e.suggestion_id,e.review_id,e.edit_id,e.created_at,e.review_state
        FROM qa_progress_citations c JOIN qa_progress_evidence e
        ON e.run_id=c.run_id AND e.position=c.evidence_position WHERE c.run_id=%s
        ORDER BY c.claim_position,c.position""",
            (run_id,),
        )
    ).fetchall()
    citations: dict[int, list[SavedProgressCitation]] = {}
    for saved in rows:
        position = saved.pop("claim_position")
        citations.setdefault(position, []).append(SavedProgressCitation(**saved))
    return citations
