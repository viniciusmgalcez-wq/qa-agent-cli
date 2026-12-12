from pathlib import Path

import pytest

from qa_agent.errors import SafetyError
from qa_agent.safety import Scope, screen_generated


def test_rejects_path_outside_cwd(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.py"
    outside.write_text("x = 1\n")
    with pytest.raises(SafetyError):
        Scope.open(outside, tmp_path)


def test_rejects_symlink_that_leaves_cwd(tmp_path: Path) -> None:
    link = tmp_path / "secret.py"
    link.symlink_to("/etc/passwd")
    with pytest.raises(SafetyError):
        Scope.open(link, tmp_path)


def test_single_file_cannot_patch_a_neighbor(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text("import tax\n")
    (tmp_path / "tax.py").write_text("RATE = 1\n")
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    with pytest.raises(SafetyError):
        scope.resolve("code", "tax.py")
    test_path = scope.resolve("test", "test_sample.py")
    assert test_path == tmp_path / "test_sample.py"


def test_rejects_parent_segments(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text("x = 1\n")
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    with pytest.raises(SafetyError):
        scope.resolve("code", "../sample.py")


def test_refuses_generated_shell() -> None:
    with pytest.raises(SafetyError, match="subprocess"):
        screen_generated("import subprocess\nsubprocess.run(['rm', '-rf', '/'])\n")


def test_refuses_a_test_file_as_target(tmp_path: Path) -> None:
    target = tmp_path / "test_sample.py"
    target.write_text("def test_ok():\n    assert True\n")
    with pytest.raises(SafetyError):
        Scope.open(target, tmp_path)
