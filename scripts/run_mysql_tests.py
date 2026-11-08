#!/usr/bin/env python3
"""Run the opt-in MySQL integration test.

The test starts its own isolated MySQL container, so Docker must be installed and running.
Existing databases and containers are not touched.

Usage, from the repo root with the shiokmart environment active:
    python scripts/run_mysql_tests.py

Works the same on Windows, macOS and Linux. The flag is set only for this run's child
process; your shell and .env are not changed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FLAG = "RUN_MYSQL_INTEGRATION"


def docker_problem() -> str | None:
    """Return a message if Docker cannot be used, otherwise None."""
    if shutil.which("docker") is None:
        return "Docker is not installed or not on PATH. Install Docker Desktop, then run this again."
    try:
        check = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return "Docker did not respond. Start Docker Desktop, wait for it to finish starting, then run this again."
    if check.returncode != 0:
        return "Docker is installed but not running. Start Docker Desktop, then run this again."
    return None


def main() -> int:
    problem = docker_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 2
    env = dict(os.environ, **{FLAG: "1"})
    # Use the same interpreter that started this script, so the active environment is used.
    command = [sys.executable, "-m", "unittest", "tests.test_mysql_integration", "-v"]
    return subprocess.run(command, cwd=REPO, env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
