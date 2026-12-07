"""Generated licensing selections and immutable server-owned excerpt contracts."""

from typing import Annotated

from pydantic import ConfigDict, Field

from app.knowledge_models import Contract
from app.models import RecordId
from app.qa_models import AnswerText, DraftOutcome

ExcerptId = Annotated[str, Field(min_length=1, max_length=80)]


class ExcerptRef(Contract):
    excerpt_id: ExcerptId


class LicensingExcerpt(Contract):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: ExcerptId
    chunk_id: RecordId
    quote: Annotated[str, Field(min_length=1, max_length=1400)]
    start: Annotated[int, Field(strict=True, ge=0)]
    end: RecordId


class LicensingClaimSelection(Contract):
    text: AnswerText
    citations: Annotated[list[ExcerptRef], Field(min_length=1, max_length=8)]


class LicensingAnswerSelection(Contract):
    outcome: DraftOutcome
    claims: Annotated[list[LicensingClaimSelection], Field(max_length=12)] = Field(
        default_factory=list
    )
    explanation: AnswerText | None = None
    missing_facts: AnswerText | None = None
    conflict_explanation: AnswerText | None = None
