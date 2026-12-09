"""Prove aggiunte dalla revisione della PR #33 (fusione semantica, S09)."""

from __future__ import annotations

import pytest

from ryzhuk_os import weave_fusion as fusion
from ryzhuk_os import weave_fusion_symbols as symbols
from ryzhuk_os.weave_fusion import ConflictClass, FusionProposal, Outcome

BASE_PY = '''def saluta(nome):
    """Saluta."""
    return "ciao " + nome


def prodotto(a, b):
    return a * b
'''


def enc(text):
    return text.encode("utf-8")


def prop(name, path, data, declared=("src",)):
    return FusionProposal(name, {path: data}, tuple(declared))


def run(path, base, a, b):
    report = fusion.fuse({path: base}, prop("A", path, a), prop("B", path, b))
    return report, report.files[0]


def test_percorsi_scritti_in_modo_diverso_sono_lo_stesso_file():
    base = {"src/m.py": enc(BASE_PY)}
    pa = prop("A", "src\\m.py", enc(BASE_PY.replace('"ciao "', '"salve "')))
    pb = prop(
        "B", "src/./m.py", enc(BASE_PY.replace('return "ciao " + nome', 'return f"hey {nome}"'))
    )
    report = fusion.fuse(base, pa, pb)
    assert len(report.files) == 1 and report.files[0].path == "src/m.py"
    assert report.outcome is Outcome.HOLD


def test_due_chiavi_dello_stesso_file_nella_stessa_proposta_sono_rifiutate():
    pa = FusionProposal("A", {"src/m.py": b"x = 1\n", "src\\m.py": b"x = 2\n"}, ("src",))
    report = fusion.fuse({}, pa, FusionProposal("B", {}, ("src",)))
    assert (
        report.outcome is Outcome.REJECTED
        and report.rejected_paths == ("src/m.py",)
        and not report.files
    )


def test_le_righe_si_contano_solo_sugli_a_capo_veri():
    base = "\x0c\x0c\x0cdef f():\n    x = 1\n    y = 2\n    z = 3\n    return x + y + z\n"
    a = base.replace("x = 1", "x = 10")
    b = base.replace("return x + y + z", "return x * y * z")
    _report, item = run("src/f.py", enc(base), enc(a), enc(b))
    assert item.conflict_class is ConflictClass.SYMBOL_OVERLAP


def test_python_simboli_dentro_if_e_assegnazioni_di_modulo():
    text = "CFG = {\n    'a': 1,\n}\n\nif True:\n    def h():\n        return 1\n"
    found = {s.qualname: (s.start, s.end) for s in symbols.parse_symbols("m.py", text).symbols}
    assert found == {"CFG": (0, 3), "h": (5, 7)}


def test_costante_di_modulo_multiriga_e_funzione_in_if():
    base = "CFG = {\n    'a': 1,\n    'b': 2,\n}\n\nif True:\n    def h():\n        return 1\n"
    a = base.replace("'a': 1", "'a': 10")
    b = base.replace("'b': 2", "'b': 20")
    _r, item = run("src/c.py", enc(base), enc(a), enc(b))
    assert item.conflict_class is ConflictClass.SYMBOL_OVERLAP and item.shared_symbols == ("CFG",)
    c = base.replace("return 1", "return 2")
    _r, item = run("src/c.py", enc(base), enc(a), enc(c))
    assert item.outcome is Outcome.AUTO_CANDIDATE and item.symbols_b == ("h",)


class _Node:
    def __init__(self, type_, children=(), fields=None, text=b"", rows=(0, 0)):
        self.type, self.children, self._fields, self.text = (
            type_,
            list(children),
            fields or {},
            text,
        )
        self.start_point, self.end_point = (rows[0], 0), (rows[1], 0)
        self.has_error = False

    def child_by_field_name(self, name):
        return self._fields.get(name)


def _ident(name):
    return _Node("identifier", text=name.encode())


def _fake_tree():
    method = _Node("method_definition", fields={"name": _ident("apri")}, rows=(2, 4))
    body = _Node("class_body", [method], rows=(1, 5))
    cls = _Node("class_declaration", fields={"name": _ident("Conto"), "body": body}, rows=(1, 5))
    func = _Node("function_declaration", fields={"name": _ident("saluta")}, rows=(1, 1))
    exported = _Node("export_statement", [func], fields={"declaration": func}, rows=(0, 1))
    declarator = _Node("variable_declarator", fields={"name": _ident("somma")}, rows=(7, 7))
    var = _Node("lexical_declaration", [declarator], rows=(6, 6))
    return _Node("program", [exported, cls, var], rows=(0, 6))


class _FakeParser:
    def __init__(self, root):
        self.root = root

    def parse(self, data):
        return type("Tree", (), {"root_node": self.root})()


def test_tree_sitter_con_nodi_finti_raccoglie_i_simboli(monkeypatch):
    monkeypatch.setattr(symbols, "_cached_parser", lambda grammar: _FakeParser(_fake_tree()))
    found = symbols.parse_symbols("src/a.js", "x").symbols
    assert [(s.qualname, s.start, s.end) for s in found] == [
        ("saluta", 0, 2),
        ("Conto", 1, 6),
        ("Conto.apri", 2, 5),
        ("somma", 6, 7),
    ]


def test_tree_sitter_con_errore_di_sintassi_finto_e_senza_simboli(monkeypatch):
    root = _fake_tree()
    root.has_error = True
    monkeypatch.setattr(symbols, "_cached_parser", lambda grammar: _FakeParser(root))
    assert symbols.parse_symbols("src/a.ts", "x").symbols is None


ALL_DECLARED = ("src", "db", "web", "poetry.lock", "package-lock.json")


@pytest.mark.parametrize(
    ("path_a", "path_b"),
    [
        ("src/migrations/0003_a.py", "src/migrations/0003_b.py"),
        ("db/migrations/0003_a.sql", "db/migrations/0003_b.sql"),
        ("package-lock.json", "web/package-lock.json"),
        ("poetry.lock", "poetry.lock"),
    ],
)
def test_migrazioni_o_lockfile_di_proposte_diverse_non_passano_da_soli(path_a, path_b):
    pa = FusionProposal("A", {path_a: b"uno\n"}, ALL_DECLARED)
    pb = FusionProposal("B", {path_b: b"due\n"}, ALL_DECLARED)
    report = fusion.fuse({}, pa, pb)
    assert report.outcome is Outcome.HOLD and report.tickets
    assert all(
        f.conflict_class is ConflictClass.SCHEMA_CONFLICT and f.candidate is None
        for f in report.files
    )


def test_una_sola_proposta_con_migrazione_resta_candidato():
    pa = FusionProposal("A", {"src/migrations/0003_a.py": b"x\n"}, ("src",))
    report = fusion.fuse({}, pa, prop("B", "src/m.py", b"y = 1\n"))
    assert report.outcome is Outcome.AUTO_CANDIDATE
