"""Direct checklist edit contracts, separate from model suggestions and reviews."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.comment_text import OptionalComment
from app.models import RecordId


class ChecklistEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID
    expected_version: Annotated[int, Field(strict=True, ge=0)]
    status: str
    scheduled_date: date | None
    deadline: date | None
    comment: OptionalComment = None

    @field_validator("status")
    @classmethod
    def nonblank_status(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A status is required.")
        return value


class ChecklistEdit(BaseModel):
    id: RecordId
    operation_id: UUID
    provider_id: RecordId
    requirement_id: RecordId
    requirement_name: str
    expected_version: int
    resulting_version: int
    previous_status: str
    previous_scheduled_date: date | None
    previous_deadline: date | None
    applied_status: str
    applied_scheduled_date: date | None
    applied_deadline: date | None
    reviewer_role: Literal["manager"]
    created_at: datetime
    comment: OptionalComment = None


class RequirementEditOptions(BaseModel):
    requirement_id: RecordId
    statuses: list[str]
    status_tone: Literal["finished", "progress", "attention", "unknown"]
    status_aliases: dict[str, str] = Field(default_factory=dict)
