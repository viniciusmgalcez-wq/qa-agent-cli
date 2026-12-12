"""pytest -q no interpretador que está rodando a CLI."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from qa_agent.runners.base import RunResult
from qa_agent.safety import RUN_TIMEOUT_SECONDS, truncate_output


def run_pytest(test_path: Path, work_dir: Path) -> RunResult:
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--tb=short",
        "--rootdir",
        str(work_dir),
        "--confcutdir",
        str(work_dir),
        "-o",
        "addopts=",
        "-p",
        "no:cacheprovider",
        str(test_path),
    ]
    return _run(command, work_dir)


def _run(command: list[str], work_dir: Path) -> RunResult:
    try:
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            command,
            cwd=work_dir,
            capture_output=True,
            timeout=RUN_TIMEOUT_SECONDS,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return RunResult(
            command=command,
            exit_code=124,
            output=f"timeout após {RUN_TIMEOUT_SECONDS}s",
            passed=False,
            timed_out=True,
        )
    output = (completed.stdout + completed.stderr).decode("utf-8", errors="replace")
    return RunResult(
        command=command,
        exit_code=completed.returncode,
        output=truncate_output(output),
        passed=completed.returncode == 0,
    )
