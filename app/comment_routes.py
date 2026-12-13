"""HTTP contracts for standalone requirement comments and read-only recovery."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path

from app.comment_models import CommentRequest, RequirementComment
from app.comments import add_comment
from app.database import DatabasePool
from app.dependencies import Access, get_pool
from app.models import DemoRole
from app.repository.comments import CommentRepository

router = APIRouter()
ResourcePath = Annotated[int, Path(gt=0)]
Pool = Annotated[DatabasePool, Depends(get_pool)]


@router.get(
    "/providers/{provider_id}/comments", response_model=list[RequirementComment]
)
async def comments(
    access: Access, provider_id: ResourcePath, pool: Pool
) -> list[RequirementComment]:
    return await CommentRepository(pool, access).list_for_provider(provider_id)


@router.get(
    "/providers/{provider_id}/comments/{operation_id}",
    response_model=RequirementComment,
)
async def saved_comment(
    access: Access, provider_id: ResourcePath, operation_id: UUID, pool: Pool
) -> RequirementComment:
    return await CommentRepository(pool, access).get(provider_id, operation_id)


@router.post(
    "/providers/{provider_id}/requirements/{requirement_id}/comments",
    response_model=RequirementComment,
    status_code=201,
)
async def save_comment(
    access: Access,
    provider_id: ResourcePath,
    requirement_id: ResourcePath,
    request: CommentRequest,
    pool: Pool,
    role: Annotated[DemoRole, Header(alias="X-Demo-Role")] = "proposer",
) -> RequirementComment:
    return await add_comment(
        CommentRepository(pool, access), provider_id, requirement_id, request, role
    )
