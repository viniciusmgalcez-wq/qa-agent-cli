"""Aplica um unified diff de um único arquivo, sem fuzzy match."""

from __future__ import annotations

import re
from dataclasses import dataclass

from qa_agent.errors import PatchError
from qa_agent.safety import MAX_DIFF_CHARS

_HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True)
class Hunk:
    old_start: int
    old_count: int
    lines: tuple[str, ...]


def added_lines(diff: str) -> str:
    chunks: list[str] = []
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            chunks.append(line[1:])
    return "\n".join(chunks)


def apply_unified_diff(original: str, diff: str, expected_relative: str) -> str:
    if len(diff) > MAX_DIFF_CHARS:
        raise PatchError("diff maior que o limite")
    hunks = _parse(diff, expected_relative)
    newline = "\n"
    text = original.replace("\r\n", "\n")
    lines = text.splitlines()
    for hunk in hunks:
        old = [line[1:] for line in hunk.lines if line.startswith((" ", "-"))]
        new = [line[1:] for line in hunk.lines if line.startswith((" ", "+"))]
        if len(old) != hunk.old_count:
            raise PatchError("hunk não fecha a contagem de linhas antigas")
        start = _locate(lines, old, hunk.old_start)
        lines[start : start + len(old)] = new
    result = newline.join(lines)
    if text.endswith(newline) or (original == "" and result):
        result += newline
    if result == text:
        raise PatchError("diff não altera o arquivo")
    return result


def _parse(diff: str, expected_relative: str) -> list[Hunk]:
    lines = diff.splitlines()
    minus: list[str] = []
    plus: list[str] = []
    for line in lines:
        if line.startswith("@@"):
            break
        if line.startswith("--- "):
            minus.append(line)
        elif line.startswith("+++ "):
            plus.append(line)
    if len(minus) != 1 or len(plus) != 1:
        raise PatchError("o diff precisa alterar exatamente um arquivo")
    old_path = _header_path(minus[0])
    new_path = _header_path(plus[0])
    expected = expected_relative.replace("\\", "/").lstrip("./")
    if old_path not in {expected, "/dev/null"} or new_path != expected:
        raise PatchError("o caminho dentro do diff não é o path da ação")
    if old_path == "/dev/null":
        raise PatchError("arquivo novo entra por write_test, não por diff")

    hunks: list[Hunk] = []
    index = 0
    while index < len(lines):
        match = _HUNK_HEADER.match(lines[index])
        if match is None:
            index += 1
            continue
        old_start = int(match.group(1))
        old_count = int(match.group(2) or "1")
        body: list[str] = []
        index += 1
        while index < len(lines) and not lines[index].startswith("@@"):
            line = lines[index]
            if line.startswith("\\"):
                index += 1
                continue
            if not line or line[0] not in " +-":
                raise PatchError("linha de hunk sem prefixo de diff")
            body.append(line)
            index += 1
        if not body:
            raise PatchError("hunk vazio")
        hunks.append(Hunk(old_start=old_start, old_count=old_count, lines=tuple(body)))
    if not hunks:
        raise PatchError("diff sem hunks")
    return hunks


def _header_path(header: str) -> str:
    raw = header.split("\t", 1)[0]
    _, _, path = raw.partition(" ")
    path = path.strip()
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path.replace("\\", "/")


def _locate(lines: list[str], old: list[str], old_start: int) -> int:
    if not old:
        index = max(old_start - 1, 0)
        if index > len(lines):
            raise PatchError("hunk de inserção cai fora do arquivo")
        return index
    preferred = old_start - 1
    if 0 <= preferred <= len(lines) - len(old) and lines[preferred : preferred + len(old)] == old:
        return preferred
    found = [
        index
        for index in range(len(lines) - len(old) + 1)
        if lines[index : index + len(old)] == old
    ]
    if len(found) == 1:
        return found[0]
    if not found:
        raise PatchError("hunk não encontra o contexto no arquivo")
    raise PatchError("hunk ambíguo; o contexto aparece mais de uma vez")
