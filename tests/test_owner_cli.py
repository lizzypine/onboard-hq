"""Account credentials never enter argv or noninteractive echoed input."""

import getpass
import os
import subprocess
import sys
import warnings

import pytest

from tests.database import ROOT


@pytest.mark.parametrize("operation", ["create-owner", "create-persistent-admin", "reset-password"])
def test_cli_refuses_non_tty_without_echoing_password(operation):
    result = subprocess.run(
        [sys.executable, "-m", "app.accounts", operation],
        cwd=ROOT,
        input="synthetic-do-not-echo\n",
        text=True,
        capture_output=True,
        env={"PATH": os.environ["PATH"], "PYTHONPATH": str(ROOT)},
        check=False,
    )
    assert result.returncode != 0
    assert "private terminal" in result.stderr.lower()
    assert "synthetic-do-not-echo" not in result.stdout + result.stderr


def test_private_account_help_has_no_password_argument():
    result = subprocess.run(
        [sys.executable, "-m", "app.accounts", "--help"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert "create-owner" in result.stdout and "reset-password" in result.stdout
    assert "--password" not in result.stdout


def test_hidden_input_fallback_is_refused_before_password_is_read(monkeypatch):
    from app.accounts import read_credentials
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "owner")
    def fallback(_):
        warnings.warn("Hidden input is unavailable", getpass.GetPassWarning)
        return "synthetic must not echo"
    monkeypatch.setattr(getpass, "getpass", fallback)
    with pytest.raises(ValueError, match="[Hh]idden"):
        read_credentials()


@pytest.mark.parametrize("operation", ["create-owner", "create-persistent-admin", "reset-password"])
def test_unsupported_password_arguments_are_not_echoed(operation):
    result = subprocess.run([sys.executable, "-m", "app.accounts", operation, "--password", "synthetic-secret-in-argv"],
        cwd=ROOT, text=True, capture_output=True, check=False)
    assert result.returncode != 0
    assert "synthetic-secret-in-argv" not in result.stdout + result.stderr


def test_private_cli_creates_and_recovers_account_in_real_hidden_terminal(db_url):
    import asyncio

    import psycopg
    from pydantic import SecretStr

    from app.passwords import verify_owner_password
    from tests.auth_fixtures import run_private_cli
    first, second = "synthetic private password one", "synthetic private password two"
    assert "Personal account created" in run_private_cli(db_url, "create-owner", "private.owner", first)
    assert "Saved data retained" in run_private_cli(db_url, "reset-password", "private.owner", second)
    with psycopg.connect(db_url) as conn:
        username, encoded, version = conn.execute("SELECT username,password_hash,credential_version FROM owner_accounts").fetchone()
        assert username == "private.owner" and version == 2
        assert asyncio.run(verify_owner_password(SecretStr(second), encoded))
        assert not asyncio.run(verify_owner_password(SecretStr(first), encoded))


def test_fixed_admin_cli_creates_only_named_account_in_hidden_terminal(db_url):
    import asyncio

    import psycopg
    from pydantic import SecretStr

    from app.passwords import verify_owner_password
    from tests.auth_fixtures import run_private_cli

    primary_password = "synthetic primary private password"
    admin_password = "synthetic admin private password"
    replacement = "synthetic changed admin password"
    run_private_cli(db_url, "create-owner", "lizzypine", primary_password)
    with psycopg.connect(db_url) as conn:
        before = conn.execute("SELECT id,password_hash,credential_version,workspace_id FROM owner_accounts").fetchone()
    output = run_private_cli(db_url, "create-persistent-admin", None, admin_password)
    assert "Persistent administrator created" in output
    assert "Personal username:" not in output
    run_private_cli(db_url, "reset-password", "demo-persistent-storage", replacement)
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT id,password_hash,credential_version,workspace_id FROM owner_accounts WHERE username='lizzypine'").fetchone() == before
        name, kind, encoded, version, workspace = conn.execute(
            "SELECT username,account_kind,password_hash,credential_version,workspace_id FROM owner_accounts WHERE username='demo-persistent-storage'"
        ).fetchone()
        assert (name, kind, version, workspace) == ("demo-persistent-storage", "persistent_demo_admin", 2, before[3])
        assert asyncio.run(verify_owner_password(SecretStr(replacement), encoded))
        assert not asyncio.run(verify_owner_password(SecretStr(admin_password), encoded))


def test_fixed_admin_cli_requires_primary_and_rejects_duplicate(db_url):
    import psycopg

    from tests.auth_fixtures import run_private_cli

    password = "synthetic hidden administrator password"
    output = run_private_cli(db_url, "create-persistent-admin", None, password, expected_returncode=1)
    assert "primary" in output
    run_private_cli(db_url, "create-owner", "lizzypine", "synthetic primary password")
    run_private_cli(db_url, "create-persistent-admin", None, password)
    with psycopg.connect(db_url) as conn:
        before = conn.execute("SELECT id,password_hash,credential_version,workspace_id FROM owner_accounts ORDER BY id").fetchall()
    output = run_private_cli(db_url, "create-persistent-admin", None, "synthetic replacement password", expected_returncode=1)
    assert "already exists" in output
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT id,password_hash,credential_version,workspace_id FROM owner_accounts ORDER BY id").fetchall() == before
