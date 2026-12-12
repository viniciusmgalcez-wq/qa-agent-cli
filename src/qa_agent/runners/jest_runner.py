"""jest e vitest pelo binário local do projeto. Sem npx e sem shell."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from qa_agent.errors import UsageError
from qa_agent.runners.base import RunResult
from qa_agent.safety import RUN_TIMEOUT_SECONDS, truncate_output


def run_jest(test_path: Path, work_dir: Path, search_root: Path) -> RunResult:
    return _run_node("jest", test_path, work_dir, search_root)


def run_vitest(test_path: Path, work_dir: Path, search_root: Path) -> RunResult:
    return _run_node("vitest", test_path, work_dir, search_root)


def _run_node(tool: str, test_path: Path, work_dir: Path, search_root: Path) -> RunResult:
    project = _project_root(test_path.parent, search_root)
    if not (project / "package.json").is_file():
        project = _project_root(work_dir, search_root)
    binary = _local_bin(project, tool, search_root)
    if tool == "vitest":
        command = [str(binary), "run", "--reporter=verbose", str(test_path)]
    else:
        command = [str(binary), "--runInBand", "--watchAll=false", "--colors=false", str(test_path)]
    try:
        completed = subprocess.run(
            command,
            cwd=project,
            capture_output=True,
            timeout=RUN_TIMEOUT_SECONDS,
            check=False,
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


def _project_root(start: Path, search_root: Path) -> Path:
    current = start.resolve()
    boundary = search_root.resolve()
    while True:
        if (current / "package.json").is_file():
            return current
        if current == boundary or current.parent == current:
            return start.resolve()
        current = current.parent


def _local_bin(project: Path, tool: str, search_root: Path) -> Path:
    binary = project / "node_modules" / ".bin" / tool
    if not binary.is_file():
        raise UsageError(
            f"não achei node_modules/.bin/{tool} em {project}. "
            "Instale a dependência no projeto alvo; a CLI não baixa pacote."
        )
    resolved = binary.resolve()
    try:
        resolved.relative_to(search_root.resolve())
    except ValueError as exc:
        raise UsageError(f"o binário de {tool} aponta para fora do diretório atual") from exc
    if not os.access(binary, os.X_OK):
        raise UsageError(f"{tool} local não é executável")
    return binary
