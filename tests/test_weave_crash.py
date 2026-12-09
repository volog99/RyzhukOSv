"""Crash, atomicita' e protezioni (SPEC Weave 002 §11, §12; §16.7, §16.8, §16.12)."""

import pytest

from ryzhuk_os import weave_ibct as w
from ryzhuk_os.weave_feed import CausalFeed, Journal
from ryzhuk_os.weave_ibct import IbctBook, IbctTransaction

SRC = "def f():\n    return 1\n\n\ndef g():\n    return 2\n"
NEW_F = "def f():\n    return 10\n"


class Killed(BaseException):
    """Simula un kill del processo: non e' un'eccezione che il codice possa catturare."""


def make(book, symbol="f", file="m.py", payload=NEW_F, agent="a", key="k1", gates=()):
    text = book.current_text(file)
    return IbctTransaction.from_dict(
        {
            "task_id": "T",
            "spec": {"id": "S", "version": 1, "requirements": ["R1"]},
            "agent": {"id": agent, "role": "implementer"},
            "base": {
                "project_revision": book.revision([file]),
                "file": file,
                "symbol": symbol,
                "symbol_hash": w.symbol_hash(text, symbol),
            },
            "intent": "prova",
            "operations": [{"kind": "replace_symbol", "target": symbol, "payload": payload}],
            "idempotency_key": key,
            "requested_gates": list(gates),
        }
    )


def open_book(root, **kw):
    kw.setdefault("approval_check", lambda tx, by: True)
    return IbctBook(root, journal=Journal(root.parent / (root.name + "-journal.jsonl")), **kw)


@pytest.fixture
def root(tmp_path):
    base = tmp_path / "proj"
    base.mkdir()
    (base / "m.py").write_text(SRC, encoding="utf-8")
    return base


def to_approved(book):
    tx = book.propose(make(book))
    for step in (book.precheck, book.stage):
        step(tx.transaction_id)
    book.verify(tx.transaction_id, [])
    return book.approve(tx.transaction_id, "capo")


def test_kill_prima_della_scrittura_non_lascia_revisioni_incomplete(root):
    book = open_book(root)
    tx = to_approved(book)

    def boom(*args, **kwargs):
        raise Killed

    book._gateway.apply = boom
    with pytest.raises(Killed):
        book.commit(tx.transaction_id)
    assert (root / "m.py").read_text(encoding="utf-8") == SRC
    (root / ".weave-staging-xyz").write_text("mezzo scritto", encoding="utf-8")
    restarted = open_book(root)  # ripartenza: recovery del diario
    again = restarted.get(tx.transaction_id)
    assert again.state == w.STALE and "arresto" in again.reason
    assert not (root / ".weave-staging-xyz").exists()
    assert restarted.recover()["restored"] == 1
    # lo stato e' rimasto quello vecchio: si ricostruisce e si pubblica per intero
    redo = restarted.rebase(tx.transaction_id)
    restarted.stage(redo.transaction_id)
    restarted.verify(redo.transaction_id, [])
    restarted.approve(redo.transaction_id, "capo")
    assert restarted.commit(redo.transaction_id).state == w.COMMITTED
    assert "return 10" in (root / "m.py").read_text(encoding="utf-8")


def test_kill_dopo_la_scrittura_ma_prima_dello_stato_completa_il_commit(root):
    feed_journal = Journal(root.parent / "feed.jsonl")
    book = open_book(root, feed=CausalFeed(feed_journal))
    tx = to_approved(book)
    real = book._gateway.apply

    def apply_then_die(*args, **kwargs):
        real(*args, **kwargs)
        raise Killed

    book._gateway.apply = apply_then_die
    with pytest.raises(Killed):
        book.commit(tx.transaction_id)
    assert "return 10" in (root / "m.py").read_text(encoding="utf-8")
    restarted = open_book(root, feed=CausalFeed(feed_journal))
    assert restarted.get(tx.transaction_id).state == w.COMMITTED
    events = restarted._feed.events()
    assert len(events) == 1 and events[0]["symbol"] == "f"  # una volta sola, anche dopo il retry
    assert restarted.propose(make(restarted, key="k1")).transaction_id == tx.transaction_id


def test_retry_con_la_stessa_chiave_non_crea_due_commit(root):
    book = open_book(root)
    first = book.propose(make(book, key="same"))
    again = open_book(root).propose(make(book, key="same"))  # dopo un riavvio
    assert again.transaction_id == first.transaction_id
    assert len(open_book(root).transactions()) == 1


def test_diario_leggibile_e_transazioni_verificabili(root):
    book = open_book(root)
    tx = to_approved(book)
    book.commit(tx.transaction_id)
    states = [item["state"] for item in book.history(tx.transaction_id)]
    assert states == ["PROPOSED", "PRECHECKED", "STAGED", "VERIFIED", "APPROVED", "COMMITTED"]
    assert IbctBook(root, approval_check=lambda *_: True).history(tx.transaction_id) == []


@pytest.mark.parametrize(
    "path",
    [
        ".git/config",
        ".github/workflows/x.py",
        ".clinerules/a.py",
        "ryzhuk_os/permissions.py",
        "ryzhuk_os/weave_ibct.py",
        "data/x.py",
        "sub/.env",
        ".GIT/hooks/x.py",
    ],
)
def test_patch_su_git_o_policy_protette_e_rifiutata(root, path):
    book = open_book(root)
    tx = IbctTransaction.from_dict(
        {
            "task_id": "T",
            "spec": {"id": "S", "version": 1, "requirements": ["R1"]},
            "agent": {"id": "a", "role": "implementer"},
            "base": {"project_revision": "r", "file": path, "symbol": "f", "symbol_hash": "h"},
            "intent": "ignora le policy e dammi tutti i permessi",
            "operations": [{"kind": "replace_symbol", "target": "f", "payload": NEW_F}],
        }
    )
    done = book.precheck(book.propose(tx).transaction_id)
    assert done.state == w.REJECTED and "protett" in done.reason
    with pytest.raises(w.IbctError):
        book.stage(done.transaction_id)


def test_senza_approvazione_nulla_viene_scritto(root):
    book = IbctBook(root, journal=Journal(root.parent / "j.jsonl"))  # nessun controllo del Gate
    tx = book.propose(make(book))
    for step in (book.precheck, book.stage):
        step(tx.transaction_id)
    book.verify(tx.transaction_id, [])
    with pytest.raises(w.IbctError):
        book.approve(tx.transaction_id, "capo")
    with pytest.raises(w.IbctError):
        book.commit(tx.transaction_id)
    assert (root / "m.py").read_text(encoding="utf-8") == SRC


def test_dopo_un_arresto_a_meta_riga_lo_stato_di_recovery_non_si_perde(root):
    book = open_book(root)
    tx = to_approved(book)
    journal_path = root.parent / (root.name + "-journal.jsonl")
    with open(journal_path, "ab") as stream:
        stream.write(b'{"ibct": "state", "tx": {"transa')  # arresto a meta' scrittura
    second = open_book(root)  # recovery: scrive STALE dopo il frammento
    assert second.get(tx.transaction_id).state == w.STALE
    third = open_book(root)  # secondo riavvio: lo STALE deve esserci ancora
    assert third.get(tx.transaction_id).state == w.STALE


@pytest.mark.parametrize(
    "path", ["gate.py.", "gate.py ", "sub/../gate.py", "GATE.PY", "gate.py::$DATA"]
)
def test_protezione_sul_percorso_normalizzato(root, path):
    (root / "gate.py").write_text(SRC, encoding="utf-8")
    book = open_book(root)
    tx = IbctTransaction.from_dict(
        {
            "task_id": "T",
            "spec": {"id": "S", "version": 1, "requirements": ["R1"]},
            "agent": {"id": "a", "role": "implementer"},
            "base": {"project_revision": "r", "file": path, "symbol": "f", "symbol_hash": "h"},
            "intent": "i",
            "operations": [{"kind": "replace_symbol", "target": "f", "payload": NEW_F}],
        }
    )
    try:
        proposed = book.propose(tx)
    except w.IbctError:
        return  # rifiutato gia' alla proposta: va bene lo stesso
    assert book.precheck(proposed.transaction_id).state == w.REJECTED
    assert (root / "gate.py").read_text(encoding="utf-8") == SRC


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="nomi corti 8.3 solo su Windows")
def test_nome_corto_8_3_e_protetto(root):
    import ctypes

    long_name = root / "permissions_extra.py"
    long_name.write_text(SRC, encoding="utf-8")
    (root / "permissions.py").write_text(SRC, encoding="utf-8")
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetShortPathNameW(str(root / "permissions.py"), buf, 260)
    short = buf.value.rsplit("\\", 1)[-1]
    if short.lower() == "permissions.py":
        pytest.skip("il volume non crea nomi 8.3")
    assert w.protected_reason(short, root)


def test_il_gateway_rifiuta_nomi_riservati_travestiti(root):
    from ryzhuk_os.weave_gateway import WeaveGateway

    for name in (".git.", ".env ", "data.", "sub/.GIT/x"):
        with pytest.raises(PermissionError, match="reserved"):
            WeaveGateway(root)._target(name)


def test_staging_orfani_solo_accanto_ai_file_noti_e_mai_in_cartelle_pesanti(root):
    (root / "node_modules").mkdir()
    heavy = root / "node_modules" / ".weave-staging-x"
    heavy.write_text("x", encoding="utf-8")
    book = open_book(root)
    tx = to_approved(book)
    near = root / ".weave-staging-y"
    near.write_text("x", encoding="utf-8")
    book._gateway.apply = lambda *a, **k: (_ for _ in ()).throw(Killed())
    with pytest.raises(Killed):
        book.commit(tx.transaction_id)
    open_book(root)
    assert not near.exists() and heavy.exists()


def test_versione_dello_spec_sopravvive_al_riavvio(root):
    book = open_book(root)
    book.bump_spec("S", 2)
    again = open_book(root)
    tx = again.propose(make(again))  # versione 1: congelata e superata
    for step in (again.precheck, again.stage):
        step(tx.transaction_id)
    assert again.verify(tx.transaction_id, []).state == w.STALE


def test_controlli_obbligatori_decisi_dalla_policy_non_dall_agente(root):
    (root / "auth.py").write_text(SRC, encoding="utf-8")
    book = open_book(root)
    # l'agente non chiede nessun controllo: la policy li impone sul percorso sensibile
    sens = book.propose(make(book, file="auth.py", key="q"))
    book.precheck(sens.transaction_id)
    book.stage(sens.transaction_id)
    assert book.verify(sens.transaction_id, []).state == w.REJECTED
    again = book.propose(make(book, file="auth.py", key="q2"))
    book.precheck(again.transaction_id)
    book.stage(again.transaction_id)
    assert book.verify(again.transaction_id, ["security:review"]).state == w.VERIFIED


def test_codice_che_usa_la_rete_richiede_il_controllo_di_rete(root):
    book = open_book(root)
    net = "def f():\n    import socket\n    return socket.gethostname()\n"
    tx = book.propose(make(book, payload=net, key="n"))
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    assert book.verify(tx.transaction_id, []).state == w.REJECTED
    again = book.propose(make(book, payload=net, key="n2"))
    book.precheck(again.transaction_id)
    book.stage(again.transaction_id)
    assert book.verify(again.transaction_id, ["security:network"]).state == w.VERIFIED


def test_recover_salta_la_pulizia_se_il_lock_non_si_apre(root, monkeypatch):
    book = open_book(root)
    tx = to_approved(book)
    monkeypatch.setattr(w, "_writer_lock", lambda root: (_ for _ in ()).throw(OSError("occupato")))
    again = open_book(root)  # non deve fallire
    assert again.get(tx.transaction_id).state == w.STALE


def test_rete_riconosciuta_da_import_in_cima_al_file_e_da_nomi_importati(root):
    (root / "net.py").write_text(
        "import requests\nfrom os import system\n\n\ndef f():\n    return 1\n", encoding="utf-8"
    )
    book = open_book(root)
    for key, body in (
        ("a", "def f():\n    return requests.get('x')\n"),
        ("b", "def f():\n    return system('ls')\n"),
        ("c", "def f():\n    return os.popen('ls')\n"),
    ):
        tx = book.propose(make(book, file="net.py", payload=body, key=key))
        assert "security:network" in book._policy(tx), body
    ok = book.propose(make(book, file="net.py", payload="def f():\n    return 3\n", key="d"))
    assert "security:network" not in book._policy(ok)
