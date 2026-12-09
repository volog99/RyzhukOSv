"""Transazioni IBCT (SPEC Weave 002 §1-2, §4, dimostratore §17)."""

import threading

import pytest

from ryzhuk_os import weave_ibct as w
from ryzhuk_os.weave_ibct import IbctBook, IbctError, IbctTransaction

ORIGINAL = """def create_booking(name):
    return {"name": name, "status": "active"}


def cancel_booking(booking):
    booking["status"] = "cancelled"
    return booking
"""

CREATE_NEW = """def create_booking(name):
    if not name.strip():
        raise ValueError("nome obbligatorio")
    return {"name": name, "status": "active"}
"""

CANCEL_NEW = """def cancel_booking(booking):
    booking["status"] = "cancelled"
    booking.setdefault("events", []).append("cancelled")
    return booking
"""

COLLIDING = """def create_booking(name):
    return {"name": name, "status": "active", "alt": True}
"""


def make_tx(book, symbol="login", payload=None, file="src/auth.py", **over):
    """Transazione finta valida sul file di prova (`login` in src/auth.py)."""
    text = book.current_text(file)
    data = {
        "task_id": "AUTH-04",
        "spec": {"id": "SPEC-AUTH", "version": 3, "requirements": ["AUTH-R12"]},
        "agent": {"id": "claude-dev-1", "role": "implementer"},
        "base": {
            "project_revision": book.revision([file]),
            "file": file,
            "symbol": symbol,
            "symbol_hash": w.symbol_hash(text, symbol),
        },
        "intent": "prova",
        "operations": [
            {
                "kind": "replace_symbol",
                "target": symbol,
                "payload": payload or "def login():\n    return 2\n",
            }
        ],
        "requested_gates": ["parse", "unit:auth"],
        "idempotency_key": "k1",
    }
    data.update(over)
    return IbctTransaction.from_dict(data)


@pytest.fixture
def book(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "auth.py").write_text("def login():\n    return 1\n", encoding="utf-8")
    (tmp_path / "booking.py").write_text(ORIGINAL, encoding="utf-8")
    events = []
    b = IbctBook(tmp_path, on_event=events.append)
    b.events = events
    return b


def run_to_approved(book, tx):
    tx = book.propose(tx)
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    book.verify(tx.transaction_id, ["parse", "unit:auth"])
    return book.approve(tx.transaction_id, "capo")


def test_stati_e_transizioni_come_da_spec():
    assert w.MAIN_PATH == (
        "DRAFT",
        "PROPOSED",
        "PRECHECKED",
        "STAGED",
        "VERIFIED",
        "APPROVED",
        "COMMITTED",
    )
    assert set(w.OUTCOMES) == {"REJECTED", "CONFLICT", "STALE", "CANCELLED", "ROLLED_BACK"}
    assert w.TRANSITIONS["VERIFIED"][0] == "APPROVED"
    assert "COMMITTED" not in w.TRANSITIONS["STAGED"]
    assert w.TRANSITIONS["STALE"] == ()


def test_flusso_completo_fino_al_commit_con_eventi(book):
    tx = run_to_approved(book, make_tx(book))
    assert tx.state == w.APPROVED and tx.transaction_id == "weave-tx-0001"
    done = book.commit(tx.transaction_id)
    assert done.state == w.COMMITTED
    assert "return 2" in book.current_text("src/auth.py")
    kinds = [e["event"] for e in book.events]
    assert kinds[0] == "weave.transaction.proposed" and kinds[-1] == "weave.transaction.committed"
    assert done.candidate_revision == book.revision(["src/auth.py"])


def test_non_si_salta_nessuno_stato(book):
    tx = book.propose(make_tx(book))
    for step in (book.stage, book.commit):
        with pytest.raises(IbctError):
            step(tx.transaction_id)
    with pytest.raises(IbctError):
        book.verify(tx.transaction_id, ["parse", "unit:auth"])
    with pytest.raises(IbctError):
        book.approve(tx.transaction_id, "capo")
    assert "return 1" in book.current_text("src/auth.py")


def test_approvazione_senza_nome_e_rifiutata(book):
    tx = book.propose(make_tx(book))
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    book.verify(tx.transaction_id, ["parse", "unit:auth"])
    with pytest.raises(IbctError):
        book.approve(tx.transaction_id, "  ")


def test_chiave_di_idempotenza_ritorna_la_stessa_transazione(book):
    first = book.propose(make_tx(book))
    again = book.propose(make_tx(book))
    assert again.transaction_id == first.transaction_id and len(book.transactions()) == 1


def test_senza_requisiti_la_proposta_e_rifiutata(book):
    with pytest.raises(IbctError, match="requisit"):
        book.propose(make_tx(book, spec={"id": "S", "version": 1, "requirements": []}))


@pytest.mark.parametrize("path", ["../fuori.py", "/etc/passwd", ""])
def test_percorsi_fuori_dal_progetto_rifiutati(book, path):
    data = {
        "base": {
            "project_revision": "x",
            "file": path or " ",
            "symbol": "login",
            "symbol_hash": "h",
        }
    }
    with pytest.raises(IbctError):
        book.propose(make_tx(book, **data))


@pytest.mark.parametrize(
    "over",
    [
        {"task_id": ""},
        {"intent": "  "},
        {"agent": {"id": "", "role": "x"}},
        {"operations": []},
        {"operations": [{"kind": "delete_file", "payload": "x"}]},
        {"operations": [{"kind": "replace_symbol", "payload": ""}]},
        {"spec": {"id": "S", "version": "3", "requirements": ["R"]}},
        {"invariants": "non-un-elenco"},
    ],
)
def test_valori_vuoti_o_non_validi_sono_rifiutati(book, over):
    with pytest.raises(IbctError):
        make_tx(book, **over)


def test_payload_non_python_o_con_altra_funzione_viene_respinto(book):
    for payload in ("def login(:\n", "def altra():\n    return 1\n", "x = 1\n"):
        tx = book.propose(make_tx(book, payload=payload, idempotency_key=payload))
        assert book.precheck(tx.transaction_id).state == w.REJECTED


def test_simbolo_cambiato_dopo_la_proposta_e_stale(book):
    tx = book.propose(make_tx(book))
    (book.root / "src" / "auth.py").write_text("def login():\n    return 99\n", encoding="utf-8")
    assert book.precheck(tx.transaction_id).state == w.STALE


def test_controlli_mancanti_respingono_e_file_intatto(book):
    tx = book.propose(make_tx(book))
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    out = book.verify(tx.transaction_id, ["parse"])
    assert out.state == w.REJECTED and "unit:auth" in out.reason
    assert "return 1" in book.current_text("src/auth.py")


def test_il_file_cambia_durante_i_test_stale_e_nessun_overwrite(book):
    tx = book.propose(make_tx(book))
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    (book.root / "src" / "auth.py").write_text(
        "def login():\n    return 1\n# nota\n", encoding="utf-8"
    )
    assert book.verify(tx.transaction_id, ["parse", "unit:auth"]).state == w.STALE


def test_il_file_cambia_dopo_l_approvazione_il_commit_e_stale(book):
    tx = run_to_approved(book, make_tx(book))
    (book.root / "src" / "auth.py").write_text(
        "def login():\n    return 1\n# nota\n", encoding="utf-8"
    )
    assert book.commit(tx.transaction_id).state == w.STALE
    assert "# nota" in book.current_text("src/auth.py") and "return 2" not in book.current_text(
        "src/auth.py"
    )


def test_proposta_che_non_cambia_nulla_e_rifiutata(book):
    same = "def login():\n    return 1\n"
    tx = book.propose(make_tx(book, payload=same))
    book.precheck(tx.transaction_id)
    assert book.stage(tx.transaction_id).state == w.REJECTED


def test_annulla_e_stato_finale(book):
    tx = book.propose(make_tx(book))
    assert book.cancel(tx.transaction_id).state == w.CANCELLED
    with pytest.raises(IbctError):
        book.precheck(tx.transaction_id)
    with pytest.raises(IbctError):
        book.get("weave-tx-9999")


def test_crlf_e_decorator_mantenuti(tmp_path):
    (tmp_path / "m.py").write_bytes(
        b"import functools\r\n\r\n@functools.cache\r\ndef f():\r\n    return 1\r\n"
    )
    b = IbctBook(tmp_path)
    payload = "@functools.cache\ndef f():\n    return 5\n"
    tx = run_to_approved_generic(
        b, make_tx(b, symbol="f", file="m.py", payload=payload, requested_gates=[])
    )
    assert b.commit(tx.transaction_id).state == w.COMMITTED
    assert (tmp_path / "m.py").read_bytes() == (
        b"import functools\r\n\r\n@functools.cache\r\ndef f():\r\n    return 5\r\n"
    )


def run_to_approved_generic(book, tx):
    tx = book.propose(tx)
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    book.verify(tx.transaction_id, [])
    return book.approve(tx.transaction_id, "capo")


def test_revisione_del_progetto_e_canonica():
    one = w.project_revision({"b.py": "2", "a.py": "1"})
    assert one == w.project_revision({"a.py": "1", "b.py": "2"})
    assert one != w.project_revision({"a.py": "1", "b.py": "3"})
    assert one != w.project_revision({"a.py": "1", "b.py": "2"}, params="v2")
    assert w.project_revision({}).startswith("sha256:")


def test_simbolo_assente_o_file_non_python(tmp_path):
    (tmp_path / "x.py").write_text("def a(:\n", encoding="utf-8")
    with pytest.raises(IbctError):
        w.symbol_hash("x = 1\n", "f")
    with pytest.raises(IbctError):
        w.symbol_hash("def a(:\n", "a")


def test_dimostratore_due_agenti_stesso_file_simboli_diversi_e_collisione(book):
    """§17: due proposte dalla stessa revisione, nessun overwrite, collisione fermata."""
    text = book.current_text("booking.py")

    def tx_for(symbol, payload, agent, key):
        return make_tx(
            book,
            symbol=symbol,
            payload=payload,
            file="booking.py",
            agent={"id": agent, "role": "implementer"},
            requested_gates=[],
            idempotency_key=key,
            base={
                "project_revision": book.revision(["booking.py"]),
                "file": "booking.py",
                "symbol": symbol,
                "symbol_hash": w.symbol_hash(text, symbol),
            },
        )

    first = book.propose(tx_for("create_booking", CREATE_NEW, "claude", "a"))
    second = book.propose(tx_for("cancel_booking", CANCEL_NEW, "gpt", "b"))
    third = book.propose(tx_for("create_booking", COLLIDING, "deepseek", "c"))
    for tx in (first, second, third):
        book.precheck(tx.transaction_id)
    # i due agenti contendono il commit: il file e' uno solo, uno dei due deve ricostruire
    results = {}

    def go(tx):
        staged = book.stage(tx.transaction_id)
        verified = book.verify(staged.transaction_id, [])
        approved = book.approve(verified.transaction_id, "capo")
        results[tx.agent_id] = book.commit(approved.transaction_id).state

    go(first)
    # il secondo era in PRECHECKED con il simbolo intatto: ma il file e' cambiato
    # altrove, quindi stage ricostruisce il candidato sul testo di ora
    thread = threading.Thread(target=go, args=(second,))
    thread.start()
    thread.join()
    assert results == {"claude": w.COMMITTED, "gpt": w.COMMITTED}
    final = book.current_text("booking.py")
    assert "raise ValueError" in final and 'append("cancelled")' in final
    assert book.stage(third.transaction_id).state == w.STALE
