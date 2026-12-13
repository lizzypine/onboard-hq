"""Consistent source catalog, retained evidence and scope-filtered corpus reads."""

from datetime import date
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection

from app.auth_models import WorkspaceAccess
from app.database import DatabasePool
from app.knowledge_models import (
    CorpusSnapshot,
    EmbeddingSpace,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeScope,
    KnowledgeVersion,
    Media,
    OperationReceipt,
    VersionSummary,
)
from app.repository import RecordNotFound
from app.repository.workspaces import scoped_connection
from app.rules.auth import AuthForbidden, require_owner
from app.rules.knowledge import KnowledgeConflict
from db.queries import fetch_provider

Conn = AsyncConnection[dict[str, Any]]
RECEIPT = "operation_id,action,version_id,draft_revision,corpus_revision,superseded_version_id,decided_at,role"
SUMMARY = "id,status,draft_revision,stated_revision"
CHUNK = "id,version_id,section,page,char_start,char_end,text"


async def row(conn: Conn, query: str, args: tuple = ()) -> dict[str, Any]:
    found = await (await conn.execute(query, args)).fetchone()
    if found is None:
        raise RecordNotFound("Knowledge record does not exist.")
    return found


async def state(conn: Conn, lock: bool = False) -> tuple[int, EmbeddingSpace]:
    # Lock the stable singleton before following the mutable active-space key.
    # A waiting join can otherwise lose its candidate when the activator commits.
    current = await row(
        conn,
        "SELECT revision,active_space_id FROM knowledge_state WHERE singleton"
        + (" FOR UPDATE" if lock else ""),
    )
    space = await row(
        conn,
        "SELECT * FROM embedding_spaces WHERE id=%s",
        (current["active_space_id"],),
    )
    return current["revision"], EmbeddingSpace(**space)


async def version_read(conn: Conn, vid: int) -> KnowledgeVersion:
    base = await row(
        conn,
        "SELECT id,document_id,status,draft_revision,stated_revision,text,media_type,checksum,retrieved_at,reviewed_at,effective_from,effective_to FROM knowledge_versions WHERE id=%s",
        (vid,),
    )
    doc = KnowledgeDocument(
        **await row(
            conn,
            "SELECT * FROM knowledge_documents WHERE id=%s",
            (base["document_id"],),
        )
    )
    scopes = await (
        await conn.execute(
            "SELECT p.name AS provider_type,s.jurisdiction,s.topic FROM knowledge_scopes s JOIN provider_types p ON p.id=s.provider_type_id WHERE version_id=%s ORDER BY p.name,s.jurisdiction,s.topic",
            (vid,),
        )
    ).fetchall()
    issues = await (
        await conn.execute(
            "SELECT issue FROM knowledge_review_issues WHERE version_id=%s ORDER BY issue",
            (vid,),
        )
    ).fetchall()
    chunks = await (
        await conn.execute(
            f"SELECT {CHUNK} FROM knowledge_chunks WHERE version_id=%s ORDER BY char_start",
            (vid,),
        )
    ).fetchall()
    return KnowledgeVersion(
        **base,
        document=doc,
        scopes=[KnowledgeScope(**s) for s in scopes],
        review_issues=[i["issue"] for i in issues],
        chunks=[KnowledgeChunk(**c) for c in chunks],
    )


ELIGIBLE_VERSIONS = """SELECT v.id FROM knowledge_versions v WHERE status='published'
    AND (effective_from IS NULL OR effective_from<=%(as_of)s)
    AND (effective_to IS NULL OR effective_to>=%(as_of)s)
    AND EXISTS (SELECT FROM knowledge_scopes s JOIN provider_types p ON p.id=s.provider_type_id
        WHERE s.version_id=v.id AND p.name=%(provider_type)s AND s.jurisdiction=%(jurisdiction)s
          AND (%(topics)s::text[] IS NULL OR lower(s.topic)=ANY(%(topics)s::text[])))"""


async def eligible_version_ids(
    conn: Conn,
    provider_type: str,
    jurisdiction: str,
    as_of: date,
    *,
    topics: list[str] | None = None,
) -> list[int]:
    rows = await (
        await conn.execute(
            ELIGIBLE_VERSIONS + " ORDER BY v.id",
            {
                "as_of": as_of,
                "provider_type": provider_type,
                "jurisdiction": jurisdiction,
                "topics": topics,
            },
        )
    ).fetchall()
    return [record["id"] for record in rows]


async def snapshot_of(
    conn: Conn, revision: int, space: EmbeddingSpace, version_ids: list[int]
) -> CorpusSnapshot:
    versions = [await version_read(conn, vid) for vid in version_ids]
    return CorpusSnapshot(
        revision=revision,
        active_space=space,
        versions=versions,
        chunks=[chunk for version in versions for chunk in version.chunks],
    )


async def replay(conn: Conn, key: UUID, digest: str) -> OperationReceipt | None:
    saved = await (
        await conn.execute(
            f"SELECT {RECEIPT},request_hash FROM knowledge_publications WHERE operation_id=%s",
            (key,),
        )
    ).fetchone()
    if saved is None:
        return None
    if saved.pop("request_hash") != digest:
        raise KnowledgeConflict("Operation identity already used with different input.")
    return OperationReceipt(**saved)


class KnowledgeReads:
    def __init__(self, pool: DatabasePool, access: WorkspaceAccess):
        self.pool = pool
        self.access = access

    async def list_documents(self) -> list[KnowledgeDocument]:
        async with scoped_connection(self.pool, self.access, repeatable_read=True) as conn:
            docs = await (
                await conn.execute(
                    "SELECT * FROM knowledge_documents ORDER BY title,id"
                )
            ).fetchall()
            result = []
            for doc in docs:
                versions = await (
                    await conn.execute(
                        f"SELECT {SUMMARY} FROM knowledge_versions WHERE document_id=%s AND (%s OR status<>'draft') ORDER BY id DESC",
                        (doc["id"], self.access.mode == "operator" or self.access.kind == "permanent"),
                    )
                ).fetchall()
                if not versions and self.access.mode == "session" and self.access.kind == "demo":
                    continue
                result.append(
                    KnowledgeDocument(
                        **doc, versions=[VersionSummary(**v) for v in versions]
                    )
                )
            return result

    async def get_version(self, version_id: int) -> KnowledgeVersion:
        async with scoped_connection(self.pool, self.access, repeatable_read=True) as conn:
            await self._visible_version(conn, version_id)
            return await version_read(conn, version_id)

    async def original(self, vid: int) -> tuple[str, Media, bytes]:
        async with scoped_connection(self.pool, self.access) as conn:
            await self._visible_version(conn, vid)
            v = await row(
                conn,
                "SELECT status,media_type,original FROM knowledge_versions WHERE id=%s",
                (vid,),
            )
            return v["status"], v["media_type"], v["original"]

    async def operation(self, key: UUID) -> OperationReceipt:
        require_owner(self.access)
        async with scoped_connection(self.pool, self.access) as conn:
            return OperationReceipt(
                **await row(
                    conn,
                    f"SELECT {RECEIPT} FROM knowledge_publications WHERE operation_id=%s",
                    (key,),
                )
            )

    async def check_retry(self, key: UUID, digest: str) -> OperationReceipt | None:
        require_owner(self.access)
        async with scoped_connection(self.pool, self.access) as conn:
            return await replay(conn, key, digest)

    async def prepare_publication(
        self, version_id: int, operation_id: UUID, digest: str
    ) -> OperationReceipt | tuple[KnowledgeVersion, EmbeddingSpace]:
        require_owner(self.access)
        # A concurrent successful retry must not look like a stale draft.
        async with scoped_connection(self.pool, self.access, repeatable_read=True) as conn:
            if saved := await replay(conn, operation_id, digest):
                return saved
            await self._visible_version(conn, version_id)
            return await version_read(conn, version_id), (await state(conn))[1]

    async def current_space(self) -> EmbeddingSpace:
        async with scoped_connection(self.pool, self.access) as conn:
            return (await state(conn))[1]

    async def corpus_snapshot(
        self, provider_type: str, jurisdiction: str, as_of: date
    ) -> CorpusSnapshot:
        async with scoped_connection(self.pool, self.access, repeatable_read=True) as conn:
            revision, space = await state(conn)
            ids = await eligible_version_ids(conn, provider_type, jurisdiction, as_of)
            return await snapshot_of(conn, revision, space, ids)

    async def requirement_topics(self, provider_id: int) -> dict[int, list[str]]:
        async with scoped_connection(self.pool, self.access) as conn:
            await fetch_provider(conn, provider_id, workspace_id=self.access.workspace_id)
            rows = await (
                await conn.execute(
                    """SELECT r.id,l.topic FROM requirements r
                JOIN providers p ON p.id=r.provider_id JOIN checklist_templates c ON c.id=p.checklist_template_id
                JOIN requirement_knowledge_links l ON l.requirement_definition_id=r.requirement_definition_id
                AND l.provider_type_id=c.provider_type_id WHERE p.id=%s ORDER BY r.id,l.topic""",
                    (provider_id,),
                )
            ).fetchall()
            result: dict[int, list[str]] = {}
            for item in rows:
                result.setdefault(item["id"], []).append(item["topic"])
            return result

    async def _visible_version(self, conn: Conn, version_id: int) -> None:
        if self.access.mode == "session" and self.access.kind == "demo":
            current = await row(conn, "SELECT status FROM knowledge_versions WHERE id=%s", (version_id,))
            if current["status"] == "draft":
                raise AuthForbidden("Source drafts require the personal account.")
