"""Gate offline per le nuove funzioni native (solo libreria standard)."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ("ryzhuk_os/native_edit.py", "tests/test_native_edit.py")


def audit_file(relative: str) -> list[str]:
    problems = []
    file = ROOT / relative
    source = file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=relative)
    allowed = set(sys.stdlib_module_names) | {"ryzhuk_os", "__future__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                continue
            names = [node.module or ""]
        else:
            continue
        for module in names:
            if module.split(".")[0] not in allowed:
                problems.append(f"{relative}:{node.lineno}: dipendenza esterna: {module}")
    compile(tree, relative, "exec")
    return problems


def main() -> int:
    problems = []
    for path in FILES:
        problems.extend(audit_file(path))
    test = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_native_edit.py",
            "-v",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    result = {
        "files": FILES,
        "new_dependencies": problems,
        "tests_passed": test.returncode == 0,
        "test_log": (test.stdout + test.stderr)[-9000:],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(problems) or test.returncode != 0)


if __name__ == "__main__":
    raise SystemExit(main())
