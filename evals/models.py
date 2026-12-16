"""Validated evaluation inputs and inspectable scoring contracts."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.agent import AnalyzeUpdateRequest


class EvaluationModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DateComponents(EvaluationModel):
    year: int | None = None
    month: int | None = None
    day: int | None = None


class ExpectedSuggestion(EvaluationModel):
    requirement: str = Field(min_length=1)
    accepted_status_meanings: list[str] = Field(min_length=1)
    supporting_text_contains: str = Field(min_length=1)
    stated_date_components: DateComponents | None
    normalized_proposed_date: date | None
    date_requires_confirmation: bool


class ExtractionCase(EvaluationModel):
    id: str = Field(min_length=1)
    evaluation_status: str
    origins: list[str]
    request: AnalyzeUpdateRequest
    expected_suggestions: list[ExpectedSuggestion]
    required_warnings: list[str]
    prohibited_claims: list[str]
    context_note: str | None = None
    saved_scheduled_dates: dict[str, date] = Field(default_factory=dict)


class DatasetSnapshot(EvaluationModel):
    version: str
    sha256: str
    cases: list[ExtractionCase]
    blocked_ids: list[str]
    source_text: str
