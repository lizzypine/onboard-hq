"""Capture eligibility, retrieve evidence, and return a temporary cited answer without progress writes."""

import json
from asyncio import timeout
from collections.abc import Callable
from datetime import date

from openai import APIError
from pydantic import ValidationError
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.models import Model

from app.auth_stream import scoped_sink
from app.database import DatabaseUnavailable
from app.embeddings import EmbeddingClient, EmbeddingUnavailable, validate_vectors
from app.generation import AgentConfigurationError
from app.knowledge_models import CorpusSnapshot
from app.qa_agent import QAAgentFactory
from app.qa_context import QuestionCapture
from app.qa_delivery import AnswerSink
from app.qa_diagnostics import Stage, log_failure
from app.qa_generation import generate_licensing
from app.qa_models import AnswerDraft, AskRequest, QuestionAnswer, RankedPassage
from app.qa_telemetry import trace_stage, traced_operation
from app.repository.qa import QARepository
from app.rules.knowledge import JURISDICTION, KnowledgeConflict, require_space
from app.rules.qa import InvalidAnswer, validate_answer
from app.rules.qa_excerpts import build_excerpt_catalog, passage_excerpt_prompt

QAClock = Callable[[], date]


def _prompt(
    request: AskRequest,
    capture: QuestionCapture,
    corpus: CorpusSnapshot,
    retrieved: list[RankedPassage],
    as_of: date,
) -> str:
    versions = {v.id: v for v in corpus.versions}
    selected = sorted(
        (p for p in retrieved if p.context_order is not None),
        key=lambda item: item.context_order or 0,
    )
    passages = []
    for entry in selected:
        chunk = entry.chunk
        version = versions[chunk.version_id]
        passages.append(
            {
                "chunk_id": chunk.id,
                **passage_excerpt_prompt(capture.licensing_excerpts, chunk.id),
                "section": chunk.section[:240],
                "title": version.document.title,
                "authority": version.document.publisher,
                "source_kind": version.document.source_kind,
                "effective_from": version.effective_from,
                "effective_to": version.effective_to,
            }
        )
    return json.dumps(
        {
            "question": request.question,
            "provider_type": capture.provider_type,
            "jurisdiction": JURISDICTION,
            "as_of": as_of,
            "requirement": capture.requirement_name,
            "topic_hint": capture.topic_hint,
            "passages": passages,
        },
        default=str,
        ensure_ascii=False,
    )


@traced_operation("retrieval")
async def _retrieval(
    repo: QARepository,
    capture: QuestionCapture,
    question: str,
    embeddings: EmbeddingClient,
) -> tuple[CorpusSnapshot, list[RankedPassage]]:
    require_space(
        capture.space, embeddings.model, embeddings.version, embeddings.dimensions
    )
    await repo.validate_demo_access()
    with trace_stage(
        "embedding",
        model=embeddings.model,
        version=embeddings.version,
        dimensions=embeddings.dimensions,
    ):
        vectors = await embeddings.embed([question])
    validate_vectors(vectors, 1, capture.space.dimensions)
    corpus = await repo.corpus(capture)
    capture.corpus = corpus
    retrieved = await repo.retrieve(corpus, question, vectors[0])
    capture.retrieved = retrieved
    capture.licensing_excerpts = build_excerpt_catalog(retrieved)
    return corpus, retrieved


async def ask_question(
    repo: QARepository,
    request: AskRequest,
    embeddings: EmbeddingClient,
    agent_factory: QAAgentFactory,
    clock: QAClock,
    publish: AnswerSink | None = None,
) -> QuestionAnswer:
    publish = scoped_sink(repo, publish)
    as_of = clock()
    capture = await repo.capture(request, as_of)
    return await answer_captured(
        repo, request, capture, embeddings, agent_factory, clock, publish
    )


async def answer_captured(
    repo: QARepository,
    request: AskRequest,
    capture: QuestionCapture,
    embeddings: EmbeddingClient,
    agent_factory: QAAgentFactory,
    clock: QAClock,
    publish: AnswerSink | None = None,
) -> QuestionAnswer:
    """Answer a licensing request using its request-local captured evidence."""
    as_of = capture.as_of
    if capture.mismatch or not capture.version_ids:
        explanation = (
            f"The question mentions {capture.mismatch}. This provider is a {capture.provider_type}."
            if capture.mismatch
            else "No reviewed guidance applies to this provider type and date."
        )
        return await repo.finalize(
            capture,
            AnswerDraft(outcome="cannot_answer", explanation=explanation),
            None,
            clock(),
        )

    generation_model = None
    stage: Stage = "retrieval"
    try:
        corpus, retrieved = await _retrieval(
            repo, capture, request.question, embeddings
        )
        if not retrieved:
            raise EmbeddingUnavailable("Published guidance has no index evidence.")
        stage = "generation"
        await repo.validate_demo_access()
        agent = agent_factory()
        if isinstance(agent.model, Model):
            generation_model = agent.model.model_name
        async with timeout(45):
            draft = await generate_licensing(
                agent,
                _prompt(request, capture, corpus, retrieved, as_of),
                capture,
                generation_model,
                publish,
            )
        with trace_stage("validation"):
            validate_answer(draft, retrieved)
    except (
        AgentConfigurationError,
        AgentRunError,
        APIError,
        DatabaseUnavailable,
        EmbeddingUnavailable,
        InvalidAnswer,
        KnowledgeConflict,
        TimeoutError,
        ValidationError,
    ) as error:
        log_failure(stage, error)
        draft = None
    return await repo.finalize(capture, draft, generation_model, clock())
