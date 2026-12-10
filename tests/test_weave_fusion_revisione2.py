"""Seconda revisione della PR #33 (fusione semantica, S09)."""

from __future__ import annotations

from types import SimpleNamespace

from ryzhuk_os import weave_fusion as fusion
from ryzhuk_os import weave_fusion_symbols as symbols
from ryzhuk_os.weave_fusion import ConflictClass, FusionProposal, Outcome


def enc(text):
    return text.encode("utf-8")


def prop(name, path, data, declared=("src",)):
    return FusionProposal(name, {path: data}, tuple(declared))


def run(path, base, a, b):
    report = fusion.fuse({path: base}, prop("A", path, a), prop("B", path, b))
    return report, report.files[0]


def test_cr_isolato_non_sposta_gli_intervalli_in_python():
    base = "# x\rimport os\n\n\ndef f():\n    a = 1\n    b = 2\n    return a + b\n"
    a = base.replace("def f():", "def f(x=1):")
    b = base.replace("return a + b", "return a - b")
    _r, item = run("src/m.py", enc(base), enc(a), enc(b))
    assert item.conflict_class is ConflictClass.SYMBOL_OVERLAP


def test_maiuscole_e_minuscole_dello_stesso_percorso_sono_lo_stesso_file():
    pa = FusionProposal("A", {"src/M.py": b"x = 1\n", "src/m.py": b"x = 2\n"}, ("src",))
    report = fusion.fuse({}, pa, FusionProposal("B", {}, ("src",)))
    assert report.outcome is Outcome.REJECTED
    report = fusion.fuse({}, prop("A", "src/M.py", b"x = 1\n"), prop("B", "src/m.py", b"y = 1\n"))
    assert report.outcome is Outcome.HOLD and len(report.files) == 1
    assert report.files[0].candidate is None


def test_ticket_di_schema_usa_la_base_per_il_lato_che_non_tocca_il_file():
    base = {"src/migrations/0003_a.py": b"vecchio\n"}
    pa = FusionProposal("A", {"src/migrations/0003_a.py": b"nuovo\n"}, ("src",))
    pb = prop("B", "src/migrations/0003_b.py", b"altro\n")
    report = fusion.fuse(base, pa, pb)
    ticket = next(f.ticket for f in report.files if f.path.endswith("0003_a.py"))
    assert ticket.b_hash == ticket.base_hash != ""


def test_nomi_ripetuti_nello_stesso_file_non_danno_falso_hold():
    base = (
        "if X:\n    def load():\n        return 1\nelse:\n    def load():\n        return 2\n\n\n"
        "TIMEOUT: int\nTIMEOUT = 5\n\n\ndef altra():\n    return 0\n"
    )
    a = base.replace("return 0", "return 9")
    b = base.replace("TIMEOUT = 5", "TIMEOUT = 6")
    _r, item = run("src/m.py", enc(base), enc(a), enc(b))
    assert item.outcome is Outcome.AUTO_CANDIDATE
    assert item.symbols_a == ("altra",) and item.symbols_b == ("TIMEOUT",)


def test_percorsi_con_punto_iniziale_e_dichiarati_con_punto():
    ok = fusion.fuse(
        {}, prop("A", "./src/m.py", b"x = 1\n", ("./src",)), prop("B", "src/n.py", b"y\n")
    )
    assert ok.outcome is Outcome.AUTO_CANDIDATE
    assert fusion.path_is_declared("./src/m.py", ("src",))
    assert not fusion.path_is_declared("./../m.py", ("src",))
    assert not fusion.path_is_declared("/src/m.py", ("src",))


def test_cartella_migration_al_singolare_e_una_migrazione():
    pa = prop("A", "db/migration/V1__a.sql", b"a\n", ("db",))
    pb = prop("B", "db/migration/V2__b.sql", b"b\n", ("db",))
    assert fusion.fuse({}, pa, pb).outcome is Outcome.HOLD


def test_il_pack_senza_get_language_cache_only_va_in_serie(monkeypatch):
    import tree_sitter_language_pack as pack

    monkeypatch.delattr(pack, "get_language_cache_only", raising=False)
    symbols._PARSERS.clear()
    try:
        assert symbols.parse_symbols("src/a.js", "let a = 1;\n").symbols is None
    finally:
        symbols._PARSERS.clear()


def test_annidamento_patologico_manda_il_file_in_serie():
    deep = enc("x = " + "-" * 100000 + "1\n")
    base = enc("x = 1\n")
    assert symbols._python_symbols(deep.decode()) is None
    altro = enc("y = 1\nx = 1\n")
    _r, item = run("src/m.py", base, deep, altro)
    assert item.candidate is None
    assert item.outcome is Outcome.SERIAL
    assert item.conflict_class is ConflictClass.UNKNOWN_PARSER
    assert "in serie" in item.reason


def test_ricorsione_nel_parser_python_restituisce_none(monkeypatch):
    def boom(_text):
        raise RecursionError

    # Finto solo nel modulo dei simboli: `ast` globale resta intatto (pytest lo usa).
    monkeypatch.setattr(symbols, "ast", SimpleNamespace(parse=boom))
    assert symbols._python_symbols("x = 1\n") is None
