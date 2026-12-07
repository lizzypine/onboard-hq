"""Generate and publish complete checked policy with its exceptions together."""

from pydantic_ai.usage import UsageLimits

from app.qa_agent import QAAgent
from app.qa_context import QuestionCapture
from app.qa_delivery import AnswerSink, publish_answer
from app.qa_models import AnswerDraft
from app.rules.qa_excerpts import resolve_licensing_selection


async def generate_licensing(
    agent: QAAgent,
    prompt: str,
    capture: QuestionCapture,
    model: str | None,
    publish: AnswerSink | None,
) -> AnswerDraft:
    limits = UsageLimits(request_limit=1)
    if publish is None:
        result = await agent.run(prompt, usage_limits=limits)
        return resolve_licensing_selection(
            result.output, capture.licensing_excerpts, capture.retrieved
        )
    async with agent.run_stream(prompt, usage_limits=limits) as streamed:
        selection = await streamed.get_output()
    # Even a supported answer may put an exemption in a later claim. Exact
    # citation spans cannot prove that an earlier claim stands on its own.
    draft = resolve_licensing_selection(
        selection, capture.licensing_excerpts, capture.retrieved
    )
    await publish_answer(capture, draft, model, publish)
    return draft
