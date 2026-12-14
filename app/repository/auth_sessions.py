"""Opaque session receipts and atomic account-sensitive login/logout changes."""

import hashlib
import secrets
from collections.abc import Awaitable, Callable

from pydantic import SecretStr

from app.auth_models import IssuedSession, SessionAccess, SessionInfo, VerifiedLogin
from app.database import DatabasePool
from app.demo_models import VerifiedChallenge
from app.repository import connection
from app.repository.demo_admission import admit_demo_workspace, claim_demo_challenge
from app.repository.demo_control import lock_demo_control
from app.repository.workspaces import (
    Conn,
    check_access,
    delete_demo_workspace,
    lock_access,
    scoped_connection,
)
from app.rules.auth import AuthenticationRequired, SessionChanged

Initializer = Callable[[Conn, int], Awaitable[object]]
SESSION_COLUMNS = "s.id AS session_id,s.context_id,s.workspace_id,s.workspace_kind AS kind,s.owner_account_id,s.credential_version,s.demo_generation"


def session_info(access: SessionAccess, expires_at) -> SessionInfo:
    return SessionInfo(
        context_id=access.context_id,
        workspace_id=access.workspace_id,
        kind=access.kind,
        expires_at=expires_at,
        can_manage_sources=access.kind == "permanent",
    )


class SessionRepository:
    def __init__(
        self, pool: DatabasePool, *, initializer: Initializer | None = None
    ) -> None:
        self.pool = pool
        self.initializer = initializer

    async def resolve(
        self, token: str, *, allow_expired: bool = False
    ) -> SessionAccess:
        if not 1 <= len(token) <= 256:
            raise AuthenticationRequired("Authentication required.")
        async with connection(self.pool) as conn:
            row = await (
                await conn.execute(
                    f"""SELECT {SESSION_COLUMNS} FROM auth_sessions s LEFT JOIN owner_accounts a ON a.id=s.owner_account_id
                WHERE s.token_digest=%s AND (%s OR s.expires_at>clock_timestamp())
                AND (s.workspace_kind='demo' OR s.credential_version=a.credential_version)
                AND (s.workspace_kind='permanent' OR EXISTS(SELECT FROM auth_demo_control d WHERE d.singleton AND d.enabled AND d.generation=s.demo_generation))""",
                    (hashlib.sha256(token.encode()).digest(), allow_expired),
                )
            ).fetchone()
            if row is None:
                raise AuthenticationRequired("Authentication required.")
            return SessionAccess.model_validate(row)

    async def info(self, access: SessionAccess) -> SessionInfo:
        async with scoped_connection(self.pool, access) as conn:
            row = await (
                await conn.execute(
                    "SELECT expires_at FROM auth_sessions WHERE id=%s",
                    (access.session_id,),
                )
            ).fetchone()
            if row is None:
                raise AuthenticationRequired("Authentication required.")
            return session_info(access, row["expires_at"])

    async def _initialize(self, conn: Conn, workspace_id: int) -> None:
        if self.initializer is not None:
            await self.initializer(conn, workspace_id)
        else:
            from app.repository.demo_baseline import initialize_demo

            await initialize_demo(conn, workspace_id)

    async def replace(
        self,
        candidate: VerifiedLogin,
        prior: SessionAccess | None,
        expected_prior: str,
        *,
        challenge: VerifiedChallenge | None = None,
    ) -> IssuedSession:
        if expected_prior != (str(prior.context_id) if prior else "anonymous"):
            raise SessionChanged("The session changed. Reload before continuing.")
        async with connection(self.pool) as conn:
            generation = await self._transition_locks(conn, candidate, prior)
            if candidate.kind == "demo":
                await claim_demo_challenge(conn, challenge)
            workspace_id = await self._destination(conn, candidate)
            for scope_id in sorted(
                {workspace_id, *([prior.workspace_id] if prior else [])}
            ):
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(11002,%s)", (scope_id,)
                )
            if prior:
                try:
                    await check_access(conn, prior)
                except AuthenticationRequired:
                    raise SessionChanged(
                        "The session changed. Reload before continuing."
                    ) from None
            if candidate.kind == "demo":
                await conn.execute(
                    "INSERT INTO demo_usage(workspace_id) VALUES (%s)", (workspace_id,)
                )
                await self._initialize(conn, workspace_id)
            issued = await self._issue(conn, candidate, workspace_id, generation)
            if prior:
                await self._remove(conn, prior)
            return issued

    async def _transition_locks(
        self,
        conn: Conn,
        candidate: VerifiedLogin,
        prior: SessionAccess | None,
    ) -> int | None:
        if candidate.kind == "demo" or (prior is not None and prior.kind == "demo"):
            await lock_demo_control(conn)
        accounts = {
            i
            for i in (
                candidate.owner_account_id,
                prior.owner_account_id if prior else None,
            )
            if i is not None
        }
        for account_id in sorted(accounts):
            await conn.execute(
                "SELECT pg_advisory_xact_lock_shared(11001,%s)", (account_id,)
            )
        return (
            await admit_demo_workspace(conn, prior)
            if candidate.kind == "demo"
            else None
        )

    async def _issue(
        self,
        conn: Conn,
        candidate: VerifiedLogin,
        workspace_id: int,
        generation: int | None,
    ) -> IssuedSession:
        token = secrets.token_urlsafe(32)
        row = await (
            await conn.execute(
                """INSERT INTO auth_sessions(workspace_id,workspace_kind,owner_account_id,credential_version,token_digest,expires_at,demo_generation)
            VALUES (%s,%s,%s,%s,%s,clock_timestamp()+interval '8 hours',%s) RETURNING id,context_id,expires_at""",
                (
                    workspace_id,
                    candidate.kind,
                    candidate.owner_account_id,
                    candidate.credential_version,
                    hashlib.sha256(token.encode()).digest(),
                    generation,
                ),
            )
        ).fetchone()
        if row is None:
            raise AuthenticationRequired("Authentication is unavailable.")
        access = SessionAccess(
            session_id=row["id"],
            context_id=row["context_id"],
            workspace_id=workspace_id,
            kind=candidate.kind,
            owner_account_id=candidate.owner_account_id,
            credential_version=candidate.credential_version,
            demo_generation=generation,
        )
        return IssuedSession(
            token=SecretStr(token), info=session_info(access, row["expires_at"])
        )

    async def _destination(self, conn: Conn, candidate: VerifiedLogin) -> int:
        if candidate.kind == "demo":
            row = await (
                await conn.execute(
                    "INSERT INTO workspaces(kind) VALUES ('demo') RETURNING id"
                )
            ).fetchone()
        else:
            row = await (
                await conn.execute(
                    "SELECT workspace_id AS id FROM owner_accounts WHERE id=%s AND workspace_id=%s AND credential_version=%s FOR SHARE",
                    (
                        candidate.owner_account_id,
                        candidate.workspace_id,
                        candidate.credential_version,
                    ),
                )
            ).fetchone()
        if row is None:
            raise AuthenticationRequired("Authentication required.")
        return int(row["id"])

    async def _remove(self, conn: Conn, access: SessionAccess) -> None:
        if access.kind == "demo":
            await delete_demo_workspace(conn, access.workspace_id)
        else:
            await conn.execute(
                "DELETE FROM auth_sessions WHERE id=%s", (access.session_id,)
            )

    async def logout(self, access: SessionAccess) -> None:
        async with connection(self.pool) as conn:
            await lock_access(conn, access, exclusive=True)
            await check_access(conn, access, allow_expired=True)
            await self._remove(conn, access)
