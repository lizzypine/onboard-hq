"""Run the actual pre-workspace seed/workflow against its historical schema."""

import os
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.database import ROOT, require_disposable_database

PREWORKSPACE_REVISION = "9780ce3be10dded657ed9ca8dc387cd1b6737d76"


def initialize_preworkspace_history(url):
    require_disposable_database(url, os.environ.get("DATABASE_URL"))
    with TemporaryDirectory(prefix="onboard-preworkspace-") as directory:
        root = Path(directory)
        archive = root / "source.tar"
        subprocess.run(["git", "archive", "--format=tar", "--output", str(archive), PREWORKSPACE_REVISION, "app", "db", "tests"], cwd=ROOT, check=True, capture_output=True)
        with tarfile.open(archive) as contents:
            contents.extractall(root, filter="data")
        result = subprocess.run([sys.executable, "-c", "import asyncio,os; from tests.test_provider_additions_upgrade import initialize_history; asyncio.run(initialize_history(os.environ['TEST_DATABASE_URL']))"],
            cwd=root, env={"PATH": os.environ["PATH"], "PYTHONPATH": str(root), "TEST_DATABASE_URL": url},
            text=True, capture_output=True, check=False)
        assert result.returncode == 0, result.stderr
