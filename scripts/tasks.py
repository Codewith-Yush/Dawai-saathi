"""Cross-platform task runner replacing Make on Windows/Linux/macOS."""

from __future__ import annotations

import argparse
import subprocess
import sys


def _run(cmd: list[str]) -> int:
    print(f"> {' '.join(cmd)}")
    return subprocess.call(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(description="Dawai Saathi task runner")
    parser.add_argument(
        "task",
        choices=["lint", "format", "test", "check", "precommit"],
        help="Task to execute",
    )
    args = parser.parse_args()

    py = sys.executable
    if args.task == "lint":
        rc = _run([py, "-m", "ruff", "check", "."])
        if rc != 0:
            return rc
        return _run([py, "-m", "ruff", "format", "--check", "."])
    if args.task == "format":
        return _run([py, "-m", "ruff", "format", "."])
    if args.task == "test":
        return _run([py, "-m", "pytest", "-v"])
    if args.task == "precommit":
        return _run([py, "scripts/precommit_checks.py"])
    if args.task == "check":
        for step in (
            [py, "scripts/precommit_checks.py"],
            [py, "-m", "ruff", "check", "."],
            [py, "-m", "ruff", "format", "--check", "."],
            [py, "-m", "pytest", "-v"],
        ):
            rc = _run(step)
            if rc != 0:
                return rc
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
