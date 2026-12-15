"""Request-local Ask AI content and stage traces; no database or model calls."""

import asyncio
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from typing import Literal, ParamSpec, TypeVar

import logfire
from pydantic import ValidationError

from app.qa_models import AskRequest, QuestionAnswer
from app.telemetry import telemetry_enabled

TraceStage = Literal[
    "capture",
    "planning",
    "retrieval",
    "embedding",
    "generation",
    "validation",
    "finalization",
    "stream",
]
P = ParamSpec("P")
T = TypeVar("T")


@contextmanager
def _span(name: str, **attributes: object) -> Iterator[logfire.LogfireSpan | None]:
    span = None
    with suppress(Exception):
        span = logfire.span(name)
        span.__enter__()
        span.set_attributes(attributes)
    try:
        yield span
    finally:
        if span is not None:
            with suppress(Exception):
                # Raw exception messages and tracebacks stay outside this path.
                span.__exit__(None, None, None)


@dataclass
class QuestionTrace:
    span: logfire.LogfireSpan | None = None
    state: str = "running"
    failures: list[dict[str, object]] = field(default_factory=list)

    def set_attributes(self, **attributes: object) -> None:
        if self.span is not None:
            with suppress(Exception):
                self.span.set_attributes(attributes)

    def finish(self, state: str) -> None:
        self.state = state
        self.set_attributes(**{"ask_ai.state": state})
        if state == "failed" and self.span is not None:
            with suppress(Exception):
                self.span.set_level("error")

    def complete(self, answer: QuestionAnswer) -> None:
        if self.span is None:
            return
        self.finish(answer.state)
        with suppress(Exception):
            self.set_attributes(**{"ask_ai.answer": answer.model_dump(mode="json")})


_request_trace: ContextVar[QuestionTrace | None] = ContextVar(
    "ask_ai_trace", default=None
)


@contextmanager
def question_trace(request: AskRequest) -> Iterator[QuestionTrace]:
    if not telemetry_enabled():
        yield QuestionTrace()
        return
    with _span(
        "Ask AI request", **{"ask_ai.request": request.model_dump(mode="json")}
    ) as span:
        trace = QuestionTrace(span)
        token = _request_trace.set(trace)
        trace.finish("running")
        try:
            yield trace
        except (asyncio.CancelledError, GeneratorExit):
            trace.finish("cancelled")
            raise
        except BaseException as error:
            trace.finish("failed")
            record_failure("stream", error, {"category": "unexpected"})
            raise
        finally:
            if trace.state == "running":
                trace.finish("aborted")
            _request_trace.reset(token)


@contextmanager
def trace_stage(stage: TraceStage, **attributes: object) -> Iterator[None]:
    trace = _request_trace.get()
    if trace is None or trace.span is None:
        yield
        return
    with _span(f"Ask AI {stage}", **attributes) as span:
        try:
            yield
        except BaseException as error:
            if span is not None:
                with suppress(Exception):
                    span.set_attributes({"error.type": type(error).__name__})
                    span.set_level("error")
            raise


def traced_operation(
    stage: TraceStage,
) -> Callable[[Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]]:
    def decorate(operation: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        @wraps(operation)
        async def run(*args: P.args, **kwargs: P.kwargs) -> T:
            with trace_stage(stage):
                return await operation(*args, **kwargs)

        return run

    return decorate


def _validation_details(error: BaseException) -> list[dict[str, object]]:
    current = error
    for _ in range(4):
        if isinstance(current, ValidationError):
            return [
                {"location": item["loc"][:12], "type": item["type"]}
                for item in current.errors(
                    include_input=False, include_context=False, include_url=False
                )[:20]
            ]
        nested = current.__cause__ or current.__context__
        if nested is None:
            break
        current = nested
    return []


def record_failure(
    stage: TraceStage,
    error: BaseException,
    details: Mapping[str, str | int | None],
) -> None:
    trace = _request_trace.get()
    if trace is None or len(trace.failures) >= 8:
        return
    with suppress(Exception):
        trace.failures.append(
            {
                "stage": stage,
                "error": type(error).__name__,
                **details,
                "validation_errors": _validation_details(error),
            }
        )
        trace.set_attributes(**{"ask_ai.failures": trace.failures})
