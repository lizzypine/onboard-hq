"""HTTP contracts for custom status choices and read-only receipt recovery."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header

from app.database import DatabasePool
from app.dependencies import Access, get_pool
from app.models import DemoRole
from app.repository.status_choices import StatusChoiceRepository
from app.status_choice_models import StatusChoice, StatusChoiceRequest
from app.status_choices import add_status_choice

router = APIRouter()
Pool = Annotated[DatabasePool, Depends(get_pool)]


@router.get("/status-choices/{operation_id}", response_model=StatusChoice)
async def saved_status_choice(
    access: Access, operation_id: UUID, pool: Pool
) -> StatusChoice:
    return await StatusChoiceRepository(pool, access).get(operation_id)


@router.post("/status-choices", response_model=StatusChoice, status_code=201)
async def save_status_choice(
    access: Access,
    request: StatusChoiceRequest,
    pool: Pool,
    role: Annotated[DemoRole, Header(alias="X-Demo-Role")] = "proposer",
) -> StatusChoice:
    return await add_status_choice(StatusChoiceRepository(pool, access), request, role)
