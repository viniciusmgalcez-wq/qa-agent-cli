from pathlib import Path

import pytest

from qa_agent.context import framework_for, load_context
from qa_agent.errors import UsageError
from qa_agent.safety import Scope

ROOT = Path(__file__).parents[1]


def test_neighbor_import_is_read_only(tmp_path: Path) -> None:
    source = "import tax\n\n\ndef total() -> int:\n    return tax.RATE\n"
    (tmp_path / "sample.py").write_text(source)
    (tmp_path / "tax.py").write_text("RATE = 1\n")
    scope = Scope.open(tmp_path / "sample.py", tmp_path)
    modes = {item.relative: item.editable for item in load_context(scope)}
    assert modes == {"sample.py": True, "tax.py": False}


def test_directory_skips_existing_tests(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n")
    (tmp_path / "test_mod.py").write_text("def test_x():\n    assert True\n")
    scope = Scope.open(tmp_path, tmp_path)
    relatives = [item.relative for item in load_context(scope)]
    assert relatives == ["mod.py"]


def test_examples_folder_is_mixed() -> None:
    scope = Scope.open(ROOT / "examples", ROOT)
    with pytest.raises(UsageError):
        framework_for(load_context(scope), "auto")
