"""Standalone administrative comment orchestration; no model or HTTP calls."""

from app.comment_models import CommentRequest, RequirementComment
from app.models import DemoRole
from app.repository.comments import CommentRepository


async def add_comment(
    repository: CommentRepository,
    provider_id: int,
    requirement_id: int,
    request: CommentRequest,
    role: DemoRole,
) -> RequirementComment:
    return await repository.add(provider_id, requirement_id, request, role)
