"""Plan unified questions and return temporary evidence-backed answers without progress writes."""

import json
from asyncio import timeout
from typing import Any

from openai import APIError
from pydantic import ValidationError
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from app.assistant_agent import PlannerFactory, ProgressAgentFactory
from app.assistant_models import (
    PolicySelection,
    ProgressAnswerDraft,
    ProgressCapture,
    QuestionPlan,
    UnifiedTerminalDraft,
)
from app.auth_stream import scoped_sink
from app.database import DatabaseUnavailable
from app.embeddings import EmbeddingClient, EmbeddingUnavailable
from app.generation import AgentConfigurationError
from app.generation_limits import require_complete_demo_generation
from app.qa import QAClock, _prompt, _retrieval, answer_captured
from app.qa_agent import QAAgentFactory
from app.qa_context import QuestionCapture
from app.qa_delivery import AnswerSink, publish_answer
from app.qa_diagnostics import log_failure
from app.qa_models import (
    AnswerDraft,
    AskRequest,
    ClaimDraft,
    QuestionAnswer,
    RankedPassage,
)
from app.qa_selection_models import LicensingExcerpt
from app.qa_telemetry import trace_stage, traced_operation
from app.repository.qa import QARepository
from app.rules.assistant import build_progress_claims
from app.rules.knowledge import KnowledgeConflict
from app.rules.monitoring import monitor_provider
from app.rules.qa import InvalidAnswer, validate_answer
from app.rules.qa_excerpts import resolve_excerpt_refs

STAGE_ERRORS = (
    AgentConfigurationError,
    AgentRunError,
    APIError,
    DatabaseUnavailable,
    EmbeddingUnavailable,
    InvalidAnswer,
    KnowledgeConflict,
    TimeoutError,
    ValidationError,
)


@traced_operation("planning")
async def _plan(
    capture: QuestionCapture,
    request: AskRequest,
    progress: ProgressCapture,
    factory: PlannerFactory,
) -> QuestionPlan:
    agent = factory()
    async with timeout(30):
        result = await agent.run(
            json.dumps(
                {
                    "question": request.question,
                    "provider_name": progress.provider.name,
                    "provider_type": progress.provider.provider_type,
                }
            ),
            usage_limits=UsageLimits(request_limit=1),
        )
    require_complete_demo_generation(result.all_messages())
    capture.plan = result.output
    return result.output


async def _policy_context(
    repo: QARepository,
    capture: QuestionCapture,
    request: AskRequest,
    embeddings: EmbeddingClient,
    progress: ProgressCapture,
) -> tuple[dict[str, Any], list[RankedPassage]]:
    if not capture.version_ids:
        return {"passages": []}, []
    try:
        corpus, retrieved = await _retrieval(
            repo, capture, request.question, embeddings
        )
        return json.loads(
            _prompt(request, capture, corpus, retrieved, progress.as_of)
        ), retrieved
    except STAGE_ERRORS as error:
        log_failure("retrieval", error)
        return {"passages": []}, []


def _combined(
    progress: ProgressCapture,
    plan: QuestionPlan,
    selected: ProgressAnswerDraft,
    retrieved: list[RankedPassage],
    excerpts: tuple[LicensingExcerpt, ...],
) -> tuple[UnifiedTerminalDraft, bool]:
    claims = build_progress_claims(progress, plan, selected)
    guidance_unavailable = plan.scope == "mixed" and not retrieved
    if plan.scope != "mixed" and selected.licensing is not None:
        raise InvalidAnswer(
            "Onboarding answers cannot introduce uncaptured policy claims."
        )
    licensing = selected.licensing if plan.scope == "mixed" else None
    if licensing is None:
        return UnifiedTerminalDraft(
            outcome="supported", claims=claims
        ), plan.scope == "mixed"
    policy = _policy_answer(licensing, retrieved, excerpts)
    if licensing.outcome == "cannot_answer":
        return UnifiedTerminalDraft(outcome="supported", claims=claims), True
    return UnifiedTerminalDraft(
        outcome=licensing.outcome,
        claims=[*claims, *policy.claims],
        missing_facts=policy.missing_facts,
        conflict_explanation=policy.conflict_explanation,
    ), guidance_unavailable


def _policy_answer(
    selection: PolicySelection,
    retrieved: list[RankedPassage],
    excerpts: tuple[LicensingExcerpt, ...],
) -> AnswerDraft:
    facts = {
        "initial_licensure_date": "initial licensure date",
        "completed_courses": "completed eligible courses",
        "filing_date": "filing date",
        "applicable_period": "the applicable licensing period",
        "provider_details": "provider-specific application details",
    }
    claims = [
        ClaimDraft(
            text=f"Quoted licensing guidance: “{citation.quote}”", citations=[citation]
        )
        for citation in resolve_excerpt_refs(selection.citations, excerpts)
    ]
    answer = AnswerDraft(
        outcome=selection.outcome,
        claims=claims,
        explanation="The supplied documentation does not establish an answer to the licensing part of this question."
        if selection.outcome == "cannot_answer"
        else None,
        missing_facts="Information needed: "
        + "; ".join(facts[key] for key in selection.missing_facts)
        + "."
        if selection.missing_facts
        else None,
        conflict_explanation="The quoted sources describe different requirements or triggers. Ask a Manager to clarify which applies."
        if selection.outcome == "conflicting_guidance"
        else None,
    )
    validate_answer(answer, retrieved)
    return answer


async def _progress_answer(
    repo: QARepository,
    request: AskRequest,
    capture: QuestionCapture,
    progress: ProgressCapture,
    plan: QuestionPlan,
    embeddings: EmbeddingClient,
    factory: ProgressAgentFactory,
    clock: QAClock,
) -> QuestionAnswer:
    policy: dict[str, Any] = {"passages": []}
    retrieved: list[RankedPassage] = []
    if plan.scope == "mixed":
        policy, retrieved = await _policy_context(
            repo, capture, request, embeddings, progress
        )
    model = None
    unavailable = plan.scope == "mixed" and not retrieved
    try:
        await repo.validate_demo_access()
        agent = factory()
        model = agent.model.model_name if isinstance(agent.model, Model) else None
        prompt = {
            **policy,
            "question": request.question,
            "scope": plan.scope,
            "progress": progress.model_dump(mode="json"),
            "monitoring": monitor_provider(
                progress.provider,
                as_of_date=progress.as_of,
                monitoring_rules_version=progress.monitoring_rules_version,
            ).model_dump(mode="json"),
        }
        with trace_stage("generation"):
            async with timeout(45):
                result = await agent.run(
                    json.dumps(prompt), usage_limits=UsageLimits(request_limit=1)
                )
        require_complete_demo_generation(result.all_messages())
        with trace_stage("validation"):
            answer, unavailable = _combined(
                progress, plan, result.output, retrieved, capture.licensing_excerpts
            )
    except STAGE_ERRORS as error:
        log_failure("generation", error)
        answer = None
    return await repo.finalize(
        capture, answer, model, clock(), guidance_unavailable=unavailable
    )


async def ask_unified(
    repo: QARepository,
    request: AskRequest,
    embeddings: EmbeddingClient,
    licensing_factory: QAAgentFactory,
    planner_factory: PlannerFactory,
    progress_factory: ProgressAgentFactory,
    clock: QAClock,
    publish: AnswerSink | None = None,
) -> QuestionAnswer:
    publish = scoped_sink(repo, publish)
    capture = await repo.capture(request, clock())
    if capture.mismatch:
        return await repo.finalize(
            capture,
            AnswerDraft(
                outcome="cannot_answer",
                explanation=f"The question mentions {capture.mismatch}. This provider is a {capture.provider_type}.",
            ),
            None,
            clock(),
        )
    try:
        progress = capture.progress
        if progress is None:
            raise InvalidAnswer("Captured progress is unavailable.")
        await repo.validate_demo_access()
        plan = await _plan(capture, request, progress, planner_factory)
    except STAGE_ERRORS as error:
        log_failure("planning", error)
        return await repo.finalize(capture, None, None, clock())
    if plan.scope in {"clarification", "unsupported"}:
        return await repo.finalize(
            capture,
            AnswerDraft(
                outcome="cannot_answer",
                explanation={
                    "clarify_question": "Please clarify whether you need this provider's saved onboarding progress, a recorded handoff, or licensing guidance.",
                    "other_provider": "This question can only use the selected provider's saved records. Select the intended provider and ask again.",
                    "write_request": "Ask AI provides read-only answers. Use the reviewed update or Manager checklist controls to request a change.",
                    "unrelated_topic": "Please ask about the selected provider's saved onboarding or licensing requirements.",
                }[
                    plan.reason
                    or (
                        "clarify_question"
                        if plan.scope == "clarification"
                        else "unrelated_topic"
                    )
                ],
            ),
            None,
            clock(),
        )
    if plan.scope == "licensing":
        return await answer_captured(
            repo, request, capture, embeddings, licensing_factory, clock, publish
        )
    overview = build_progress_claims(progress, plan, ProgressAnswerDraft())[0]
    await publish_answer(
        capture, AnswerDraft(outcome="supported", claims=[overview]), None, publish
    )
    return await _progress_answer(
        repo, request, capture, progress, plan, embeddings, progress_factory, clock
    )
