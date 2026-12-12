"""Allowlist de caminhos e triagem do texto que o modelo devolve."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from qa_agent.errors import SafetyError

SOURCE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
MAX_FILE_CHARS = 40_000
MAX_DIFF_CHARS = 40_000
MAX_TEST_CHARS = 40_000
MAX_OUTPUT_CHARS = 12_000
MAX_RATIONALE_CHARS = 400
MAX_RELATIVE_PARTS = 6
RUN_TIMEOUT_SECONDS = 60
IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

_SHELL_PATTERNS = (
    ("os.system", re.compile(r"\bos\.system\b")),
    ("os.popen", re.compile(r"\bos\.popen\b")),
    ("os.exec", re.compile(r"\bos\.exec")),
    ("subprocess", re.compile(r"\bsubprocess\b")),
    ("pty.spawn", re.compile(r"\bpty\.spawn\b")),
    ("__import__", re.compile(r"\b__import__\s*\(")),
    ("importlib", re.compile(r"\bimportlib\b")),
    ("shutil.rmtree", re.compile(r"\bshutil\.rmtree\b")),
    ("eval", re.compile(r"\beval\s*\(")),
    ("exec", re.compile(r"\bexec\s*\(")),
    ("child_process", re.compile(r"\bchild_process\b")),
    ("fs.rm", re.compile(r"\bfs\.rm(?:Sync)?\s*\(")),
    ("process.binding", re.compile(r"\bprocess\.binding\b")),
)


def screen_generated(content: str) -> None:
    """Recusa texto novo que tenta abrir shell, eval ou apagar árvore.

    O runner só executa pytest/jest/vitest. O arquivo gerado ainda roda
    dentro desse runner, então o conteúdo em si precisa passar por aqui.
    """
    if "\x00" in content:
        raise SafetyError("conteúdo gerado contém byte nulo")
    for label, pattern in _SHELL_PATTERNS:
        if pattern.search(content):
            raise SafetyError(f"conteúdo gerado contém '{label}', que a CLI não executa")


def validate_syntax(path: Path, content: str) -> None:
    if path.suffix == ".py":
        try:
            ast.parse(content)
        except SyntaxError as exc:
            raise SafetyError(f"sintaxe Python inválida em {path.name}: {exc.msg}") from exc


def is_test_path(path: Path) -> bool:
    name = path.name
    if name.startswith("test_") and path.suffix == ".py":
        return True
    if name.endswith("_test.py"):
        return True
    if ".test." in name or ".spec." in name:
        return True
    return path.parent.name in {"tests", "__tests__"} and path.suffix in SOURCE_SUFFIXES


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class Scope:
    """Diretório editável e, no modo arquivo, o único módulo de produção."""

    cwd: Path
    root: Path
    target: Path
    single_file: bool

    @classmethod
    def open(cls, target: Path, cwd: Path) -> Scope:
        cwd_resolved = cwd.resolve()
        raw = target if target.is_absolute() else cwd / target
        if not raw.exists():
            raise SafetyError(f"caminho não existe: {target}")
        resolved = raw.resolve()
        if not _inside(resolved, cwd_resolved):
            raise SafetyError("o caminho está fora do diretório atual")
        if resolved.is_file():
            if resolved.suffix not in SOURCE_SUFFIXES:
                raise SafetyError(f"extensão não suportada: {resolved.suffix or '(nenhuma)'}")
            if is_test_path(resolved):
                raise SafetyError("aponte um módulo de produção, não um arquivo de teste")
            return cls(
                cwd=cwd_resolved,
                root=resolved.parent,
                target=resolved,
                single_file=True,
            )
        if resolved.is_dir():
            return cls(cwd=cwd_resolved, root=resolved, target=resolved, single_file=False)
        raise SafetyError("o caminho não é arquivo nem pasta")

    def resolve(self, kind: str, relative: str) -> Path:
        if kind not in {"code", "test"}:
            raise SafetyError("tipo de escrita desconhecido")
        relative = relative.strip()
        if not relative or "\\" in relative or "\x00" in relative:
            raise SafetyError("caminho relativo vazio ou inválido")
        rel = Path(relative)
        if rel.is_absolute() or any(part in {"", ".", ".."} for part in rel.parts):
            raise SafetyError("caminho precisa ser relativo e ficar dentro do alvo")
        if any(part.startswith(".") for part in rel.parts):
            raise SafetyError("caminho oculto não é permitido")
        if len(rel.parts) > MAX_RELATIVE_PARTS:
            raise SafetyError("caminho relativo profundo demais")
        if rel.suffix not in SOURCE_SUFFIXES:
            raise SafetyError("só é permitido escrever código-fonte ou teste")

        candidate = self.root / rel
        parent = candidate.parent
        if not parent.exists():
            allowed_new_dir = rel.parts[0] in {"tests", "__tests__"} and len(rel.parts) == 2
            if not allowed_new_dir:
                raise SafetyError("o diretório do arquivo ainda não existe")
            if not _inside(parent, self.root):
                raise SafetyError("diretório de teste fora do alvo")
        elif not _inside(parent.resolve(), self.root):
            raise SafetyError("diretório fora do alvo")

        if candidate.exists() or candidate.is_symlink():
            if not _inside(candidate.resolve(), self.root):
                raise SafetyError("symlink aponta para fora do alvo")

        if kind == "test" and not is_test_path(candidate):
            raise SafetyError("write_test e patch_test só podem mexer em arquivo de teste")
        if kind == "code":
            if is_test_path(candidate):
                raise SafetyError("patch_code não altera arquivo de teste")
            if self.single_file and candidate.resolve() != self.target.resolve():
                raise SafetyError("neste modo só o arquivo informado pode ser corrigido")
            if not candidate.is_file():
                raise SafetyError("patch_code só altera um arquivo que já existe")
        return candidate


def truncate_output(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n…(saída truncada)…"
