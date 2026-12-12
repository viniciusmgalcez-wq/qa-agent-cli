import subprocess
import sys
from pathlib import Path

import pytest

from qa_agent.errors import UsageError
from qa_agent.runners.jest_runner import run_vitest
from qa_agent.runners.pytest_runner import run_pytest


def test_pytest_argv_is_fixed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    test_path = tmp_path / "test_ok.py"
    test_path.write_text("def test_ok():\n    assert True\n")
    captured: dict[str, object] = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout=b"passed\n", stderr=b"")

    monkeypatch.setattr("qa_agent.runners.pytest_runner.subprocess.run", fake_run)
    result = run_pytest(test_path, tmp_path)
    command = captured["cmd"]
    assert isinstance(command, list)
    assert result.passed
    assert command[:3] == [sys.executable, "-m", "pytest"]
    assert command[-1] == str(test_path)
    assert captured["kwargs"].get("shell", False) is False
    env = captured["kwargs"].get("env")
    assert isinstance(env, dict)
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert "rm" not in command


def test_vitest_uses_the_local_binary(tmp_path: Path) -> None:
    project = tmp_path / "app"
    binary = project / "node_modules" / ".bin" / "vitest"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\necho vitest-ok\nexit 0\n")
    binary.chmod(0o755)
    (project / "package.json").write_text('{"devDependencies":{"vitest":"1.0.0"}}\n')
    test_path = project / "src" / "parser.test.ts"
    test_path.parent.mkdir()
    test_path.write_text("export {}\n")

    result = run_vitest(test_path, project, tmp_path)
    assert result.passed
    assert result.command[0] == str(binary)
    assert result.command[1:3] == ["run", "--reporter=verbose"]
    assert result.command[-1] == str(test_path)


def test_vitest_rejects_a_binary_outside_the_project(tmp_path: Path) -> None:
    project = tmp_path / "app"
    binary = project / "node_modules" / ".bin" / "vitest"
    binary.parent.mkdir(parents=True)
    binary.symlink_to("/bin/echo")
    (project / "package.json").write_text("{}\n")
    test_path = project / "parser.test.ts"
    test_path.write_text("export {}\n")
    with pytest.raises(UsageError):
        run_vitest(test_path, project, tmp_path)


def test_vitest_does_not_download_when_missing(tmp_path: Path) -> None:
    project = tmp_path / "app"
    project.mkdir()
    test_path = project / "parser.test.ts"
    test_path.write_text("export {}\n")
    with pytest.raises(UsageError, match="não baixa pacote"):
        run_vitest(test_path, project, tmp_path)
