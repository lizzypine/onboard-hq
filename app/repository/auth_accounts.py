"""Private singleton account writes and atomic credential-version revocation."""

from app.auth_models import StoredOwner
from app.database import DatabasePool
from app.repository import connection
from app.rules.auth import normalize_owner_username

OWNER_COLUMNS = "id,username,password_hash,workspace_id,credential_version"


class OwnerAccountRepository:
    def __init__(self, pool: DatabasePool) -> None:
        self.pool = pool

    async def find(self, username: str) -> StoredOwner | None:
        async with connection(self.pool) as conn:
            row = await (
                await conn.execute(
                    f"SELECT {OWNER_COLUMNS} FROM owner_accounts WHERE username=%s",
                    (username,),
                )
            ).fetchone()
            return StoredOwner.model_validate(row) if row else None

    async def create(self, username: str, encoded_hash: str) -> StoredOwner:
        username = normalize_owner_username(username)
        async with connection(self.pool) as conn:
            await conn.execute("SELECT pg_advisory_xact_lock(11003,1)")
            if await (await conn.execute("SELECT id FROM owner_accounts")).fetchone():
                raise ValueError(
                    "The personal account already exists. Use reset-password to recover it."
                )
            row = await (
                await conn.execute(
                    f"""INSERT INTO owner_accounts(username,password_hash,workspace_id)
                SELECT %s,%s,id FROM workspaces WHERE kind='permanent' RETURNING {OWNER_COLUMNS}""",
                    (username, encoded_hash),
                )
            ).fetchone()
            if row is None:
                raise ValueError("The permanent workspace is not configured.")
            return StoredOwner.model_validate(row)

    async def reset_password(self, username: str, encoded_hash: str) -> None:
        username = normalize_owner_username(username)
        async with connection(self.pool) as conn:
            row = await (
                await conn.execute(
                    "SELECT id,workspace_id FROM owner_accounts WHERE username=%s",
                    (username,),
                )
            ).fetchone()
            if row is None:
                raise ValueError("The personal account was not found.")
            await conn.execute("SELECT pg_advisory_xact_lock(11001,%s)", (row["id"],))
            await conn.execute(
                "SELECT pg_advisory_xact_lock(11002,%s)", (row["workspace_id"],)
            )
            await conn.execute(
                "UPDATE owner_accounts SET password_hash=%s,credential_version=credential_version+1 WHERE id=%s",
                (encoded_hash, row["id"]),
            )
            await conn.execute(
                "DELETE FROM auth_sessions WHERE owner_account_id=%s", (row["id"],)
            )
