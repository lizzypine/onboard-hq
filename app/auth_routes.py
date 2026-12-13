"""HTTP wiring for the shared login form and private cookie sessions."""

import json
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError

from app.auth import authenticate_login
from app.auth_config import load_auth_settings
from app.auth_models import LoginRequest, SessionInfo
from app.database import DatabasePool
from app.dependencies import Access, get_pool
from app.login_page import LOGIN_PAGE
from app.repository.auth_sessions import SessionRepository

router = APIRouter()
Pool = Annotated[DatabasePool, Depends(get_pool)]


@router.get("/login", response_class=HTMLResponse)
async def login_page() -> str:
    return LOGIN_PAGE


@router.post("/auth/login")
async def login(request: Request, pool: Pool) -> JSONResponse:
    settings = load_auth_settings()
    limit = 4096 + 4 * len(settings.demo_password.get_secret_value().encode())
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > limit:
            raise HTTPException(413, "The login request is too large.")
    try:
        credentials = LoginRequest.model_validate_json(raw)
    except (ValidationError, ValueError):
        raise HTTPException(422, "Enter a username and password.") from None
    issued = await authenticate_login(pool, credentials, request.cookies.get(settings.cookie_name),
                                      request.headers.get("x-session-context", ""), settings)
    response = JSONResponse(json.loads(issued.info.model_dump_json()))
    response.set_cookie(settings.cookie_name, issued.token.get_secret_value(), max_age=28800,
                        secure=settings.secure_cookie, httponly=True, samesite="lax", path="/")
    return response


@router.get("/auth/session", response_model=SessionInfo)
async def session(access: Access, pool: Pool) -> SessionInfo:
    if access.mode == "session":
        return await SessionRepository(pool).info(access)
    return SessionInfo(context_id=uuid5(NAMESPACE_URL, f"onboard-hq:development:{access.workspace_id}"),
                       workspace_id=access.workspace_id, kind="permanent", expires_at=datetime.now(UTC)+timedelta(hours=8),
                       can_manage_sources=True, development=True)


@router.post("/auth/logout")
async def logout(access: Access, pool: Pool) -> JSONResponse:
    removed = False
    if access.mode == "session":
        await SessionRepository(pool).logout(access)
        removed = access.kind == "demo"
    response = JSONResponse({"signed_out": True, "demo_data_removed": removed})
    # A delayed expiry header could erase a newer login from another tab.
    # Committed server revocation removes authority; the next login replaces it.
    return response
