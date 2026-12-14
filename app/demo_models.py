"""Immutable demo policy and operational admission contracts, without question data."""

from typing import Literal

from pydantic import AwareDatetime, Field

from app.auth_models import FrozenAuth, WorkspaceAccess


class DemoLimits(FrozenAuth):
    max_workspaces: int = Field(default=50, gt=0)
    max_providers: int = Field(default=10, gt=0)
    max_requirements: int = Field(default=50, gt=0)
    max_additions: int = Field(default=10, gt=0)
    max_updates: int = Field(default=20, gt=0)
    max_comments: int = Field(default=100, gt=0)
    max_edits: int = Field(default=100, gt=0)
    max_choices: int = Field(default=30, gt=0)
    max_ai_submissions: int = Field(default=20, gt=0)
    max_ai_per_minute: int = Field(default=5, gt=0)
    max_output_tokens: int = Field(default=8192, gt=0)
    max_name_characters: int = Field(default=150, gt=0)
    max_status_characters: int = Field(default=100, gt=0)
    max_update_characters: int = Field(default=4000, gt=0)
    max_request_bytes: int = Field(default=65536, gt=0)
    operation_seconds: int = Field(default=90, gt=0)
    lease_seconds: int = Field(default=120, gt=0)
    cleanup_attempts: int = Field(default=100, gt=0, le=100)
    cleanup_seconds: float = Field(default=60, gt=0, le=60)


DEMO_LIMITS = DemoLimits()
DemoLimitCode = Literal[
    "demo_capacity", "demo_storage_limit", "demo_ai_allowance", "demo_ai_rate", "demo_ai_busy"
]


class DemoLimitExceeded(ValueError):
    def __init__(self, code: DemoLimitCode, message: str, *, retry_after: int | None = None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


class DemoCapacityUnavailable(DemoLimitExceeded):
    def __init__(self) -> None:
        super().__init__("demo_capacity", "The demo is at capacity. Please try again later.", retry_after=60)


class DemoOutputInvalid(ValueError):
    """Generated demo output exceeded the bounded evidence contract."""


class DemoInputInvalid(ValueError):
    """A new demo mutation exceeds the bounded input contract."""


class DemoChallengeInvalid(ValueError):
    """Verification failed; no admission is permitted."""


class DemoAiLease(FrozenAuth):
    workspace_id: int = Field(gt=0)
    slot_id: int = Field(ge=1, le=4)
    generation: int = Field(gt=0)
    operation_deadline: AwareDatetime


class VerifiedChallenge(FrozenAuth):
    token_digest: bytes = Field(min_length=32, max_length=32)


def is_demo(access: WorkspaceAccess) -> bool:
    return access.mode == "session" and access.kind == "demo"
