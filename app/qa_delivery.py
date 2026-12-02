"""Publish checked request-local answer content without retaining question data."""

from collections.abc import Awaitable, Callable

from app.qa_answers import build_answer
from app.qa_context import QuestionCapture
from app.qa_models import AnswerDraft, QuestionAnswer

AnswerSink = Callable[[QuestionAnswer], Awaitable[None]]


async def publish_answer(
    capture: QuestionCapture,
    draft: AnswerDraft,
    model: str | None,
    publish: AnswerSink | None,
) -> None:
    if publish is None:
        return
    answer = build_answer(
        capture,
        draft,
        model,
        outdated=False,
        progress_outdated=False,
        guidance_unavailable=False,
    )
    # Freshness is checked by finalization; this snapshot is still being completed.
    await publish(answer.model_copy(update={"completed_at": None}))
