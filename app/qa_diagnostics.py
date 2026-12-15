"""Bounded question-stage diagnostics containing no question or evidence payload."""

import logging
import re
from typing import Literal

import httpx
import psycopg
from openai import APIConnectionError
from pydantic import ValidationError
from pydantic_ai.exceptions import ModelConnectionError, ModelTimeoutError

from app.embeddings import EmbeddingUnavailable
from app.qa_telemetry import record_failure
from app.rules.qa import InvalidAnswer

logger = logging.getLogger(__name__)
Stage = Literal["planning", "retrieval", "generation", "stream"]
EMBEDDING_REASONS = {
    "Embedding gateway is not configured.": "gateway_configuration",
    "Invalid embedding configuration.": "embedding_configuration",
    "Embedding requests are disabled.": "embedding_disabled",
    "Invalid embedding batch from embedding service.": "embedding_shape",
    "Published guidance has no index evidence.": "empty_index",
}
ANSWER_REASONS = {
    "Licensing excerpts require bounded selected passages.": "excerpt_context",
    "A citation must select a supplied licensing excerpt.": "excerpt_selection",
    "Licensing excerpt selections must be distinct.": "excerpt_duplicate",
    "A citation requires an exact selected passage quote.": "citation_selection",
    "A citation quote is absent or its position is ambiguous.": "citation_quote",
    "Licensing claims require reviewed licensing passages.": "licensing_evidence",
    "A supported answer needs at least one cited claim.": "supported_without_claims",
    "An abstention cannot contain affirmative claims.": "abstention_with_claims",
    "Affirmative guidance belongs in cited claims.": "uncited_explanation",
    "Missing facts must accompany a request for information.": "missing_facts_outcome",
    "Conflicting guidance needs an explanation.": "conflict_explanation_outcome",
    "Citation must quote a distinct exact span of a supplied passage.": "citation_span",
    "Conflicting guidance needs evidence for each position.": "conflict_evidence",
    "The action must reference captured unfinished work.": "action_requirement",
    "The saved report does not belong to this requirement.": "action_report_scope",
    "Rejected or failed reports cannot establish next actions.": "action_report_state",
    "An action requires an exact supplied quote.": "action_quote",
    "The quote is not eligible original report evidence.": "action_attribution",
    "An unbound report must explicitly identify the requirement.": "action_unbound_requirement",
    "The report does not establish an affirmative pending action.": "action_not_pending",
    "Actor, role and pending action need one affirmative original sentence.": "handoff_attribution",
    "Unknown history evidence.": "history_evidence",
    "A clarification must identify supplied report evidence.": "clarification_evidence",
    "Captured checklist belongs to another provider.": "progress_provider",
    "The complete captured checklist evidence is required.": "progress_capture",
    "The answer selected a requirement outside the captured checklist.": "progress_requirement_selection",
    "Onboarding answers cannot introduce uncaptured policy claims.": "unexpected_policy",
    "Captured progress is unavailable.": "progress_unavailable",
}


def _failure_reason(error: BaseException) -> str:
    """Only known internal messages may select fixed, payload-free labels."""
    reasons = {}
    if isinstance(error, EmbeddingUnavailable):
        reasons = EMBEDDING_REASONS
    elif isinstance(error, InvalidAnswer):
        reasons = ANSWER_REASONS
    if not error.args or not isinstance(error.args[0], str):
        return "unspecified"
    return reasons.get(error.args[0], "unspecified")


def _error_codes(error: BaseException) -> tuple[str, int | None, str | None]:
    """Inspect a bounded chain, including context hidden by sanitized wrappers."""
    current = error
    status = None
    sqlstate = None
    for depth in range(4):
        if isinstance(current, httpx.HTTPStatusError):
            code = current.response.status_code
            if 100 <= code <= 599:
                status = code
        if isinstance(current, psycopg.Error):
            state = current.sqlstate
            if state and re.fullmatch(r"[0-9A-Z]{5}", state):
                sqlstate = state
        if depth == 3:
            break
        nested = current.__cause__ or current.__context__
        if nested is None:
            break
        current = nested
    return type(current).__name__, status, sqlstate


def log_failure(stage: Stage, error: BaseException) -> None:
    category = "unavailable"
    if isinstance(error, (TimeoutError, ModelTimeoutError)):
        category = "timeout"
    elif isinstance(error, (APIConnectionError, ModelConnectionError)):
        category = "connection"
    elif isinstance(error, EmbeddingUnavailable):
        category = error.category
    elif isinstance(error, (InvalidAnswer, ValidationError)):
        category = "invalid"
    cause, http_status, sqlstate = _error_codes(error)
    logger.warning(
        "Ask AI %s failed (%s). error=%s cause=%s http_status=%s sqlstate=%s reason=%s",
        stage,
        category,
        type(error).__name__,
        cause,
        http_status,
        sqlstate,
        _failure_reason(error),
    )
    record_failure(
        stage,
        error,
        {
            "category": category,
            "cause": cause,
            "http_status": http_status,
            "sqlstate": sqlstate,
            "reason": _failure_reason(error),
        },
    )
