"""Execute the container's server command against a synthetic application."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from tests.database import ROOT


def test_production_command_preserves_operational_logs_without_request_identity(
    tmp_path,
):
    command = next(
        line[4:]
        for line in (ROOT / "Dockerfile").read_text().splitlines()
        if line.startswith("CMD ")
    )
    package = tmp_path / "app"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "main.py").write_text(
        'from fastapi import FastAPI\napp=FastAPI()\n@app.get("/probe")\ndef probe(): return {"ok": True}\n'
    )
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {
        **os.environ,
        "PORT": str(port),
        "PYTHONPATH": str(tmp_path),
        "PYTHONUNBUFFERED": "1",
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
    }
    process = subprocess.Popen(
        json.loads(command),
        cwd=tmp_path,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        with httpx.Client(trust_env=False) as client:
            while True:
                try:
                    response = client.get(
                        f"http://127.0.0.1:{port}/probe?synthetic_private_query=1",
                        timeout=1,
                    )
                    assert response.json() == {"ok": True}
                    break
                except httpx.TransportError:
                    assert process.poll() is None and time.monotonic() < deadline
                    time.sleep(0.02)
    finally:
        process.terminate()
        output, _ = process.communicate(timeout=10)
    assert "Application startup complete" in output
    assert "synthetic_private_query" not in output
    assert "127.0.0.1" not in output
