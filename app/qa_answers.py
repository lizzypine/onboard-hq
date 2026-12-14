"""Assemble temporary cited answers from validated, request-local evidence."""

from datetime import UTC, datetime

from app.qa_context import QuestionCapture
from app.qa_models import (
    AnswerDraft,
    QuestionAnswer,
    SavedCitation,
    SavedClaim,
    SavedProgressCitation,
)
from app.rules.knowledge import JURISDICTION

HISTORICAL_WARNING = (
    "This answer used earlier approved guidance. Ask again for current guidance."
)


def _claims(capture: QuestionCapture, draft: AnswerDraft) -> list[SavedClaim]:
    passages = {
        entry.chunk.id: entry.chunk
        for entry in capture.retrieved
        if entry.context_order is not None
    }
    versions = (
        {version.id: version for version in capture.corpus.versions}
        if capture.corpus
        else {}
    )
    evidence = (
        {item.id: item for item in capture.progress.evidence}
        if capture.progress
        else {}
    )
    claims = []
    for claim in draft.claims:
        citations = []
        for ref in claim.citations:
            chunk = passages[ref.chunk_id]
            version = versions[chunk.version_id]
            doc = version.document
            citations.append(
                SavedCitation(
                    chunk_id=chunk.id,
                    version_id=version.id,
                    document_id=doc.id,
                    source_key=doc.source_key,
                    source_title=doc.title,
                    source_kind=doc.source_kind,
                    publisher=doc.publisher,
                    original_url=doc.original_url,
                    stated_revision=version.stated_revision,
                    source_checksum=version.checksum,
                    retrieved_at=version.retrieved_at,
                    reviewed_at=version.reviewed_at,
                    effective_from=version.effective_from,
                    effective_to=version.effective_to,
                    section=chunk.section,
                    page=chunk.page,
                    char_start=chunk.char_start + ref.start,
                    char_end=chunk.char_start + ref.end,
                    quote=ref.quote,
                )
            )
        progress = []
        for progress_ref in claim.progress_citations:
            item = evidence[progress_ref.evidence_id]
            progress.append(
                SavedProgressCitation(
                    **progress_ref.model_dump(),
                    **item.model_dump(
                        include={
                            "kind",
                            "label",
                            "requirement_id",
                            "update_id",
                            "suggestion_id",
                            "review_id",
                            "edit_id",
                            "created_at",
                            "review_state",
                        }
                    ),
                )
            )
        claims.append(
            SavedClaim(
                text=claim.text, citations=citations, progress_citations=progress
            )
        )
    return claims


def build_answer(
    capture: QuestionCapture,
    draft: AnswerDraft | None,
    generation_model: str | None,
    *,
    outdated: bool,
    progress_outdated: bool,
    guidance_unavailable: bool,
) -> QuestionAnswer:
    scope = capture.plan.scope if capture.plan else None
    progress_scope = scope in {"onboarding", "mixed"}
    outdated = outdated and scope != "onboarding"
    return QuestionAnswer(
        **capture.request.model_dump(),
        provider_name=capture.provider.name,
        provider_type=capture.provider_type,
        requirement_name=capture.requirement_name,
        topic_hint=capture.topic_hint,
        jurisdiction=JURISDICTION,
        as_of=capture.as_of,
        state="completed" if draft else "failed",
        outcome=draft.outcome if draft else "service_unavailable",
        claims=_claims(capture, draft) if draft else [],
        explanation=draft.explanation if draft else None,
        missing_facts=draft.missing_facts if draft else None,
        conflict_explanation=draft.conflict_explanation if draft else None,
        failure_message=None
        if draft
        else (
            "Ask AI is temporarily unavailable. Please try again in a minute."
            if capture.request.mode == "unified"
            else "Licensing guidance is temporarily unavailable."
        ),
        corpus_revision=capture.revision,
        embedding_space=capture.space,
        generation_model=generation_model,
        created_at=capture.created_at,
        completed_at=datetime.now(UTC),
        outdated=outdated,
        historical_source_warning=HISTORICAL_WARNING if outdated else None,
        evidence_scope=scope,
        progress_captured_at=capture.progress.captured_at if capture.progress else None,
        progress_outdated=progress_outdated and progress_scope,
        history_truncated=capture.progress.history_truncated
        if capture.progress
        else False,
        guidance_unavailable=guidance_unavailable,
    )
