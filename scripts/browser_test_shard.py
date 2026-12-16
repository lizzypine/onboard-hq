"""Run one complete, deterministic slice of the browser test files."""

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", type=int, help="One-based shard number")
    parser.add_argument("total", type=int, help="Total number of shards")
    args, pytest_args = parser.parse_known_args()
    if not 1 <= args.shard <= args.total:
        parser.error("Require 1 <= shard <= total.")

    root = Path(__file__).resolve().parents[1]
    files = sorted(
        {
            path
            for pattern in ("test_*.py", "*_test.py")
            for path in (root / "tests/e2e").rglob(pattern)
        }
    )
    selected = files[args.shard - 1 :: args.total]
    if not selected:
        parser.error("This shard has no browser test files.")
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]

    print(
        f"Browser shard {args.shard}/{args.total}: {len(selected)} of {len(files)} files",
        flush=True,
    )
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            *[str(path.relative_to(root)) for path in selected],
            *pytest_args,
        ],
        cwd=root,
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
