"""Pure private-account validation and authenticated capability rules."""

import re

from app.auth_models import WorkspaceAccess

PERSISTENT_ADMIN_USERNAME = "demo-persistent-storage"


class AuthenticationRequired(ValueError):
    """The cookie does not identify a current authenticated session."""


class SessionChanged(ValueError):
    """An operation belongs to a view that no longer matches its cookie."""


class AuthForbidden(ValueError):
    """The authenticated context does not have the required capability."""


class LoginLimited(ValueError):
    """The shared bounded login window is full."""


class PasswordBusy(RuntimeError):
    """Bounded password workers cannot accept more work."""


def normalize_owner_username(value: str) -> str:
    result = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,64}", result) or result == "demo":
        raise ValueError("Use a 3–64 character username; demo is reserved.")
    return result


def validate_owner_password(value: str) -> str:
    if not 15 <= len(value) <= 128:
        raise ValueError("Use a password containing 15–128 characters.")
    return value


def normalize_primary_username(value: str) -> str:
    username = normalize_owner_username(value)
    if username == PERSISTENT_ADMIN_USERNAME:
        raise ValueError("This username is reserved for the persistent administrator.")
    return username


def require_owner(access: WorkspaceAccess) -> None:
    if access.mode == "session" and access.kind != "permanent":
        raise AuthForbidden("This action requires the personal account.")
