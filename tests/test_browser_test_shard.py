"""Exercise the CI shard runner against actual pytest collection and failures."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parents[1] / "scripts/browser_test_shard.py"


@pytest.fixture
def browser_suite(tmp_path):
    assert RUNNER.is_file(), "The browser shard runner has not been implemented."
    runner = tmp_path / "scripts/browser_test_shard.py"
    runner.parent.mkdir()
    shutil.copyfile(RUNNER, runner)
    directory = tmp_path / "tests/e2e"
    directory.mkdir(parents=True)
    for index in range(9):
        parent = directory / "nested" if index == 8 else directory
        parent.mkdir(exist_ok=True)
        filename = "extra_test.py" if index == 8 else f"test_example_{index}.py"
        (parent / filename).write_text("def test_example():\n    assert True\n")
    return runner, directory


def invoke(runner, *arguments):
    return subprocess.run(
        [sys.executable, str(runner), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


def test_shards_collect_every_test_exactly_once(browser_suite):
    runner, _ = browser_suite
    collected = []
    for shard in range(1, 5):
        result = invoke(runner, str(shard), "4", "--collect-only", "-q")
        assert result.returncode == 0, result.stderr
        nodes = [
            line for line in result.stdout.splitlines() if "::test_example" in line
        ]
        assert nodes
        collected.extend(nodes)
    assert len(collected) == 9
    assert len(set(collected)) == 9
    assert any("nested/extra_test.py" in node for node in collected)


@pytest.mark.parametrize(
    "arguments", [("0", "4"), ("5", "4"), ("1", "0"), ("x", "4"), ("20", "20")]
)
def test_invalid_or_empty_shard_never_runs_the_whole_suite(browser_suite, arguments):
    runner, _ = browser_suite
    result = invoke(runner, *arguments)
    assert result.returncode == 2
    assert "error:" in result.stderr
    assert "passed" not in result.stdout


def test_pytest_failure_fails_the_shard(browser_suite):
    runner, directory = browser_suite
    (directory / "test_example_0.py").write_text(
        "def test_example():\n    assert False\n"
    )
    result = invoke(runner, "1", "1", "-q")
    assert result.returncode == 1
    assert "1 failed, 8 passed" in result.stdout
