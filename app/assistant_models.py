"""Plans, captured progress context, and bounded structured onboarding answers."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field

from app.knowledge_models import Contract
from app.models import RecordId, StoredProvider
from app.qa_models import (
    AnswerDraft,
    ClaimDraft,
    DraftOutcome,
    ProgressCitationRef,
)
from app.qa_selection_models import ExcerptRef

EvidenceScope = Literal[
    "onboarding", "licensing", "mixed", "clarification", "unsupported"
]
EvidenceKind = Literal["provider", "requirement", "update", "review", "edit"]


class QuestionPlan(Contract):
    scope: EvidenceScope
    reason: (
        Literal[
            "clarify_question", "other_provider", "write_request", "unrelated_topic"
        ]
        | None
    ) = None
    responsibility_requested: bool = False


class ProgressEvidence(Contract):
    id: RecordId
    kind: EvidenceKind
    text: str
    label: str
    requirement_id: RecordId | None = None
    update_id: RecordId | None = None
    suggestion_id: RecordId | None = None
    review_id: RecordId | None = None
    edit_id: RecordId | None = None
    created_at: datetime | None = None
    review_state: str | None = None
    attribution_text: str | None = None
    clipped: bool = False


class ProgressCapture(Contract):
    provider: StoredProvider
    captured_at: datetime
    as_of: date
    evidence: list[ProgressEvidence]
    history_truncated: bool
    fingerprint: str
    outdated: bool = False
    monitoring_rules_version: Literal["1", "2"] = "2"


class NextActionDraft(ProgressCitationRef):
    requirement_id: RecordId
    quote: Annotated[str, Field(min_length=1, max_length=1400)]


class HandoffDraft(NextActionDraft):
    actor: Annotated[str, Field(min_length=1, max_length=150)]
    role: Annotated[str, Field(min_length=1, max_length=300)]
    action: Annotated[str, Field(max_length=500)] = ""


class PolicySelection(Contract):
    outcome: DraftOutcome
    citations: Annotated[list[ExcerptRef], Field(max_length=12)] = Field(
        default_factory=list
    )
    missing_facts: list[
        Literal[
            "initial_licensure_date",
            "completed_courses",
            "filing_date",
            "applicable_period",
            "provider_details",
        ]
    ] = Field(default_factory=list)


class ProgressAnswerDraft(Contract):
    requirement_ids: Annotated[list[RecordId], Field(max_length=200)] = Field(
        default_factory=list
    )
    handoffs: Annotated[list[HandoffDraft], Field(max_length=8)] = Field(
        default_factory=list
    )
    licensing: PolicySelection | None = None
    next_actions: Annotated[list[NextActionDraft], Field(max_length=8)] = Field(
        default_factory=list
    )
    handoff_issue: Literal["ambiguous", "conflicting", "multi_provider"] | None = None
    issue_evidence_ids: Annotated[list[RecordId], Field(max_length=8)] = Field(
        default_factory=list
    )


class UnifiedTerminalDraft(AnswerDraft):
    """Combined answer; licensing generation keeps its twelve-claim cap."""

    claims: Annotated[list[ClaimDraft], Field(max_length=240)] = Field(
        default_factory=list
    )
