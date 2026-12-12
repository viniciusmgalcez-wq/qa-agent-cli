"""Lê o alvo e um contexto mínimo de imports vizinhos."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from qa_agent.errors import SafetyError, UsageError
from qa_agent.safety import IGNORE_DIRS, MAX_FILE_CHARS, SOURCE_SUFFIXES, Scope, is_test_path

MAX_SOURCES = 20
MAX_NEIGHBORS = 5
MAX_NEIGHBOR_CHARS = 8_000


@dataclass(frozen=True)
class SourceFile:
    relative: str
    path: Path
    text: str
    editable: bool


def load_context(scope: Scope) -> list[SourceFile]:
    if scope.single_file:
        return _load_file(scope)
    return _load_directory(scope)


def framework_for(files: list[SourceFile], requested: str) -> str:
    suffixes = {Path(item.relative).suffix for item in files if item.editable}
    python = bool(suffixes & {".py"})
    node = bool(suffixes & (SOURCE_SUFFIXES - {".py"}))
    if requested == "auto":
        if python and node:
            raise UsageError("a pasta mistura Python e JS/TS; passe --framework")
        if python:
            return "pytest"
        if node:
            return _detect_node_framework(files)
        raise UsageError("nenhum fonte suportado no caminho")
    if requested == "pytest" and node and not python:
        raise UsageError("pytest não roda arquivo JS/TS")
    if requested in {"jest", "vitest"} and python and not node:
        raise UsageError(f"{requested} não roda arquivo Python")
    if requested not in {"pytest", "jest", "vitest"}:
        raise UsageError("framework deve ser auto, pytest, vitest ou jest")
    return requested


def _detect_node_framework(files: list[SourceFile]) -> str:
    start = files[0].path.parent
    current = start
    for _ in range(8):
        package = current / "package.json"
        if package.is_file():
            text = package.read_text(encoding="utf-8")
            if "vitest" in text:
                return "vitest"
            if "jest" in text:
                return "jest"
            break
        if current.parent == current:
            break
        current = current.parent
    raise UsageError("não achei vitest nem jest no package.json; passe --framework")


def _load_file(scope: Scope) -> list[SourceFile]:
    target = _read_editable(scope.target, scope.root)
    files = [target]
    if target.path.suffix == ".py":
        files.extend(_neighbors(scope, target.text))
    return files


def _load_directory(scope: Scope) -> list[SourceFile]:
    found: list[Path] = []
    for path in _walk(scope.root):
        if path.suffix not in SOURCE_SUFFIXES or is_test_path(path):
            continue
        found.append(path)
    found.sort()
    if not found:
        raise UsageError("a pasta não tem módulo de produção suportado")
    if len(found) > MAX_SOURCES:
        found = found[:MAX_SOURCES]
    return [_read_editable(path, scope.root) for path in found]


def _read_editable(path: Path, root: Path) -> SourceFile:
    text = _read(path)
    if len(text) > MAX_FILE_CHARS:
        raise SafetyError(f"{path.name} passa de {MAX_FILE_CHARS} caracteres")
    relative = path.relative_to(root).as_posix()
    return SourceFile(relative=relative, path=path, text=text, editable=True)


def _neighbors(scope: Scope, source: str) -> list[SourceFile]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise SafetyError(f"não consegui ler o módulo: {exc.msg}") from exc
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level <= 1:
            names.append(node.module.split(".", 1)[0])
    neighbors: list[SourceFile] = []
    seen: set[Path] = set()
    for name in names:
        candidate = scope.root / f"{name}.py"
        if not candidate.is_file() or candidate.resolve() == scope.target.resolve():
            continue
        if candidate.resolve() in seen or not _safe_file(candidate, scope.root):
            continue
        seen.add(candidate.resolve())
        text = _read(candidate)
        if len(text) > MAX_NEIGHBOR_CHARS:
            text = text[:MAX_NEIGHBOR_CHARS] + "\n# …(vizinho truncado)…\n"
        relative = candidate.relative_to(scope.root).as_posix()
        neighbors.append(SourceFile(relative=relative, path=candidate, text=text, editable=False))
        if len(neighbors) >= MAX_NEIGHBORS:
            break
    return neighbors


def _walk(root: Path) -> list[Path]:
    found: list[Path] = []

    def visit(directory: Path, depth: int) -> None:
        if depth > 4:
            return
        for child in sorted(directory.iterdir()):
            if child.name in IGNORE_DIRS or child.name.startswith("."):
                continue
            if child.is_symlink():
                continue
            if child.is_dir():
                visit(child, depth + 1)
            elif child.is_file():
                found.append(child)

    visit(root, 0)
    return found


def _safe_file(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return path.suffix in SOURCE_SUFFIXES


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeError as exc:
        raise SafetyError(f"{path.name} não está em UTF-8") from exc
