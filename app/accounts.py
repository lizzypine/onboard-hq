"""Explicit private owner-account provisioning and password recovery CLI."""

import argparse
import asyncio
import getpass
import sys
import warnings
from typing import Never

from pydantic import SecretStr

from app.database import (
    DatabaseConfigurationError,
    DatabaseUnavailable,
    create_pool,
    database_url,
)
from app.passwords import hash_owner_password
from app.repository.auth_accounts import OwnerAccountRepository
from app.rules.auth import (
    PERSISTENT_ADMIN_USERNAME,
    PasswordBusy,
    normalize_owner_username,
    validate_owner_password,
)


class PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        self.exit(2, "Invalid account command. Use --help for supported commands.\n")


def hidden_password(prompt: str) -> str:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            return getpass.getpass(prompt)
    except getpass.GetPassWarning:
        raise ValueError("Hidden password input is unavailable. Use a private terminal.") from None


def read_credentials(*, fixed_username: str | None = None) -> tuple[str, SecretStr]:
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError(
            "Run this command in a private terminal with hidden password input."
        )
    username = normalize_owner_username(
        fixed_username if fixed_username is not None else input("Personal username: ")
    )
    password = validate_owner_password(hidden_password("Password: "))
    if password != hidden_password("Confirm password: "):
        raise ValueError("The passwords did not match.")
    return username, SecretStr(password)


async def provision(operation: str, username: str, password: SecretStr) -> None:
    encoded = await hash_owner_password(password)
    async with create_pool(database_url()) as pool:
        repo = OwnerAccountRepository(pool)
        if operation == "create-owner":
            await repo.create(username, encoded)
        elif operation == "create-persistent-admin":
            await repo.create_persistent_admin(encoded)
        else:
            await repo.reset_password(username, encoded)


def main() -> int:
    parser = PrivateArgumentParser(
        description="Privately provision or recover the two permanent accounts."
    )
    parser.add_argument(
        "operation", choices=("create-owner", "create-persistent-admin", "reset-password")
    )
    args = parser.parse_args()
    try:
        username, password = read_credentials(
            fixed_username=PERSISTENT_ADMIN_USERNAME
            if args.operation == "create-persistent-admin"
            else None
        )
        asyncio.run(provision(args.operation, username, password))
    except (
        ValueError,
        DatabaseConfigurationError,
        DatabaseUnavailable,
        PasswordBusy,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("Account operation cancelled.", file=sys.stderr)
        return 1
    messages = {
        "create-owner": "Personal account created.",
        "create-persistent-admin": "Persistent administrator created.",
        "reset-password": "Password reset; personal sessions signed out. Saved data retained.",
    }
    print(messages[args.operation])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
