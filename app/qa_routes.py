"""Temporary read-only question routes and dependency wiring."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.assistant import ask_unified
from app.assistant_agent import (
    PlannerFactory,
    ProgressAgentFactory,
    get_progress_agent_factory,
    get_question_planner_factory,
)
from app.database import DatabasePool
from app.dependencies import get_pool
from app.embeddings import EmbeddingClient, get_embedding_client
from app.monitoring import get_monitoring_date
from app.qa import QAClock, ask_question
from app.qa_agent import QAAgentFactory, get_qa_agent_factory
from app.qa_models import AskRequest, QuestionAnswer
from app.repository.qa import QARepository

router = APIRouter()


def get_qa_clock() -> QAClock:
    return get_monitoring_date


@router.post("/qa/ask", response_model=QuestionAnswer)
async def ask(
    request: AskRequest,
    pool: Annotated[DatabasePool, Depends(get_pool)],
    embeddings: Annotated[EmbeddingClient, Depends(get_embedding_client)],
    agent_factory: Annotated[QAAgentFactory, Depends(get_qa_agent_factory)],
    clock: Annotated[QAClock, Depends(get_qa_clock)],
    planner_factory: Annotated[PlannerFactory, Depends(get_question_planner_factory)],
    progress_factory: Annotated[
        ProgressAgentFactory, Depends(get_progress_agent_factory)
    ],
) -> QuestionAnswer:
    if request.mode == "unified":
        return await ask_unified(
            QARepository(pool),
            request,
            embeddings,
            agent_factory,
            planner_factory,
            progress_factory,
            clock,
        )
    return await ask_question(
        QARepository(pool), request, embeddings, agent_factory, clock
    )
