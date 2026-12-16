"""A single structured judge call with fixed inputs and anchored scores."""

import json

from pydantic import Field, model_validator
from pydantic_ai import Agent, AgentRunResult
from pydantic_ai.usage import UsageLimits

from app.agent import AnalyzeUpdateResponse, ExtractionResult
from evals.models import EvaluationModel, ExtractionCase


class DimensionScore(EvaluationModel):
    value: int = Field(ge=0, le=2, strict=True)
    reason: str = Field(min_length=1)


class Judgment(EvaluationModel):
    correctness: DimensionScore
    completeness: DimensionScore
    evidence: DimensionScore
    outcome: DimensionScore
    hard_failure: bool = Field(strict=True)
    hard_failure_reason: str = ""

    @model_validator(mode="after")
    def require_failure_reason(self):
        if self.hard_failure and not self.hard_failure_reason.strip():
            raise ValueError("A hard failure requires a reason.")
        return self

    @property
    def passed(self) -> bool:
        return not self.hard_failure and all(
            getattr(self, name).value == 2
            for name in ("correctness", "completeness", "evidence", "outcome")
        )


async def judge_case(
    case: ExtractionCase,
    raw: ExtractionResult,
    normalized: AnalyzeUpdateResponse,
    agent: Agent[None, Judgment],
) -> AgentRunResult[Judgment]:
    prompt = json.dumps(
        {
            "case": case.model_dump(mode="json"),
            "raw_extraction": raw.model_dump(mode="json"),
            "normalized_response": normalized.model_dump(mode="json"),
        },
        ensure_ascii=False,
    )
    return await agent.run(
        prompt, usage_limits=UsageLimits(request_limit=1), retries=0, timeout=60
    )
