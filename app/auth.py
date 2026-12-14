"""Credential verification with no database connection held during hashing."""

import secrets

from app.auth_config import AuthConfigurationError, AuthSettings
from app.auth_models import IssuedSession, LoginRequest, VerifiedLogin
from app.database import DatabasePool
from app.demo_config import load_demo_settings
from app.passwords import verify_owner_password
from app.repository.auth_accounts import OwnerAccountRepository
from app.repository.auth_sessions import SessionRepository
from app.repository.auth_throttle import reserve_login_attempt
from app.rules.auth import AuthenticationRequired, normalize_owner_username
from app.turnstile import verify_turnstile


async def authenticate_login(
    pool: DatabasePool,
    request: LoginRequest,
    prior_cookie: str | None,
    expected_prior: str,
    settings: AuthSettings,
) -> IssuedSession:
    await reserve_login_attempt(pool, exact_demo=request.username == "demo")
    challenge = None
    if request.username == "demo":
        configured = settings.demo_password.get_secret_value()
        if not configured.strip():
            raise AuthConfigurationError("Demo login is unavailable.")
        challenge = await verify_turnstile(
            request.turnstile_token, load_demo_settings()
        )
        name_matches = secrets.compare_digest(request.username.encode(), b"demo")
        password_matches = secrets.compare_digest(
            request.password.get_secret_value().encode(), configured.encode()
        )
        if not name_matches or not password_matches:
            raise AuthenticationRequired("The username or password is incorrect.")
        candidate = VerifiedLogin(kind="demo")
    else:
        candidate = await _owner_login(pool, request)
    sessions = SessionRepository(pool)
    prior = None
    if prior_cookie:
        try:
            prior = await sessions.resolve(prior_cookie)
        except AuthenticationRequired:
            pass
    return await sessions.replace(candidate, prior, expected_prior, challenge=challenge)


async def _owner_login(pool: DatabasePool, request: LoginRequest) -> VerifiedLogin:
    try:
        username = normalize_owner_username(request.username)
    except ValueError:
        username = ""
    owner = await OwnerAccountRepository(pool).find(username)
    encoded = owner.password_hash.get_secret_value() if owner else None
    valid = await verify_owner_password(request.password, encoded)
    if not valid or owner is None:
        raise AuthenticationRequired("The username or password is incorrect.")
    return VerifiedLogin(
        kind="permanent",
        owner_account_id=owner.id,
        credential_version=owner.credential_version,
        workspace_id=owner.workspace_id,
    )
