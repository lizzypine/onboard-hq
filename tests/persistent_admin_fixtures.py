"""Synthetic credentials and explicit sessions for the two permanent accounts."""

from pydantic import SecretStr

from app.auth_models import VerifiedLogin
from app.passwords import hash_owner_password
from app.repository.auth_accounts import OwnerAccountRepository

PRIMARY_USERNAME = "lizzypine"
PRIMARY_PASSWORD = "synthetic primary private password"
ADMIN_USERNAME = "demo-persistent-storage"
ADMIN_PASSWORD = "synthetic persistent private password"


async def create_shared_admins(pool):
    repo = OwnerAccountRepository(pool)
    primary = await repo.create(PRIMARY_USERNAME, await hash_owner_password(SecretStr(PRIMARY_PASSWORD)))
    admin = await repo.create_persistent_admin(await hash_owner_password(SecretStr(ADMIN_PASSWORD)))
    return primary, admin


async def issue_permanent(sessions, owner):
    return await sessions.replace(
        VerifiedLogin(kind="permanent", owner_account_id=owner.id,
                      credential_version=owner.credential_version, workspace_id=owner.workspace_id),
        None, "anonymous",
    )
