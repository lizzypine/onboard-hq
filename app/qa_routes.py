"""Temporary read-only question routes and dependency wiring."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.assistant import ask_unified
from app.assistant_agent import (
    PlannerFactory,
    ProgressAgentFactory,
    get_progress_agent_factory,
    get_question_planner_factory,
)
from app.auth_stream import SessionStreamingResponse
from app.database import DatabasePool
from app.demo_ai import demo_ai_scope, release_admission
from app.demo_ai_stream import DemoAiStreamingResponse
from app.demo_models import is_demo
from app.dependencies import Access, get_pool
from app.embeddings import EmbeddingClient, get_embedding_client
from app.monitoring import get_monitoring_date
from app.qa import QAClock, ask_question
from app.qa_agent import QAAgentFactory, get_qa_agent_factory
from app.qa_delivery import AnswerSink
from app.qa_models import AskRequest, QuestionAnswer
from app.qa_stream import stream_answer
from app.qa_telemetry import question_trace
from app.repository.demo_admission import reserve_demo_ai
from app.repository.qa import QARepository
from app.repository.workspaces import scoped_connection
from app.telemetry_http import TRACE_STARTED

router = APIRouter()


def get_qa_clock() -> QAClock:
    return get_monitoring_date


@router.post("/qa/ask", response_model=QuestionAnswer)
async def ask(
    access: Access,
    request: AskRequest,
    http_request: Request,
    pool: Annotated[DatabasePool, Depends(get_pool)],
    embeddings: Annotated[EmbeddingClient, Depends(get_embedding_client)],
    agent_factory: Annotated[QAAgentFactory, Depends(get_qa_agent_factory)],
    clock: Annotated[QAClock, Depends(get_qa_clock)],
    planner_factory: Annotated[PlannerFactory, Depends(get_question_planner_factory)],
    progress_factory: Annotated[
        ProgressAgentFactory, Depends(get_progress_agent_factory)
    ],
    accept: Annotated[str, Header()] = "application/json",
) -> QuestionAnswer | StreamingResponse:
    repo = QARepository(pool, access)
    lease = None
    if is_demo(access):
        await repo.preflight(request)
        async with scoped_connection(pool, access, demo_write=True) as conn:
            lease = await reserve_demo_ai(conn, access)

    async def answer(publish: AnswerSink | None = None) -> QuestionAnswer:
        http_request.scope[TRACE_STARTED] = True
        with question_trace(request) as trace:
            if request.mode == "unified":
                result = await ask_unified(
                    repo,
                    request,
                    embeddings,
                    agent_factory,
                    planner_factory,
                    progress_factory,
                    clock,
                    publish,
                )
            else:
                result = await ask_question(
                    repo, request, embeddings, agent_factory, clock, publish
                )
            trace.complete(result)
            return result

    if "application/x-ndjson" in [value.strip() for value in accept.split(",")]:
        try:
            response = stream_answer(answer, request)
            if access.mode == "session":
                response = SessionStreamingResponse(response, repo.validate_access)
            return DemoAiStreamingResponse(response, pool, lease) if lease else response
        except BaseException:
            await release_admission(pool, lease)
            raise
    try:
        async with demo_ai_scope(pool, lease):
            return await answer()
    except TimeoutError:
        raise HTTPException(
            503, "Ask AI timed out. Please submit a new question to try again."
        ) from None
