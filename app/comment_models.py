"""Standalone requirement comment contracts; comments do not set progress."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.comment_text import CommentText
from app.models import DemoRole, RecordId


class CommentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID
    comment: CommentText


class RequirementComment(CommentRequest):
    id: RecordId
    provider_id: RecordId
    requirement_id: RecordId
    requirement_name: str
    author_role: DemoRole
    created_at: datetime
