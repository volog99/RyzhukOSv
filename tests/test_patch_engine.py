from pathlib import Path

import pytest

from ryzhuk_os.patch_engine import PatchEngine

PATCH = """--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 print("old")
-print("remove")
+print("new")
"""


def test_dry_run_and_apply(tmp_path: Path):
    (tmp_path / "app.py").write_text(
        'print("old")\nprint("remove")\n', encoding="utf-8"
    )
    engine = PatchEngine(tmp_path)
    result = engine.dry_run(PATCH, ("app.py",))
    assert result.status == "validated"
    assert result.insertions == 1 and result.deletions == 1
    engine.apply(PATCH, ("app.py",))
    assert "new" in (tmp_path / "app.py").read_text(encoding="utf-8")


def test_scope_blocks_path_escape(tmp_path: Path):
    engine = PatchEngine(tmp_path)
    with pytest.raises(PermissionError):
        engine.dry_run(PATCH, ("other.py",))
