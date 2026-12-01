"""Validated custom status requests and immutable receipts."""

from datetime import datetime
from typing import Annotated, Literal, Self
from unicodedata import category
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models import RecordId
from app.rules.statuses import RESERVED_STATUS_LABELS

StatusChoiceScope = Literal["requirement", "global"]
ChoiceLabel = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class StatusChoiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: UUID
    label: ChoiceLabel
    scope: StatusChoiceScope
    provider_id: RecordId | None = None
    requirement_id: RecordId | None = None

    @field_validator("label", mode="before")
    @classmethod
    def require_single_line(cls, label: object) -> object:
        if isinstance(label, str) and any(
            category(char) in {"Cc", "Zl", "Zp"} for char in label
        ):
            raise ValueError("Use a single line of text for the status name.")
        return label

    @field_validator("label")
    @classmethod
    def require_custom_label(cls, label: str) -> str:
        if label.casefold() in RESERVED_STATUS_LABELS:
            raise ValueError("This status name is already built in.")
        return label

    @model_validator(mode="after")
    def require_scope_ownership(self) -> Self:
        ownership = (self.provider_id is not None, self.requirement_id is not None)
        required = (self.scope == "requirement",) * 2
        if ownership != required:
            raise ValueError(
                "A requirement-specific choice needs both provider and requirement IDs. A global choice has neither."
            )
        return self


class StatusChoice(BaseModel):
    id: RecordId
    operation_id: UUID
    label: str
    scope: StatusChoiceScope
    provider_id: RecordId | None
    requirement_id: RecordId | None
    reviewer_role: Literal["manager"]
    created_at: datetime
