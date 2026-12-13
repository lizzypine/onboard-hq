"""Real password hashing keeps exact credentials and never returns plaintext."""

import asyncio

from pydantic import SecretStr


def test_salted_password_hashes_verify_exact_values_and_reject_unknown_accounts():
    from app.passwords import hash_owner_password, verify_owner_password

    async def scenario():
        password = SecretStr(" synthetic password with spaces ")
        first = await hash_owner_password(password)
        second = await hash_owner_password(password)
        assert first != second and first.startswith("$argon2id$")
        assert password.get_secret_value() not in first
        assert await verify_owner_password(password, first)
        assert not await verify_owner_password(SecretStr(password.get_secret_value().strip()), first)
        assert not await verify_owner_password(password, None)
        assert not await verify_owner_password(password, "invalid-hash")
    asyncio.run(scenario())
