from pathlib import Path

import pytest
from typer.testing import CliRunner

from qa_agent.cli import app

ROOT = Path(__file__).parents[1]
runner = CliRunner()


def test_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "--max-iter" in result.stdout
    assert "--dry-run" in result.stdout


def test_missing_path_exits_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    result = runner.invoke(app, ["missing.py"])
    assert result.exit_code == 2
    assert "OPENROUTER" not in result.output


def test_python_file_rejects_vitest_before_any_model_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    result = runner.invoke(app, ["examples/billing.py", "--framework", "vitest"])
    assert result.exit_code == 2
    assert "vitest" in result.output
