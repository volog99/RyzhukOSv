"""Guards against duplicating the core cross-cutting services.

The Engineering Fabric (01A) requires a single authoritative service for policy,
audit and secrets. New capability packs must *extend* these, never fork a second
engine. This test scans the ``ryzhuk_os`` package for modules that declare
themselves authoritative for one of those three concerns via the
``__authoritative_service__`` marker and fails if more than one exists per
concern. A pack that reimplements policy/audit/secrets must remove its marker
and delegate to the canonical module instead.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "ryzhuk_os"

# concern -> canonical module (the single authority that others extend)
CANONICAL = {
    "policy": "permissions",
    "approval": "gate",
    "audit": "ledger",
    "secrets": "vault",
}


def _authoritative_declarations() -> dict[str, list[str]]:
    """Map each concern to the modules declaring themselves authoritative."""
    found: dict[str, list[str]] = {concern: [] for concern in CANONICAL}
    for path in PACKAGE.rglob("*.py"):
        # Skip vendored web files: they are not Python service modules.
        if "web" in path.parts or "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, OSError):
            continue
        assigned = _module_level_string_assignment(tree)
        for concern in CANONICAL:
            if assigned.get("__authoritative_service__") == concern:
                found[concern].append(path.stem)
    return found


def _module_level_string_assignment(tree: ast.Module) -> dict[str, str]:
    """Collect ``__authoritative_service__ = "<value>"`` assignments."""
    out: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == "__authoritative_service__"
                ):
                    if isinstance(node.value, ast.Constant) and isinstance(
                        node.value.value, str
                    ):
                        out[target.id] = node.value.value
    return out


class TestSingleAuthoritativeServices(unittest.TestCase):
    def test_each_concern_has_exactly_one_authoritative_module(self):
        declarations = _authoritative_declarations()
        for concern, canonical in CANONICAL.items():
            modules = declarations[concern]
            self.assertEqual(
                modules,
                [canonical],
                f"la politica {concern!r} deve avere un solo servizio autorevole "
                f"({canonical!r}); trovati: {sorted(modules)}",
            )

    def test_canonical_modules_still_exist(self):
        for canonical in CANONICAL.values():
            self.assertTrue(
                (PACKAGE / f"{canonical}.py").is_file(),
                f"il servizio canonico {
                    canonical!r} non esiste più in ryzhuk_os/",
            )
