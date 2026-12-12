from pathlib import Path

import pytest

from qa_agent.context import load_context
from qa_agent.errors import SafetyError
from qa_agent.llm.client import AgentAction
from qa_agent.loop import run_loop
from qa_agent.runners.base import RunResult
from qa_agent.runners.pytest_runner import run_pytest
from qa_agent.safety import Scope

SAMPLE = '''def add(a: int, b: int) -> int:
    """Return a + b."""
    return a - b
'''

TEST = """from sample import add


def test_add():
    assert add(2, 3) == 5
"""

DIFF = """--- a/sample.py
+++ b/sample.py
@@ -1,3 +1,3 @@
 def add(a: int, b: int) -> int:
     \"\"\"Return a + b.\"\"\"
-    return a - b
+    return a + b
"""


class Scripted:
    def __init__(self, actions: list[AgentAction]) -> None:
        self.actions = actions
        self.prompts: list[str] = []

    def complete(self, user_message: str) -> AgentAction:
        self.prompts.append(user_message)
        return self.actions.pop(0)


def test_loop_writes_a_failing_test_then_patches_until_green(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text(SAMPLE)
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    client = Scripted(
        [
            AgentAction("write_test", "test_sample.py", TEST, None, "Cobre a soma do docstring."),
            AgentAction("patch_code", "sample.py", None, DIFF, "A conta subtraía em vez de somar."),
        ]
    )
    result = run_loop(
        scope=scope,
        files=load_context(scope),
        framework="pytest",
        client=client,
        runner=lambda test_path: run_pytest(test_path, scope.root),
        max_iter=5,
        dry_run=False,
    )
    assert result.status == "green"
    assert result.iterations == 2
    assert "return a + b" in (tmp_path / "sample.py").read_text()
    assert "return a + b" in result.final_diff
    assert client.actions == []
    assert "rm -rf" not in " ".join(result.last_run.command if result.last_run else [])


def test_dry_run_prints_the_plan_and_writes_nothing(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text(SAMPLE)
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    client = Scripted([AgentAction("write_test", "test_sample.py", TEST, None, "Só o plano.")])
    result = run_loop(
        scope=scope,
        files=load_context(scope),
        framework="pytest",
        client=client,
        runner=lambda test_path: pytest.fail("dry-run não roda teste"),
        max_iter=5,
        dry_run=True,
    )
    assert result.status == "dry_run"
    assert not (tmp_path / "test_sample.py").exists()
    assert (tmp_path / "sample.py").read_text() == SAMPLE


def test_patch_outside_the_target_stops_before_changing_code(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text(SAMPLE)
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    client = Scripted(
        [
            AgentAction(
                "write_test",
                "test_sample.py",
                "def test_fail():\n    assert False\n",
                None,
                "Falha de propósito.",
            ),
            AgentAction("patch_code", "../outside.py", None, DIFF, "Tenta sair do escopo."),
        ]
    )
    with pytest.raises(SafetyError):
        run_loop(
            scope=scope,
            files=load_context(scope),
            framework="pytest",
            client=client,
            runner=lambda test_path: run_pytest(test_path, scope.root),
            max_iter=5,
            dry_run=False,
        )
    assert (tmp_path / "sample.py").read_text() == SAMPLE


def test_max_iter_stops_without_a_second_model_call(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text(SAMPLE)
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    client = Scripted(
        [
            AgentAction(
                "write_test",
                "test_sample.py",
                "def test_fail():\n    assert False\n",
                None,
                "Ainda vermelho.",
            ),
            AgentAction("patch_code", "sample.py", None, DIFF, "Não deve ser chamado."),
        ]
    )
    result = run_loop(
        scope=scope,
        files=load_context(scope),
        framework="pytest",
        client=client,
        runner=lambda test_path: run_pytest(test_path, scope.root),
        max_iter=1,
        dry_run=False,
    )
    assert result.status == "red"
    assert len(client.actions) == 1
    assert (tmp_path / "sample.py").read_text() == SAMPLE


def test_shell_in_the_generated_test_never_reaches_pytest(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text(SAMPLE)
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    client = Scripted(
        [
            AgentAction(
                "write_test",
                "test_sample.py",
                "import subprocess\nsubprocess.run(['echo', 'nope'])\n",
                None,
                "Tenta abrir um shell.",
            )
        ]
    )
    calls: list[Path] = []

    def runner(test_path: Path) -> RunResult:
        calls.append(test_path)
        return RunResult(command=["pytest"], exit_code=0, output="", passed=True)

    with pytest.raises(SafetyError, match="subprocess"):
        run_loop(
            scope=scope,
            files=load_context(scope),
            framework="pytest",
            client=client,
            runner=runner,
            max_iter=5,
            dry_run=False,
        )
    assert calls == []
    assert not (tmp_path / "test_sample.py").exists()


def test_timeout_is_terminal(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text(SAMPLE)
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    client = Scripted(
        [
            AgentAction("write_test", "test_sample.py", TEST, None, "Teste."),
            AgentAction("patch_code", "sample.py", None, DIFF, "Não deve rodar."),
        ]
    )

    def hang(test_path: Path) -> RunResult:
        del test_path
        return RunResult(
            command=["pytest"],
            exit_code=124,
            output="timeout",
            passed=False,
            timed_out=True,
        )

    result = run_loop(
        scope=scope,
        files=load_context(scope),
        framework="pytest",
        client=client,
        runner=hang,
        max_iter=5,
        dry_run=False,
    )
    assert result.status == "stopped"
    assert len(client.actions) == 1
