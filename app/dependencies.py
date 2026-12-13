"""Shared request-scoped database pool dependency."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.auth_config import load_auth_settings
from app.auth_models import OperatorAccess, SessionAccess, WorkspaceAccess
from app.database import DatabasePool
from app.repository.workspaces import permanent_access
from app.rules.auth import AuthenticationRequired


def get_pool(request: Request) -> DatabasePool:
    pool: DatabasePool | None = getattr(request.app.state, "pool", None)
    if pool is None:
        raise HTTPException(503, "Database is not configured.")
    return pool


async def get_access(request: Request) -> WorkspaceAccess:
    access = getattr(request.state, "access", None)
    if isinstance(access, (SessionAccess, OperatorAccess)):
        return access
    if load_auth_settings().disabled:
        return await permanent_access(get_pool(request))
    raise AuthenticationRequired("Authentication required.")


Access = Annotated[WorkspaceAccess, Depends(get_access)]
