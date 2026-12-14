"""Validated private credentials and immutable server-owned access contexts."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator


class FrozenAuth(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SessionAccess(FrozenAuth):
    mode: Literal["session"] = "session"
    session_id: int = Field(gt=0)
    context_id: UUID
    workspace_id: int = Field(gt=0)
    kind: Literal["demo", "permanent"]
    owner_account_id: int | None = None
    credential_version: int | None = None
    demo_generation: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def valid_owner(self) -> "SessionAccess":
        owner = (
            self.owner_account_id is not None and self.credential_version is not None
        )
        if (self.kind == "permanent") != owner:
            raise ValueError("Session ownership is invalid.")
        if self.kind == "demo" and (
            self.owner_account_id is not None
            or self.credential_version is not None
            or self.demo_generation is None
        ):
            raise ValueError("Session ownership is invalid.")
        if self.kind == "permanent" and self.demo_generation is not None:
            raise ValueError("Session ownership is invalid.")
        return self


class OperatorAccess(FrozenAuth):
    mode: Literal["operator"] = "operator"
    workspace_id: int = Field(gt=0)


WorkspaceAccess = Annotated[SessionAccess | OperatorAccess, Field(discriminator="mode")]


class LoginRequest(FrozenAuth):
    username: str
    password: SecretStr
    turnstile_token: SecretStr | None = Field(default=None, max_length=2048)


class StoredOwner(FrozenAuth):
    id: int
    username: str
    password_hash: SecretStr
    workspace_id: int
    credential_version: int


class SessionInfo(FrozenAuth):
    authenticated: Literal[True] = True
    context_id: UUID
    workspace_id: int
    kind: Literal["demo", "permanent"]
    expires_at: datetime
    can_manage_sources: bool
    development: bool = False


class VerifiedLogin(FrozenAuth):
    kind: Literal["demo", "permanent"]
    owner_account_id: int | None = None
    credential_version: int | None = None
    workspace_id: int | None = None


class IssuedSession(FrozenAuth):
    token: SecretStr
    info: SessionInfo
