"""Generate and publish complete checked policy with its exceptions together."""

from pydantic_ai.usage import UsageLimits

from app.generation_limits import require_complete_demo_generation
from app.qa_agent import QAAgent
from app.qa_context import QuestionCapture
from app.qa_delivery import AnswerSink, publish_answer
from app.qa_models import AnswerDraft
from app.qa_telemetry import trace_stage, traced_operation
from app.rules.qa_excerpts import resolve_licensing_selection


@traced_operation("generation")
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
        require_complete_demo_generation(result.all_messages())
        with trace_stage("validation"):
            return resolve_licensing_selection(
                result.output, capture.licensing_excerpts, capture.retrieved
            )
    async with agent.run_stream(prompt, usage_limits=limits) as streamed:
        selection = await streamed.get_output()
        require_complete_demo_generation(streamed.all_messages())
    # Even a supported answer may put an exemption in a later claim. Exact
    # citation spans cannot prove that an earlier claim stands on its own.
    with trace_stage("validation"):
        draft = resolve_licensing_selection(
            selection, capture.licensing_excerpts, capture.retrieved
        )
    await publish_answer(capture, draft, model, publish)
    return draft
