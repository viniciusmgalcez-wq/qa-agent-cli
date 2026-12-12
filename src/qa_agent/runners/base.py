"""Resultado comum dos runners. O comando é sempre montado pela CLI."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RunResult:
    command: list[str]
    exit_code: int
    output: str
    passed: bool
    timed_out: bool = False
