"""Loop gerar teste → rodar runner fixo → aplicar um unified diff."""

from __future__ import annotations

import difflib
import os
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from qa_agent.context import SourceFile
from qa_agent.errors import ContractError, PatchError
from qa_agent.llm.client import AgentAction, Llm
from qa_agent.llm.prompts import initial_user_message, repair_user_message
from qa_agent.patch import added_lines, apply_unified_diff
from qa_agent.runners.base import RunResult
from qa_agent.safety import Scope, screen_generated, validate_syntax


class Runner(Protocol):
    def __call__(self, test_path: Path) -> RunResult:
        """Executa só o arquivo de teste que a CLI acabou de validar."""


@dataclass(frozen=True)
class LoopResult:
    status: str
    iterations: int
    summary: str
    final_diff: str
    steps: tuple[str, ...]
    last_run: RunResult | None = None
    planned: AgentAction | None = None


def run_loop(
    scope: Scope,
    files: list[SourceFile],
    framework: str,
    client: Llm,
    runner: Runner,
    max_iter: int,
    dry_run: bool,
) -> LoopResult:
    originals = {item.path: item.text for item in files}
    touched: list[Path] = []
    steps: list[str] = []
    test_path: Path | None = None
    note: str | None = None
    last_run: RunResult | None = None

    for iteration in range(1, max_iter + 1):
        if test_path is None:
            action = client.complete(initial_user_message(files, framework))
            if action.action != "write_test":
                raise ContractError("a primeira ação precisa ser write_test")
            if dry_run:
                return LoopResult(
                    status="dry_run",
                    iterations=1,
                    summary=action.rationale,
                    final_diff="",
                    steps=(f"1 write_test {action.path} — {action.rationale}",),
                    planned=action,
                )
            test_path = _write_test(scope, action)
            originals[test_path] = ""
            touched.append(test_path)
            steps.append(f"{iteration} write_test {action.path} — {action.rationale}")
        else:
            if last_run is None:
                raise ContractError("reparo sem uma execução anterior")
            action = client.complete(
                repair_user_message(
                    _refresh(files),
                    test_path.relative_to(scope.root).as_posix(),
                    test_path.read_text(encoding="utf-8"),
                    last_run,
                    note,
                )
            )
            note = None
            if action.action == "stop":
                return _finish(
                    "stopped",
                    iteration,
                    action.rationale,
                    scope,
                    originals,
                    touched,
                    [*steps, f"{iteration} stop — {action.rationale}"],
                    last_run,
                )
            if action.action not in {"patch_code", "patch_test"}:
                raise ContractError("ação de reparo inválida")
            try:
                patched = _apply_patch(scope, action)
            except PatchError as exc:
                note = str(exc)
                steps.append(f"{iteration} {action.action} recusado — {exc}")
                continue
            if patched not in touched:
                touched.append(patched)
            steps.append(f"{iteration} {action.action} {action.path} — {action.rationale}")

        last_run = runner(test_path)
        steps.append(f"runner exit {last_run.exit_code}")
        if last_run.timed_out:
            return _finish(
                "stopped",
                iteration,
                "o runner excedeu o tempo limite",
                scope,
                originals,
                touched,
                steps,
                last_run,
            )
        if last_run.passed:
            return _finish(
                "green",
                iteration,
                "suíte verde",
                scope,
                originals,
                touched,
                steps,
                last_run,
            )

    return _finish(
        "red",
        max_iter,
        f"parou em {max_iter} iterações com a suíte vermelha",
        scope,
        originals,
        touched,
        steps,
        last_run,
    )


def _write_test(scope: Scope, action: AgentAction) -> Path:
    if action.content is None:
        raise ContractError("write_test sem content")
    screen_generated(action.content)
    path = scope.resolve("test", action.path)
    validate_syntax(path, action.content)
    _atomic_write(path, action.content)
    return path


def _apply_patch(scope: Scope, action: AgentAction) -> Path:
    if action.diff is None:
        raise ContractError("patch sem diff")
    screen_generated(added_lines(action.diff))
    kind = "code" if action.action == "patch_code" else "test"
    path = scope.resolve(kind, action.path)
    original = path.read_text(encoding="utf-8")
    updated = apply_unified_diff(original, action.diff, action.path)
    validate_syntax(path, updated)
    _atomic_write(path, updated)
    return path


def _refresh(files: list[SourceFile]) -> list[SourceFile]:
    refreshed: list[SourceFile] = []
    for item in files:
        if item.editable:
            refreshed.append(replace(item, text=item.path.read_text(encoding="utf-8")))
        else:
            refreshed.append(item)
    return refreshed


def _finish(
    status: str,
    iterations: int,
    summary: str,
    scope: Scope,
    originals: dict[Path, str],
    touched: list[Path],
    steps: list[str],
    last_run: RunResult | None,
) -> LoopResult:
    return LoopResult(
        status=status,
        iterations=iterations,
        summary=summary,
        final_diff=_final_diff(scope.root, originals, touched),
        steps=tuple(steps),
        last_run=last_run,
    )


def _final_diff(root: Path, originals: dict[Path, str], touched: list[Path]) -> str:
    chunks: list[str] = []
    for path in touched:
        before = originals.get(path, "")
        after = path.read_text(encoding="utf-8") if path.exists() else ""
        if before == after:
            continue
        relative = path.relative_to(root).as_posix()
        chunks.append(
            "".join(
                difflib.unified_diff(
                    before.splitlines(keepends=True),
                    after.splitlines(keepends=True),
                    fromfile=f"a/{relative}",
                    tofile=f"b/{relative}",
                )
            )
        )
    return "".join(chunks)


def _drop_bytecode(path: Path) -> None:
    cache = path.parent / "__pycache__"
    if not cache.is_dir():
        return
    for compiled in cache.glob(f"{path.stem}.*.pyc"):
        compiled.unlink(missing_ok=True)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".qa-", suffix=".qa-tmp")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
        _drop_bytecode(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
