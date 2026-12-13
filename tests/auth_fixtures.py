"""Explicit permanent access for guarded test/operator repositories only."""

import os
import pty
import select
import subprocess
import sys
import time
from contextlib import contextmanager

import psycopg

from app.auth_models import OperatorAccess
from tests.database import APPLICATION_DATABASE_URL, ROOT, require_disposable_database


def operator_access(pool):
    require_disposable_database(pool.conninfo, APPLICATION_DATABASE_URL)
    with psycopg.connect(pool.conninfo) as conn:
        row = conn.execute("SELECT id FROM workspaces WHERE kind='permanent'").fetchone()
        assert row is not None
        return OperatorAccess(workspace_id=row[0])


async def workspace_id(conn):
    row = await (await conn.execute("SELECT id FROM workspaces WHERE kind='permanent'")).fetchone()
    assert row is not None
    return row["id"]


@contextmanager
def authenticated_client(monkeypatch, url):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.test_demo_auth import ORIGIN, PASSWORD, sign_in

    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("DEMO_AUTH_DISABLED", "false")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    with TestClient(create_app(), base_url=ORIGIN) as client:
        response = sign_in(client)
        assert response.status_code == 200, response.text
        client.headers.update({"X-Session-Context": response.json()["context_id"], "Origin": ORIGIN, "X-Onboard-Request": "1"})
        yield client


def run_private_cli(url, operation, username, password):
    """Drive real hidden terminal prompts with synthetic test credentials only."""
    require_disposable_database(url, APPLICATION_DATABASE_URL)
    master, slave = pty.openpty()
    process = subprocess.Popen([sys.executable, "-m", "app.accounts", operation], cwd=ROOT,
        stdin=slave, stdout=slave, stderr=slave,
        env={"PATH": os.environ["PATH"], "PYTHONPATH": str(ROOT), "DATABASE_URL": url})
    os.close(slave)
    transcript = b""
    prompts = [(b"Personal username:", username), (b"Password:", password), (b"Confirm password:", password)]
    cursor = 0
    deadline = time.monotonic() + 15
    try:
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.05)[0]:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                transcript += chunk
                if cursor < len(prompts) and prompts[cursor][0] in transcript:
                    os.write(master, (prompts[cursor][1] + "\n").encode())
                    cursor += 1
            elif process.poll() is not None:
                break
        assert process.wait(timeout=3) == 0, transcript.decode(errors="replace")
        assert password.encode() not in transcript
        return transcript.decode(errors="replace")
    finally:
        os.close(master)
        if process.poll() is None:
            process.kill()
            process.wait()
