"""Prove della fusione semantica, livelli 1-2 (SPEC 005, tappa S09). Solo dati finti, niente rete."""

from __future__ import annotations

import json

import pytest

from ryzhuk_os import weave_fusion as fusion
from ryzhuk_os import weave_fusion_symbols as symbols
from ryzhuk_os.weave_fusion import ConflictClass, FusionProposal, Outcome

BASE_PY = '''"""Modulo di prova."""


def saluta(nome):
    """Saluta."""
    return "ciao " + nome


def somma(a, b):
    return a + b


def prodotto(a, b):
    return a * b
'''

BASE_JS = """export function saluta(nome) {
  return "ciao " + nome;
}

export const somma = (a, b) => a + b;

class Conto {
  apri() {
    return 1;
  }

  chiudi() {
    return 2;
  }
}
"""

BASE_CLASS = (
    "class C:\n    def uno(self):\n        return 1\n\n    def due(self):\n        return 2\n"
)


def js_disponibile() -> bool:
    return symbols._cached_parser("javascript") is not None


needs_js = pytest.mark.skipif(
    not js_disponibile(), reason="grammatica JavaScript non in cache: niente rete nei test"
)


def prop(name, path, data, declared=("src",)):
    return FusionProposal(name, {path: data}, tuple(declared))


def run(path, base, a, b, declared=("src",)):
    report = fusion.fuse({path: base}, prop("A", path, a, declared), prop("B", path, b, declared))
    return report, report.files[0] if report.files else None


def enc(text):
    return text.encode("utf-8")


# --- FUS-02: due simboli distinti, base identica -------------------------------------


def test_python_due_funzioni_distinte_si_uniscono():
    a = BASE_PY.replace('"ciao "', '"salve "')
    b = BASE_PY.replace("a * b", "a * b * 1")
    report, item = run("src/m.py", enc(BASE_PY), enc(a), enc(b))
    assert report.outcome is Outcome.AUTO_CANDIDATE
    assert item.conflict_class is ConflictClass.NO_OVERLAP and item.level == 2
    text = item.candidate.decode()
    assert '"salve "' in text and "a * b * 1" in text  # FUS-01: niente perso
    assert item.candidate_hash and item.ticket is None
    assert item.symbols_a == ("saluta",) and item.symbols_b == ("prodotto",)


def test_python_docstring_e_helper_indipendente_sono_no_overlap():
    a = BASE_PY.replace('"""Saluta."""', '"""Saluta con garbo."""')
    b = BASE_PY + "\n\ndef helper():\n    return 0\n"
    _report, item = run("src/m.py", enc(BASE_PY), enc(a), enc(b))
    assert item.conflict_class is ConflictClass.NO_OVERLAP and item.candidate
    assert b"Saluta con garbo" in item.candidate and b"def helper" in item.candidate


def test_metodi_distinti_della_stessa_classe_si_uniscono():
    a = BASE_CLASS.replace("return 1", "return 10")
    b = BASE_CLASS.replace("return 2", "return 20")
    _report, item = run("src/c.py", enc(BASE_CLASS), enc(a), enc(b))
    assert item.outcome is Outcome.AUTO_CANDIDATE
    assert item.symbols_a == ("C.uno",) and item.symbols_b == ("C.due",)


# --- FUS-03: stesso simbolo -> ticket, nessun candidato --------------------------------


def test_stesso_simbolo_da_un_ticket_e_nessun_candidato():
    a = BASE_PY.replace('"ciao "', '"salve "')
    b = BASE_PY.replace('return "ciao " + nome', 'return f"hey {nome}"')
    report, item = run("src/m.py", enc(BASE_PY), enc(a), enc(b))
    assert report.outcome is Outcome.HOLD
    assert item.conflict_class is ConflictClass.SYMBOL_OVERLAP and item.candidate is None
    assert item.shared_symbols == ("saluta",)
    ticket = item.ticket
    assert ticket and ticket.ticket_id.startswith("fus-") and ticket.symbols == ("saluta",)
    assert (
        ticket.a_hash and ticket.b_hash and ticket.base_hash
    )  # FUS-01: i due lati restano identificabili
    assert report.tickets == (ticket,)


def test_stesso_simbolo_con_righe_lontane_resta_overlap():
    base = "def f():\n    x = 1\n    y = 2\n    z = 3\n    return x + y + z\n"
    a = base.replace("x = 1", "x = 10")
    b = base.replace("return x + y + z", "return x * y * z")
    _report, item = run("src/f.py", enc(base), enc(a), enc(b))
    assert item.conflict_class is ConflictClass.SYMBOL_OVERLAP


def test_stesso_nome_aggiunto_da_entrambi_e_overlap():
    a = BASE_PY + "\n\ndef nuovo():\n    return 1\n"
    b = BASE_PY + "\n\ndef nuovo():\n    return 2\n"
    _report, item = run("src/m.py", enc(BASE_PY), enc(a), enc(b))
    assert item.outcome is Outcome.HOLD and "nuovo" in item.shared_symbols


def test_stesso_punto_di_inserimento_e_text_overlap():
    a = BASE_PY + "\n\ndef alfa():\n    return 1\n"
    b = BASE_PY + "\n\ndef beta():\n    return 2\n"
    _report, item = run("src/m.py", enc(BASE_PY), enc(a), enc(b))
    assert item.conflict_class is ConflictClass.TEXT_OVERLAP and item.candidate is None


def test_classe_intera_contro_suo_metodo_e_overlap():
    a = BASE_CLASS.replace("return 2", "return 3")
    b = BASE_CLASS.replace("class C:", "@decorato\nclass C:")
    _report, item = run("src/c.py", enc(BASE_CLASS), enc(a), enc(b))
    assert item.conflict_class is ConflictClass.SYMBOL_OVERLAP


# --- FUS-05: parser mancante -> seriale -------------------------------------------------


@pytest.mark.parametrize(
    "path", ["src/a.rs", "src/a.go", "src/a.kt", "src/cfg.toml", "src/q.sql", "src/Makefile"]
)
def test_linguaggio_senza_parser_va_in_serie(path):
    base = "uno\ndue\ntre\nquattro\ncinque\n"
    a = "UNO\ndue\ntre\nquattro\ncinque\n"
    b = "uno\ndue\ntre\nquattro\nCINQUE\n"
    report, item = run(path, enc(base), enc(a), enc(b))
    assert report.outcome is Outcome.SERIAL
    assert item.conflict_class is ConflictClass.UNKNOWN_PARSER and item.candidate is None


def test_python_con_errore_di_sintassi_va_in_serie():
    report, item = run("src/m.py", enc(BASE_PY), enc("def rotta(:\n"), enc(BASE_PY + "\n# x\n"))
    assert report.outcome is Outcome.SERIAL and item.candidate is None


def test_risultato_dell_unione_che_non_si_legge_non_diventa_candidato(monkeypatch):
    real = symbols.parse_symbols
    calls = {"n": 0}

    def fake(path, text):
        calls["n"] += 1
        return real(path, text) if calls["n"] <= 3 else symbols.ParsedFile("python", None)

    monkeypatch.setattr(fusion, "parse_symbols", fake)
    a = BASE_PY.replace('"ciao "', '"salve "')
    b = BASE_PY.replace("a * b", "a * b * 1")
    report, item = run("src/m.py", enc(BASE_PY), enc(a), enc(b))
    assert report.outcome is Outcome.HOLD and item.candidate is None


def test_javascript_senza_grammatica_in_cache_va_in_serie(monkeypatch):
    monkeypatch.setattr(symbols, "_cached_parser", lambda grammar: None)
    a = BASE_JS.replace("ciao", "salve")
    b = BASE_JS.replace("return 2", "return 3")
    report, _item = run("src/a.js", enc(BASE_JS), enc(a), enc(b))
    assert report.outcome is Outcome.SERIAL


# --- JavaScript/TypeScript con Tree-sitter -------------------------------------------


@needs_js
def test_javascript_simboli():
    found = symbols.parse_symbols("src/a.js", BASE_JS).symbols
    names = [s.qualname for s in found]
    assert names == ["saluta", "somma", "Conto", "Conto.apri", "Conto.chiudi"]
    assert (found[0].start, found[0].end) == (0, 3)  # include «export»


@needs_js
def test_javascript_funzioni_distinte_si_uniscono():
    a = BASE_JS.replace("ciao", "salve")
    b = BASE_JS.replace("return 2", "return 3")
    report, item = run("src/a.js", enc(BASE_JS), enc(a), enc(b))
    assert report.outcome is Outcome.AUTO_CANDIDATE and item.level == 2
    text = item.candidate.decode()
    assert "salve" in text and "return 3" in text
    assert item.symbols_a == ("saluta",) and item.symbols_b == ("Conto.chiudi",)


@needs_js
def test_javascript_stessa_funzione_e_ticket():
    a = BASE_JS.replace("ciao", "salve")
    b = BASE_JS.replace('"ciao " + nome', "`hey ${nome}`")
    report, item = run("src/a.js", enc(BASE_JS), enc(a), enc(b))
    assert report.outcome is Outcome.HOLD and item.shared_symbols == ("saluta",) and item.ticket


@needs_js
def test_javascript_con_errore_di_sintassi_va_in_serie():
    report, _item = run("src/a.js", enc(BASE_JS), enc("function ((("), enc(BASE_JS + "// x\n"))
    assert report.outcome is Outcome.SERIAL


# --- livello 1: testo semplice ---------------------------------------------------------


def test_testo_semplice_righe_lontane_si_uniscono():
    base = "a\nb\nc\nd\ne\nf\n"
    report, item = run(
        "src/note.md", enc(base), enc("A\nb\nc\nd\ne\nf\n"), enc("a\nb\nc\nd\ne\nF\n")
    )
    assert report.outcome is Outcome.AUTO_CANDIDATE and item.level == 1
    assert item.candidate == enc("A\nb\nc\nd\ne\nF\n")


def test_testo_semplice_righe_vicine_o_uguali_sono_text_overlap():
    base = "a\nb\nc\nd\n"
    for a, b in (("A\nb\nc\nd\n", "X\nb\nc\nd\n"), ("A\nb\nc\nd\n", "a\nB\nc\nd\n")):
        _report, item = run("src/note.md", enc(base), enc(a), enc(b))
        assert item.conflict_class is ConflictClass.TEXT_OVERLAP and item.candidate is None


def test_fine_riga_crlf_si_conserva():
    base = "a\r\nb\r\nc\r\nd\r\ne\r\n"
    a = "A\r\nb\r\nc\r\nd\r\ne\r\n"
    b = "a\r\nb\r\nc\r\nd\r\nE\r\n"
    _report, item = run("src/n.txt", enc(base), enc(a), enc(b))
    assert item.candidate == enc("A\r\nb\r\nc\r\nd\r\nE\r\n")


# --- binari, creazioni e cancellazioni --------------------------------------------------


def test_file_binario_non_si_unisce():
    report, item = run("src/logo.png", b"\x89PNG\x00\x01", b"\x89PNG\x00\x02", b"\x89PNG\x00\x03")
    assert (
        report.outcome is Outcome.HOLD and item.conflict_class is ConflictClass.BINARY_UNMERGEABLE
    )
    assert item.ticket and item.candidate is None


def test_utf8_non_valido_e_trattato_da_binario():
    _report, item = run("src/m.py", enc(BASE_PY), b"\xff\xfe\x00", enc(BASE_PY + "#\n"))
    assert item.conflict_class is ConflictClass.BINARY_UNMERGEABLE


def test_stessa_migration_creata_in_modo_diverso_non_si_unisce():
    """FUS-11: due migrazioni con lo stesso numero non si uniscono da sole."""
    path = "src/migrations/0002_utenti.sql"
    report = fusion.fuse(
        {path: None}, prop("A", path, b"CREATE TABLE a;"), prop("B", path, b"CREATE TABLE b;")
    )
    assert report.outcome is Outcome.HOLD and report.files[0].ticket


def test_migration_con_ordine_diverso_nello_stesso_file_non_si_unisce():
    base = b"-- 0002\n"
    report, item = run(
        "src/migrations/0002_utenti.sql", base, base + b"ALTER a;\n", base + b"ALTER b;\n"
    )
    assert report.outcome is Outcome.HOLD and item.conflict_class is ConflictClass.SCHEMA_CONFLICT


def test_cancellato_da_una_parte_e_modificato_dall_altra_non_si_unisce():
    report, item = run("src/m.py", enc(BASE_PY), None, enc(BASE_PY + "#\n"))
    assert report.outcome is Outcome.HOLD and item.candidate is None


def test_cancellazione_di_una_sola_parte_passa_come_candidato():
    report = fusion.fuse(
        {"src/m.py": enc(BASE_PY)}, prop("A", "src/m.py", None), FusionProposal("B", {}, ("src",))
    )
    item = report.files[0]
    assert item.deleted and item.candidate is None and item.outcome is Outcome.AUTO_CANDIDATE


def test_file_diversi_per_proposta_e_risultati_uguali():
    base = {"src/a.py": enc(BASE_PY), "src/b.py": enc(BASE_PY)}
    pa = FusionProposal("A", {"src/a.py": enc(BASE_PY + "#a\n")}, ("src",))
    pb = FusionProposal(
        "B", {"src/b.py": enc(BASE_PY + "#b\n"), "src/a.py": enc(BASE_PY + "#a\n")}, ("src",)
    )
    report = fusion.fuse(base, pa, pb)
    assert [f.path for f in report.files] == ["src/a.py", "src/b.py"]
    assert report.outcome is Outcome.AUTO_CANDIDATE


# --- FUS-06: patch fuori dai percorsi dichiarati --------------------------------------------


@pytest.mark.parametrize(
    "path", ["docs/x.py", "../fuori.py", "/etc/x", "C:/x.py", "srcx/a.py", "src/../docs/a.py"]
)
def test_patch_fuori_dai_percorsi_dichiarati_e_rifiutata(path):
    report = fusion.fuse({}, prop("A", path, b"x"), FusionProposal("B", {}, ("src",)))
    assert (
        report.outcome is Outcome.REJECTED and report.rejected_paths == (path,) and not report.files
    )


def test_senza_percorsi_dichiarati_tutto_e_rifiutato():
    report = fusion.fuse(
        {}, FusionProposal("A", {"src/a.py": b"x"}, ()), FusionProposal("B", {}, ("src",))
    )
    assert report.outcome is Outcome.REJECTED


def test_un_rifiuto_ferma_anche_i_file_buoni():
    good = FusionProposal("A", {"src/a.py": b"x = 1\n"}, ("src",))
    bad = FusionProposal("B", {"src/ok.py": b"y = 1\n", "docs/z.md": b"z"}, ("src",))
    report = fusion.fuse({}, good, bad)
    assert report.outcome is Outcome.REJECTED and report.files == ()


# --- valori vuoti -------------------------------------------------------------------


def test_proposte_vuote():
    report = fusion.fuse({}, FusionProposal("A", {}, ()), FusionProposal("B", {}, ()))
    assert report.outcome is Outcome.AUTO_CANDIDATE and report.files == ()


def test_file_vuoti():
    _report, item = run("src/e.py", b"", b"def f():\n    return 1\n", b"")
    assert item.candidate == b"def f():\n    return 1\n"
    report, _item = run("src/e.py", b"", b"x = 1\n", b"y = 1\n")
    assert report.outcome is Outcome.HOLD  # stesso punto di inserimento


def test_stesso_risultato_da_entrambi():
    _report, item = run("src/m.py", enc(BASE_PY), enc(BASE_PY + "#\n"), enc(BASE_PY + "#\n"))
    assert item.outcome is Outcome.AUTO_CANDIDATE and item.candidate == enc(BASE_PY + "#\n")


# --- contratto ------------------------------------------------------------------------


def test_contratto_classi_e_esiti():
    assert [c.value for c in ConflictClass] == [
        "NO_OVERLAP", "TEXT_OVERLAP", "SYMBOL_OVERLAP", "INTERFACE_DRIFT", "INVARIANT_CONFLICT",
        "SCHEMA_CONFLICT", "POLICY_CONFLICT", "BINARY_UNMERGEABLE", "UNKNOWN_PARSER", "STALE_PROOF",
    ]  # fmt: skip
    assert {o.value for o in Outcome} == {"AUTO_CANDIDATE", "HOLD", "SERIAL", "REJECTED"}


def test_contratto_to_dict_e_json_stabile():
    a = BASE_PY.replace('"ciao "', '"salve "')
    b = BASE_PY.replace('return "ciao " + nome', 'return f"hey {nome}"')
    report, _item = run("src/m.py", enc(BASE_PY), enc(a), enc(b))
    data = json.loads(json.dumps(report.to_dict()))
    assert set(data) == {"outcome", "reason", "rejected_paths", "files"}
    assert set(data["files"][0]) == {
        "path", "conflict_class", "outcome", "level", "reason", "deleted", "candidate_hash",
        "symbols_a", "symbols_b", "shared_symbols", "ticket",
    }  # fmt: skip
    assert set(data["files"][0]["ticket"]) == {
        "ticket_id", "path", "conflict_class", "symbols", "base_hash", "a_hash", "b_hash", "reason",
    }  # fmt: skip
    again, _ = run("src/m.py", enc(BASE_PY), enc(a), enc(b))
    assert again.tickets[0].ticket_id == report.tickets[0].ticket_id  # deterministico


def test_fuse_e_deterministico_e_non_cambia_gli_input():
    base = {"src/m.py": enc(BASE_PY)}
    pa = prop("A", "src/m.py", enc(BASE_PY.replace('"ciao "', '"salve "')))
    pb = prop("B", "src/m.py", enc(BASE_PY.replace("a * b", "a * b * 1")))
    assert fusion.fuse(base, pa, pb) == fusion.fuse(base, pa, pb)
    assert base == {"src/m.py": enc(BASE_PY)}
