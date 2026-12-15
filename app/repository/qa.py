"""Coherent read-only evidence for one temporary question request."""

from datetime import UTC, date, datetime

from app.auth_models import WorkspaceAccess
from app.database import DatabasePool
from app.demo_models import is_demo
from app.knowledge_models import CorpusSnapshot
from app.qa_answers import build_answer
from app.qa_context import QuestionCapture
from app.qa_models import AnswerDraft, AskRequest, QuestionAnswer, RankedPassage
from app.qa_telemetry import traced_operation
from app.repository.knowledge_reads import (
    Conn,
    eligible_version_ids,
    row,
    snapshot_of,
    state,
)
from app.repository.qa_progress import progress_changed, read_progress
from app.repository.workspaces import scoped_connection
from app.retrieval import PATH_LIMIT, merge_paths
from app.rules.knowledge import JURISDICTION
from app.rules.qa import QuestionScopeError, mismatched_type, question_topics
from db.queries import fetch_provider


async def _provider_context(
    conn: Conn, request: AskRequest, type_id: int
) -> tuple[str | None, str | None]:
    if request.requirement_id is None:
        return None, None
    requirement = await (
        await conn.execute(
            """
            SELECT d.name,
                (SELECT min(l.topic) FROM requirement_knowledge_links l
                    WHERE l.provider_type_id=%s AND l.requirement_definition_id=d.id) AS topic
            FROM requirements r JOIN requirement_definitions d ON d.id=r.requirement_definition_id
            WHERE r.id=%s AND r.provider_id=%s
            """,
            (type_id, request.requirement_id, request.provider_id),
        )
    ).fetchone()
    if requirement is None:
        raise QuestionScopeError(
            "The requirement does not belong to the selected provider."
        )
    return requirement["name"], requirement["topic"]


class QARepository:
    def __init__(self, pool: DatabasePool, access: WorkspaceAccess):
        self.pool = pool
        self.access = access

    async def validate_access(self) -> None:
        async with scoped_connection(self.pool, self.access):
            pass

    async def preflight(self, request: AskRequest) -> None:
        async with scoped_connection(self.pool, self.access) as conn:
            provider = await fetch_provider(
                conn, request.provider_id, workspace_id=self.access.workspace_id
            )
            template = await row(
                conn,
                "SELECT provider_type_id FROM checklist_templates WHERE id=%s",
                (provider.checklist_template_id,),
            )
            await _provider_context(conn, request, template["provider_type_id"])

    async def validate_demo_access(self) -> None:
        """Recheck admission authority before each new billable demo stage."""
        if is_demo(self.access):
            await self.validate_access()

    @traced_operation("capture")
    async def capture(self, request: AskRequest, as_of: date) -> QuestionCapture:
        async with scoped_connection(
            self.pool, self.access, repeatable_read=True
        ) as conn:
            captured_at = datetime.now(UTC)
            provider = await fetch_provider(
                conn, request.provider_id, workspace_id=self.access.workspace_id
            )
            template = await row(
                conn,
                "SELECT provider_type_id FROM checklist_templates WHERE id=%s",
                (provider.checklist_template_id,),
            )
            name, topic = await _provider_context(
                conn, request, template["provider_type_id"]
            )
            types = await (
                await conn.execute("SELECT name FROM provider_types ORDER BY name")
            ).fetchall()
            mismatch = mismatched_type(
                request.question,
                provider.provider_type,
                dict.fromkeys(
                    ["Dentist", "Dental Hygienist", *(t["name"] for t in types)]
                ),
            )
            revision, space = await state(conn)
            topics = question_topics(request.question)
            versions = await eligible_version_ids(
                conn,
                provider.provider_type,
                JURISDICTION,
                as_of,
                topics=topics,
            )
            progress = (
                await read_progress(conn, provider, as_of)
                if request.mode == "unified"
                else None
            )
            return QuestionCapture(
                request=request,
                provider=provider,
                requirement_name=name,
                topic_hint=topic,
                topics=topics,
                revision=revision,
                space=space,
                version_ids=versions,
                mismatch=mismatch,
                as_of=as_of,
                created_at=captured_at,
                progress=progress,
            )

    async def corpus(self, capture: QuestionCapture) -> CorpusSnapshot:
        """Materialize retained content only when licensing evidence is needed."""
        async with scoped_connection(
            self.pool, self.access, repeatable_read=True
        ) as conn:
            return await snapshot_of(
                conn, capture.revision, capture.space, capture.version_ids
            )

    async def retrieve(
        self, corpus: CorpusSnapshot, question: str, vector: list[float]
    ) -> list[RankedPassage]:
        eligible_ids = [version.id for version in corpus.versions]
        async with scoped_connection(self.pool, self.access) as conn:
            keywords = await (
                await conn.execute(
                    """
                    WITH terms AS (
                      SELECT string_agg(quote_literal(word),' | ')::tsquery AS query
                      FROM unnest(tsvector_to_array(to_tsvector('english',%s))) AS word
                    )
                    SELECT c.id FROM knowledge_chunks c
                    JOIN knowledge_versions v ON v.id=c.version_id
                    JOIN knowledge_documents d ON d.id=v.document_id
                    CROSS JOIN terms t
                    WHERE c.version_id=ANY(%s) AND (
                        c.terms @@ t.query
                        OR to_tsvector('english',c.section) @@ t.query
                        OR to_tsvector('english',d.title) @@ t.query
                    )
                    ORDER BY ts_rank_cd(
                        c.terms || setweight(to_tsvector('english',c.section),'B')
                                || setweight(to_tsvector('english',d.title),'C'),t.query
                    ) DESC,c.id LIMIT %s
                    """,
                    (question, eligible_ids, PATH_LIMIT),
                )
            ).fetchall()
            vectors = await (
                await conn.execute(
                    """
                    SELECT c.id FROM knowledge_chunks c JOIN knowledge_embeddings e ON e.chunk_id=c.id
                    WHERE c.version_id=ANY(%s) AND e.space_id=%s
                    ORDER BY e.embedding <=> %s::vector,c.id LIMIT %s
                    """,
                    (eligible_ids, corpus.active_space.id, str(vector), PATH_LIMIT),
                )
            ).fetchall()
        return merge_paths(
            corpus.chunks, [r["id"] for r in keywords], [r["id"] for r in vectors]
        )

    @traced_operation("finalization")
    async def finalize(
        self,
        capture: QuestionCapture,
        draft: AnswerDraft | None,
        generation_model: str | None,
        as_of: date,
        *,
        guidance_unavailable: bool = False,
    ) -> QuestionAnswer:
        async with scoped_connection(
            self.pool, self.access, repeatable_read=True
        ) as conn:
            # Also enforce the provider's continued existence for licensing-only requests.
            await fetch_provider(
                conn, capture.request.provider_id, workspace_id=self.access.workspace_id
            )
            revision, _ = await state(conn)
            versions = await eligible_version_ids(
                conn,
                capture.provider_type,
                JURISDICTION,
                as_of,
                topics=capture.topics,
            )
            outdated = revision != capture.revision or versions != capture.version_ids
            progress_outdated = (
                await progress_changed(
                    conn, capture.progress, as_of, workspace_id=self.access.workspace_id
                )
                if capture.progress
                else False
            )
        return build_answer(
            capture,
            draft,
            generation_model,
            outdated=outdated,
            progress_outdated=progress_outdated,
            guidance_unavailable=guidance_unavailable,
        )
