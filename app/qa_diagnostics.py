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
    reason = "unspecified"
    if isinstance(error, EmbeddingUnavailable) and error.args:
        message = error.args[0]
        if isinstance(message, str):
            reason = EMBEDDING_REASONS.get(message, reason)
    cause, http_status, sqlstate = _error_codes(error)
    logger.warning(
        "Ask AI %s failed (%s). error=%s cause=%s http_status=%s sqlstate=%s reason=%s",
        stage,
        category,
        type(error).__name__,
        cause,
        http_status,
        sqlstate,
        reason,
    )
