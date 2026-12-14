"""Private control commands expose only aggregate state and never revive demos."""

import json
import os
import subprocess
import sys

import psycopg

from tests.database import ROOT
from tests.demo_fixtures import fill_demos


def command(url, operation):
    return subprocess.run(
        [sys.executable, "-m", "app.demo_control", operation],
        cwd=ROOT,
        env={"PATH": os.environ["PATH"], "DATABASE_URL": url},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def test_disable_enable_status_report_only_aggregate_state(db_url, seeded_provider):
    with psycopg.connect(db_url) as conn:
        fill_demos(conn, 2)
    before = command(db_url, "status")
    assert before.returncode == 0, before.stderr
    state = json.loads(before.stdout)
    assert state["enabled"] is True and state["generation"] == 1
    assert state["retained_demos"] == 2
    disabled = command(db_url, "disable")
    assert disabled.returncode == 0, disabled.stderr
    assert json.loads(disabled.stdout) == {"enabled": False, "generation": 2}
    enabled = command(db_url, "enable")
    assert enabled.returncode == 0, enabled.stderr
    assert json.loads(enabled.stdout) == {"enabled": True, "generation": 2}
    state = json.loads(command(db_url, "status").stdout)
    assert state["revoked_demos"] == 2
    assert all(isinstance(v, (int, bool)) for v in state.values())
    assert not {"token", "workspace_id", "username", "password"}.intersection(state)


def test_control_sql_failure_rolls_back_and_never_prints_payload(
    db_url, seeded_provider
):
    with psycopg.connect(db_url) as conn:
        conn.execute(
            "CREATE FUNCTION synthetic_reject_control() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'private-synthetic-payload'; END $$"
        )
        conn.execute(
            "CREATE TRIGGER synthetic_reject_control BEFORE UPDATE ON auth_demo_control FOR EACH ROW EXECUTE FUNCTION synthetic_reject_control()"
        )
    try:
        response = command(db_url, "disable")
        assert response.returncode == 1
        assert "private-synthetic-payload" not in response.stdout + response.stderr
        with psycopg.connect(db_url) as conn:
            assert conn.execute(
                "SELECT enabled,generation FROM auth_demo_control"
            ).fetchone() == (True, 1)
    finally:
        with psycopg.connect(db_url) as conn:
            conn.execute("DROP TRIGGER synthetic_reject_control ON auth_demo_control")
            conn.execute("DROP FUNCTION synthetic_reject_control()")


def test_private_cli_never_echoes_invalid_argument():
    response = command("not-a-database", "private-synthetic-argument")
    assert response.returncode == 2
    assert "private-synthetic-argument" not in response.stdout + response.stderr


def test_no_public_demo_control_or_cleanup_routes(client):
    paths = client.app.openapi()["paths"]
    assert "/demo/control" not in paths
    assert "/cleanup" not in paths
    assert "/demo/disable" not in paths


def test_cleanup_drain_cli_reports_only_aggregate_counts(db_url, seeded_provider):
    from tests.test_demo_cleanup_drain import expired_demos

    expired_demos(db_url, 3)
    result = subprocess.run(
        [sys.executable, "-m", "app.session_cleanup", "--drain"],
        cwd=ROOT,
        env={"PATH": os.environ["PATH"], "DATABASE_URL": db_url},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "attempted": 3,
        "deleted": 3,
        "skipped": 0,
        "remaining_expired": 0,
        "remaining_revoked": 0,
    }
