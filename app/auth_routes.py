"""HTTP wiring for the shared login form and private cookie sessions."""

import json
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError

from app.auth import authenticate_login
from app.auth_config import AuthConfigurationError, load_auth_settings
from app.auth_models import LoginRequest, SessionInfo
from app.database import DatabasePool
from app.demo_config import load_demo_settings
from app.dependencies import Access, get_pool
from app.login_page import render_login_page
from app.repository.auth_sessions import SessionRepository

router = APIRouter()
Pool = Annotated[DatabasePool, Depends(get_pool)]


@router.get("/login", response_class=HTMLResponse)
async def login_page() -> str:
    try:
        site_key = load_demo_settings().site_key
    except AuthConfigurationError:
        site_key = None
    return render_login_page(site_key)


@router.post("/auth/login")
async def login(request: Request, pool: Pool) -> JSONResponse:
    settings = load_auth_settings()
    limit = 4096 + 4 * len(settings.demo_password.get_secret_value().encode()) + 12288
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit:
            raise HTTPException(413, "The login request is too large.")
        raw.extend(chunk)
    try:
        credentials = LoginRequest.model_validate_json(raw)
    except (ValidationError, ValueError):
        raise HTTPException(422, "Enter a username and password.") from None
    issued = await authenticate_login(
        pool,
        credentials,
        request.cookies.get(settings.cookie_name),
        request.headers.get("x-session-context", ""),
        settings,
    )
    response = JSONResponse(json.loads(issued.info.model_dump_json()))
    response.set_cookie(
        settings.cookie_name,
        issued.token.get_secret_value(),
        max_age=28800,
        secure=settings.secure_cookie,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return response


@router.get("/auth/session", response_model=SessionInfo)
async def session(access: Access, pool: Pool) -> SessionInfo:
    if access.mode == "session":
        return await SessionRepository(pool).info(access)
    return SessionInfo(
        context_id=uuid5(
            NAMESPACE_URL, f"onboard-hq:development:{access.workspace_id}"
        ),
        workspace_id=access.workspace_id,
        kind="permanent",
        expires_at=datetime.now(UTC) + timedelta(hours=8),
        can_manage_sources=True,
        development=True,
    )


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
