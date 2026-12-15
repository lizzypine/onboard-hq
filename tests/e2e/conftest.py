"""Real HTTP server lifecycle with a guarded database and no application secrets."""

import os
import socket
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import pytest
from playwright.sync_api import sync_playwright

from tests.database import ROOT, require_disposable_database


class AppServer:
    def __init__(
        self,
        database_url,
        log_path,
        *,
        as_of: date = date(2026, 11, 11),
        source_root: Path = ROOT,
        demo_password: str | None = None,
        challenge: bool = False,
    ):
        require_disposable_database(database_url, None)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.source_root = source_root
        self.database_url = database_url
        self.scenario = "completed"
        self.as_of = as_of
        self.log_path = log_path
        self.process = None
        self.log_handle = None
        self.demo_password = demo_password
        self.challenge = challenge

    def start(self):
        require_disposable_database(self.database_url, None)
        self.log_handle = self.log_path.open("a")
        self.process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "tests.e2e.server",
                "--port",
                str(self.port),
                "--scenario",
                self.scenario,
                "--as-of",
                self.as_of.isoformat(),
            ],
            cwd=self.source_root,
            env={
                "PATH": os.environ["PATH"],
                "DATABASE_URL": self.database_url,
                "PYTHONPATH": str(self.source_root),
                "PYTHONUNBUFFERED": "1",
                "DISABLE_EMBEDDING_REQUESTS": "1",
                "DISABLE_SOURCE_FETCH": "1",
                "APP_ENV": "development",
                "APP_ORIGIN": self.url,
                "DEMO_AUTH_DISABLED": "false" if self.demo_password else "true",
                "DEMO_PASSWORD": self.demo_password or "",
                "TURNSTILE_DISABLED": "false" if self.challenge else "true",
                "TURNSTILE_SITE_KEY": "synthetic-site-key" if self.challenge else "",
                "TURNSTILE_SECRET_KEY": "synthetic-verification-secret" if self.challenge else "",
                "TURNSTILE_EXPECTED_HOSTNAME": "127.0.0.1" if self.challenge else "",
                "TEST_CHALLENGE": "1" if self.challenge else "0",
                "LOGFIRE_ENABLED": "false",
                "LOGFIRE_SEND_TO_LOGFIRE": "false",
            },
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"Test server exited; inspect {self.log_path}")
            try:
                path = "/healthz" if self.demo_password else ""
                with urlopen(self.url + path, timeout=0.3) as response:
                    if response.status == 200:
                        return
            except (URLError, TimeoutError):
                threading.Event().wait(0.05)
        raise RuntimeError(f"Test server did not become ready; inspect {self.log_path}")

    def stop(self):
        if self.process is not None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
            self.process = None
        if self.log_handle is not None:
            self.log_handle.close()
            self.log_handle = None

    def restart(self, scenario=None):
        self.stop()
        if scenario is not None:
            self.scenario = scenario
        self.start()


@pytest.fixture
def app_server(db_url, seeded_provider, tmp_path):
    server = AppServer(db_url, tmp_path / "test-server.log")
    try:
        server.start()
        yield server
    finally:
        server.stop()


@pytest.fixture
def protected_page(db_url, seeded_provider, tmp_path):
    """Use the real session login with synthetic credentials and a disposable database."""
    server = AppServer(db_url, tmp_path / "protected-browser.log", demo_password="synthetic-browser-demo-password")
    try:
        server.start()
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            context = browser.new_context()
            page = context.new_page()
            try:
                yield page, server
            finally:
                browser.close()
    finally:
        server.stop()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call":
        item.browser_test_failed = report.failed


@pytest.fixture
def page(app_server, request):
    """Close Playwright's event loop before the next synchronous/asyncio test."""
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        context = browser.new_context(timezone_id="Asia/Tokyo")
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        current_page = context.new_page()
        try:
            yield current_page
        finally:
            if getattr(request.node, "browser_test_failed", False):
                directory = ROOT / "test-results"
                directory.mkdir(exist_ok=True)
                context.tracing.stop(path=directory / (request.node.name + ".zip"))
            else:
                context.tracing.stop()
            context.close()
            browser.close()
