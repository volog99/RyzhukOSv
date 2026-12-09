"""Un solo filtro per la bacheca nel prompt (S12, spec «Plancia della squadra» sez. 4).

Nessun modulo, tranne il contratto e `context_builder`, costruisce prompt dai
post di bacheca: chi ne ha bisogno passa da `context_builder.board_block` (o da
`build_context(board=...)`), dove `visible_to` e' chiamata una volta sola.
Riga «Bacheca privata di un agente nel prompt di un altro» della tabella
privacy (piano, sez. 2bis).
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "ryzhuk_os"

CHANNEL = "ryzhuk_os/contracts/channel.py"
BUILDER = "ryzhuk_os/context_builder.py"

# Gli unici moduli che possono nominare il contratto dei canali. Un modulo nuovo
# entra qui solo se NON costruisce prompt (per esempio: salvare i post o mandarli
# alla plancia del capo), con il motivo scritto accanto.
ALLOWED = {
    CHANNEL: "dichiara il contratto e la regola visible_to",
    BUILDER: "unico filtro: board_block e build_context(board=...)",
}
PRIVATE_LITERALS = {"private_to_owner", "private_to_lead"}


def _modules():
    for path in sorted(PACKAGE.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        yield rel, ast.parse(path.read_text(encoding="utf-8"), filename=rel)


def _imports_channel(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            # `ryzhuk_os.contracts.channel`, `.contracts.channel`, `..contracts.channel`, `.channel`
            if module == "contracts.channel" or module.endswith(".contracts.channel"):
                return True
            if module == "channel" and node.level > 0:
                return True
            if module.endswith("contracts") and any(a.name == "channel" for a in node.names):
                return True
        if isinstance(node, ast.Import):
            if any(a.name.endswith("contracts.channel") for a in node.names):
                return True
    return False


def _calls(tree: ast.AST, name: str):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if called == name:
                yield node


def _enclosing_functions(tree: ast.AST, target: ast.AST) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(child is target for child in ast.walk(node)):
                names.append(node.name)
    return names


class TestSingleBoardFilter(unittest.TestCase):
    def test_no_other_module_touches_the_channel_contract(self):
        offenders = []
        for rel, tree in _modules():
            if rel in ALLOWED:
                continue
            if _imports_channel(tree):
                offenders.append(rel + " (import)")
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id in {"BoardPost", "visible_to"}:
                    offenders.append(rel + " (" + node.id + ")")
        self.assertEqual(offenders, [], "solo context_builder costruisce prompt da BoardPost")

    def test_the_private_channels_are_named_only_by_the_contract(self):
        offenders = []
        for rel, tree in _modules():
            if rel == CHANNEL:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and node.value in PRIVATE_LITERALS:
                    offenders.append(rel + ":" + str(node.lineno))
        self.assertEqual(offenders, [], "un secondo filtro per canale non e' ammesso")

    def test_visible_to_is_called_once_inside_board_block(self):
        calls = []
        for rel, tree in _modules():
            if rel == CHANNEL:
                continue
            for node in _calls(tree, "visible_to"):
                calls.append((rel, _enclosing_functions(tree, node)))
        self.assertEqual(len(calls), 1, calls)
        rel, functions = calls[0]
        self.assertEqual(rel, BUILDER)
        self.assertIn("board_block", functions)

    def test_build_context_and_assignments_use_the_filter(self):
        trees = dict(_modules())
        builder = trees[BUILDER]
        build = next(
            node
            for node in ast.walk(builder)
            if isinstance(node, ast.FunctionDef) and node.name == "build_context"
        )
        self.assertTrue(list(_calls(build, "board_block")), "build_context senza filtro")
        organization = trees["ryzhuk_os/organization.py"]
        self.assertTrue(
            list(_calls(organization, "board_block")), "gli incarichi devono usare il filtro"
        )

    def test_the_scanner_sees_the_patterns(self):
        sample = ast.parse(
            "from .contracts.channel import BoardPost\n"
            "from ryzhuk_os.contracts import channel\n"
            "x = 'private_to_owner'\n"
            "def f(p):\n    return visible_to(p, 'a', 'b', squad_id='s')\n"
        )
        for line in (
            "from .contracts.channel import BoardPost",
            "from ..contracts.channel import visible_to",
            "from .channel import BoardPost",
            "from ryzhuk_os.contracts.channel import BoardPost",
            "from ryzhuk_os.contracts import channel",
            "from .contracts import channel as c",
            "import ryzhuk_os.contracts.channel",
        ):
            with self.subTest(riga=line):
                self.assertTrue(_imports_channel(ast.parse(line)))
        for line in ("from .task_channel import x", "import json"):
            with self.subTest(riga=line):
                self.assertFalse(_imports_channel(ast.parse(line)))
        self.assertEqual(len(list(_calls(sample, "visible_to"))), 1)
        self.assertTrue(
            any(
                isinstance(n, ast.Constant) and n.value in PRIVATE_LITERALS
                for n in ast.walk(sample)
            )
        )


if __name__ == "__main__":
    unittest.main()
