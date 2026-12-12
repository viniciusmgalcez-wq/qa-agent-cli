import pytest

from qa_agent.errors import PatchError
from qa_agent.patch import apply_unified_diff

ORIGINAL = """def add(a: int, b: int) -> int:
    \"\"\"Return a + b.\"\"\"
    return a - b
"""

DIFF = """--- a/sample.py
+++ b/sample.py
@@ -1,3 +1,3 @@
 def add(a: int, b: int) -> int:
     \"\"\"Return a + b.\"\"\"
-    return a - b
+    return a + b
"""


def test_applies_one_hunk() -> None:
    updated = apply_unified_diff(ORIGINAL, DIFF, "sample.py")
    assert "return a + b" in updated
    assert "return a - b" not in updated


def test_rejects_a_different_path() -> None:
    foreign = DIFF.replace("sample.py", "other.py")
    with pytest.raises(PatchError):
        apply_unified_diff(ORIGINAL, foreign, "sample.py")


def test_rejects_context_that_is_not_unique() -> None:
    source = "keep\nreturn a - b\nreturn a - b\n"
    hunk = """--- a/sample.py
+++ b/sample.py
@@ -1 +1 @@
-return a - b
+return a + b
"""
    with pytest.raises(PatchError, match="ambíguo"):
        apply_unified_diff(source, hunk, "sample.py")


def test_rejects_two_files() -> None:
    doubled = DIFF + "\n" + DIFF.replace("sample.py", "other.py")
    with pytest.raises(PatchError):
        apply_unified_diff(ORIGINAL, doubled, "sample.py")
