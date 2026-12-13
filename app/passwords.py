"""Bounded off-loop library password hashing, with no credentials in errors."""

import asyncio
import secrets
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError
from pydantic import SecretStr

from app.rules.auth import PasswordBusy, validate_owner_password

_hashes = PasswordHash.recommended()
_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="owner-password")
_slots = threading.BoundedSemaphore(4)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hashes.hash(secrets.token_urlsafe(32))


async def _bounded[T](operation: Callable[[], T]) -> T:
    if not _slots.acquire(blocking=False):
        raise PasswordBusy("Authentication is busy. Please try again.")
    try:
        future = _workers.submit(operation)
    except RuntimeError:
        _slots.release()
        raise PasswordBusy("Authentication is unavailable.") from None
    future.add_done_callback(lambda _: _slots.release())
    try:
        return await asyncio.wait_for(
            asyncio.shield(asyncio.wrap_future(future)), timeout=10
        )
    except TimeoutError:
        raise PasswordBusy("Authentication is busy. Please try again.") from None


async def hash_owner_password(password: SecretStr) -> str:
    value = validate_owner_password(password.get_secret_value())
    return await _bounded(lambda: _hashes.hash(value))


async def verify_owner_password(password: SecretStr, encoded_hash: str | None) -> bool:
    def verify() -> bool:
        try:
            valid = _hashes.verify(
                password.get_secret_value(), encoded_hash or _dummy_hash()
            )
        except (PwdlibError, ValueError):
            return False
        return valid and encoded_hash is not None

    return await _bounded(verify)
