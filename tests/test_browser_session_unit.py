"""Deterministic browser event ordering with the actual ES modules."""

import subprocess

import pytest

from tests.database import ROOT


@pytest.mark.parametrize("scenario", ["stale-check", "revoked-frame"])
def test_session_event_ordering(scenario):
    result = subprocess.run(["node", str(ROOT / "tests/js/session-races.mjs"), str(ROOT / "app/static/session.js"), scenario], capture_output=True, text=True, check=False, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr
