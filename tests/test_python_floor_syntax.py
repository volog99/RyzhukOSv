"""Guards the declared Python floor (``requires-python >= 3.10``).

Every tracked ``.py`` file must compile on the oldest supported interpreter.
On 3.12+ a single-quoted f-string may span lines (PEP 701), which is a
SyntaxError on 3.10/3.11: a formatter once split 123 such f-strings across 43
files and broke the whole package below 3.12. ``ast.parse(feature_version=...)``
does not catch PEP 701, so on 3.12+ this test inspects the f-string tokens.
"""

from __future__ import annotations

import ast
import io
import sys
import tokenize
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ("ryzhuk_os", "scripts", "tests")


def _python_files() -> list[Path]:
    files: list[Path] = []
    for name in SOURCE_DIRS:
        files.extend(p for p in (ROOT / name).rglob("*.py") if "__pycache__" not in p.parts)
    return files


def _multiline_fstrings(source: str) -> list[int]:
    """Start lines of single-quoted f-strings that span more than one line (3.12+ only)."""
    lines: list[int] = []
    starts: list[tokenize.TokenInfo] = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.FSTRING_START:
            starts.append(tok)
        elif tok.type == tokenize.FSTRING_END:
            start = starts.pop()
            triple = start.string.endswith(('"""', "'''"))
            if not triple and tok.end[0] != start.start[0]:
                lines.append(start.start[0])
    return lines


class PythonFloorSyntaxTest(unittest.TestCase):
    def test_every_file_compiles_on_the_declared_floor(self) -> None:
        problems: list[str] = []
        for path in _python_files():
            source = path.read_text(encoding="utf-8")
            rel = path.relative_to(ROOT).as_posix()
            try:
                ast.parse(source, filename=rel)
            except SyntaxError as exc:
                problems.append(f"{rel}:{exc.lineno}: {exc.msg}")
                continue
            if sys.version_info >= (3, 12):
                problems.extend(
                    f"{rel}:{line}: f-string su piu' righe (PEP 701, richiede 3.12)"
                    for line in _multiline_fstrings(source)
                )
        self.assertEqual(problems, [], "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
