"""Bounded question-stage diagnostics containing no question or evidence payload."""

import logging
from typing import Literal

from openai import APIConnectionError
from pydantic import ValidationError
from pydantic_ai.exceptions import ModelConnectionError, ModelTimeoutError

from app.embeddings import EmbeddingUnavailable
from app.rules.qa import InvalidAnswer

logger = logging.getLogger(__name__)
Stage = Literal["planning", "retrieval", "generation", "stream"]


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
    logger.warning("Ask AI %s failed (%s).", stage, category)
