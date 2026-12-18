"""Restricted-role fixtures must work with CI's password authentication."""

import os
import secrets
import socket
import subprocess
import sys

from psycopg.conninfo import make_conninfo

from tests.database import ROOT, require_disposable_database
from tests.local_postgres import LocalCluster, postgres_binaries, run_tool


def test_restricted_role_workflows_with_scram_authentication(tmp_path):
    password = secrets.token_urlsafe(24)
    password_file = tmp_path / "password"
    password_file.write_text(password)
    password_file.chmod(0o600)
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    url = (
        f"postgresql://postgres:{password}@127.0.0.1:{port}"
        "/onboard_hq_test_scram?sslmode=disable"
    )
    require_disposable_database(url, None)
    cluster = LocalCluster(tmp_path, postgres_binaries(), url)
    data = str(tmp_path / "data")
    try:
        run_tool(
            cluster,
            "initdb",
            "-D",
            data,
            "-U",
            "postgres",
            "-A",
            "scram-sha-256",
            "--pwfile",
            str(password_file),
            "--no-locale",
            "-E",
            "UTF8",
        )
        password_file.unlink()
        run_tool(
            cluster,
            "pg_ctl",
            "-D",
            data,
            "-l",
            str(tmp_path / "postgres.log"),
            "-o",
            f"-h 127.0.0.1 -p {port} -k ''",
            "start",
        )
        # createdb authenticates with the disposable administrator credential.
        maintenance = make_conninfo(url, dbname="postgres")
        run_tool(
            cluster,
            "createdb",
            f"--maintenance-db={maintenance}",
            "onboard_hq_test_scram",
        )
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("DATABASE_", "TEST_DATABASE_", "PG"))
        }
        environment["TEST_DATABASE_URL"] = url
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "tests/test_database_app_role.py::test_app_grants_are_idempotent",
                "tests/test_database_app_role.py::test_restricted_role_http_demo_login_and_quotas",
            ],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        password_file.unlink(missing_ok=True)
        if (tmp_path / "data/postmaster.pid").exists():
            run_tool(cluster, "pg_ctl", "-D", data, "stop", "-m", "fast")
