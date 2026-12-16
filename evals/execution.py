"""One bounded generation and its original raw and normalized evidence."""

import asyncio
import json
from dataclasses import asdict
from time import monotonic
from typing import Any, Literal

from httpx import HTTPError
from openai import OpenAIError
from pydantic import Field
from pydantic_ai import Agent, AgentRunResult, capture_run_messages
from pydantic_ai.exceptions import (
    AgentRunError,
    ModelHTTPError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)
from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter, ModelResponse
from pydantic_ai.usage import UsageLimits
from pydantic_core import to_jsonable_python

from app.agent import AnalyzeUpdateResponse, ExtractionResult
from app.updates import normalize_update
from evals.budget import CallBudget, CallBudgetExceeded
from evals.models import EvaluationModel, ExtractionCase


class GenerationResult(EvaluationModel):
    status: Literal["completed", "execution_failed"]
    raw: ExtractionResult | None = None
    normalized: AnalyzeUpdateResponse | None = None
    usage: dict[str, Any] = Field(default_factory=dict)
    messages: list[Any] = Field(default_factory=list)
    error_category: str | None = None
    duration_seconds: float = 0
    trace: dict[str, str] | None = None
    response_model: str | None = None


EXECUTION_ERRORS = (
    AgentRunError,
    OpenAIError,
    HTTPError,
    ValueError,
    RuntimeError,
    TimeoutError,
    TypeError,
)


class TruncatedOutput(ValueError):
    pass


def require_complete_response(result: AgentRunResult[Any]) -> None:
    if any(
        isinstance(message, ModelResponse) and message.finish_reason == "length"
        for message in result.all_messages()
    ):
        raise TruncatedOutput("Length-terminated output cannot be graded.")


def omit_provider_urls(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            name: omit_provider_urls(item)
            for name, item in value.items()
            if name != "provider_url"
        }
    if isinstance(value, list):
        return [omit_provider_urls(item) for item in value]
    return value


def error_category(error: Exception) -> str:
    if isinstance(error, TruncatedOutput):
        return "truncated_model_output"
    if isinstance(error, CallBudgetExceeded):
        return "call_budget_exhausted"
    if isinstance(error, (TimeoutError, asyncio.CancelledError)):
        return "timeout"
    if isinstance(error, ModelHTTPError):
        return "model_http_error"
    if isinstance(error, (UnexpectedModelBehavior, UsageLimitExceeded)):
        return "invalid_model_output"
    return "execution_error"


def result_metadata(result: AgentRunResult[Any]) -> dict[str, Any]:
    return {
        "usage": to_jsonable_python(asdict(result.usage)),
        "messages": omit_provider_urls(json.loads(result.all_messages_json())),
        "response_model": result.response.model_name,
    }


def captured_metadata(messages: list[ModelMessage]) -> dict[str, Any]:
    responses = [message for message in messages if isinstance(message, ModelResponse)]
    return {
        "messages": omit_provider_urls(
            ModelMessagesTypeAdapter.dump_python(messages, mode="json")
        ),
        "usage": {
            **to_jsonable_python(asdict(responses[-1].usage)),
            "requests": len(responses),
        }
        if responses
        else {},
        "response_model": responses[-1].model_name if responses else None,
    }


async def generate_case(
    case: ExtractionCase,
    agent: Agent[None, ExtractionResult],
    budget: CallBudget,
    variant: str = "",
) -> GenerationResult:
    started = monotonic()
    metadata: dict[str, Any] = {}
    captured: list[ModelMessage] = []
    try:
        budget.reserve("generation", case_id=case.id, variant=variant)
        with capture_run_messages() as captured:
            async with asyncio.timeout(60):
                result = await agent.run(
                    case.request.model_dump_json(),
                    retries=0,
                    usage_limits=UsageLimits(request_limit=1),
                    timeout=60,
                )
                metadata = result_metadata(result)
                require_complete_response(result)
                normalized = normalize_update(case.request, result.output)
        return GenerationResult(
            status="completed",
            raw=result.output,
            normalized=normalized,
            usage=metadata["usage"],
            messages=metadata["messages"],
            duration_seconds=monotonic() - started,
            response_model=metadata["response_model"],
        )
    except EXECUTION_ERRORS as error:
        metadata = captured_metadata(captured)
        return GenerationResult(
            status="execution_failed",
            error_category=error_category(error),
            usage=metadata.get("usage", {}),
            messages=metadata["messages"],
            response_model=metadata["response_model"],
            duration_seconds=monotonic() - started,
        )
    except BaseException as error:
        if not isinstance(error, Exception):
            budget.halt()
        raise
