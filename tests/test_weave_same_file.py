"""Stesso file (SPEC Weave 002 §5.1, §5.4, §5.5): casi A, D ed E."""

import pytest

from ryzhuk_os import weave_ibct as w
from ryzhuk_os.weave_claims import ClaimBoard
from ryzhuk_os.weave_ibct import IbctBook, IbctError, IbctTransaction

BOOKING = """def helper(x):
    return x


def create_booking(name):
    return {"name": helper(name), "status": "active"}


def cancel_booking(booking):
    booking["status"] = "cancelled"
    return booking
"""
CREATE_NEW = 'def create_booking(name):\n    return {"name": helper(name), "status": "new"}\n'
CANCEL_NEW = 'def cancel_booking(booking):\n    booking["status"] = "x"\n    return booking\n'


@pytest.fixture
def book(tmp_path):
    (tmp_path / "booking.py").write_text(BOOKING, encoding="utf-8")
    (tmp_path / "client.py").write_text(
        "def use(b):\n    return cancel_booking(b)\n", encoding="utf-8"
    )
    (tmp_path / "notes.md").write_text("# spec\n", encoding="utf-8")
    (tmp_path / "img.bin").write_bytes(b"\x00\x01")
    return IbctBook(tmp_path, approval_check=lambda tx, by: True)


def tx_for(book, symbol, payload, agent, file="booking.py", **over):
    text = book.current_text(file)
    data = {
        "task_id": "T-" + agent,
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
        "idempotency_key": "k-" + agent + symbol,
    }
    data.update(over)
    return IbctTransaction.from_dict(data)


def land(book, tx_id):
    book.stage(tx_id)
    book.verify(tx_id, [])
    book.approve(tx_id, "capo")
    return book.commit(tx_id)


def test_caso_a_il_secondo_si_ricostruisce_sulla_revisione_nuova(book):
    first = book.propose(tx_for(book, "create_booking", CREATE_NEW, "a"))
    second = book.propose(tx_for(book, "cancel_booking", CANCEL_NEW, "b"))
    for tx in (first, second):
        book.precheck(tx.transaction_id)
    book.stage(second.transaction_id)  # B ha gia' un candidato su 41
    assert land(book, first.transaction_id).state == w.COMMITTED
    assert book.verify(second.transaction_id, []).state == w.STALE  # il file e' cambiato
    redo = book.rebase(second.transaction_id)
    assert redo.state == w.PRECHECKED and redo.rebased_from == second.transaction_id
    assert redo.base_revision == book.revision(["booking.py"])  # revisione 42, non 41
    assert land(book, redo.transaction_id).state == w.COMMITTED
    final = book.current_text("booking.py")
    assert '"new"' in final and '"x"' in final  # nessun overwrite


def test_rebase_e_idempotente_e_solo_per_stale(book):
    tx = book.propose(tx_for(book, "cancel_booking", CANCEL_NEW, "b"))
    with pytest.raises(IbctError):
        book.rebase(tx.transaction_id)
    other = book.propose(tx_for(book, "create_booking", CREATE_NEW, "a"))
    book.precheck(other.transaction_id)
    land(book, other.transaction_id)
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    book.verify(tx.transaction_id, [])
    assert book.get(tx.transaction_id).state == w.VERIFIED
    book.reconnect("b")
    first = book.rebase(tx.transaction_id)
    assert book.rebase(tx.transaction_id).transaction_id == first.transaction_id


def test_rebase_rifiutato_se_il_simbolo_o_le_dipendenze_sono_cambiati(book):
    same = book.propose(tx_for(book, "create_booking", CREATE_NEW, "a"))
    clash = book.propose(tx_for(book, "create_booking", CREATE_NEW.replace("new", "alt"), "c"))
    book.precheck(same.transaction_id)
    book.precheck(clash.transaction_id)
    land(book, same.transaction_id)
    assert book.stage(clash.transaction_id).state == w.CONFLICT  # §16.2
    with pytest.raises(IbctError):
        book.rebase(clash.transaction_id)
    # dipendenza: create_booking chiama helper; se helper cambia, serve ripianificare
    dep = book.propose(tx_for(book, "create_booking", CREATE_NEW.replace("new", "dep"), "d"))
    helper = book.propose(tx_for(book, "helper", "def helper(x):\n    return str(x)\n", "e"))
    book.precheck(dep.transaction_id)
    book.precheck(helper.transaction_id)
    book.stage(dep.transaction_id)
    land(book, helper.transaction_id)
    assert book.verify(dep.transaction_id, []).state == w.STALE
    with pytest.raises(IbctError, match="da cui il simbolo dipende"):
        book.rebase(dep.transaction_id)


def test_classi_di_sovrapposizione(book):
    a = book.propose(tx_for(book, "create_booking", CREATE_NEW, "a"))
    b = book.propose(tx_for(book, "cancel_booking", CANCEL_NEW, "b"))
    c = book.propose(tx_for(book, "create_booking", CREATE_NEW.replace("new", "z"), "c"))
    assert book.classify(a.transaction_id, b.transaction_id) == w.NO_OVERLAP
    assert book.classify(a.transaction_id, c.transaction_id) == w.SYMBOL_OVERLAP


def test_stessa_api_in_file_diversi_non_e_compatibile(book):
    """§16.4: A cambia la firma di cancel_booking, B in un altro file la chiama."""
    new_sig = "def cancel_booking(booking, reason):\n    return booking\n"
    a = book.propose(tx_for(book, "cancel_booking", new_sig, "a"))
    use = "def use(b):\n    return cancel_booking(b) or 1\n"
    b = book.propose(tx_for(book, "use", use, "b", file="client.py"))
    assert book.classify(a.transaction_id, b.transaction_id) == w.API_OVERLAP
    for tx in (a, b):
        book.precheck(tx.transaction_id)
    assert book.stage(a.transaction_id).state == w.STAGED
    blocked = book.stage(b.transaction_id)
    assert blocked.state == w.CONFLICT and "interfaccia" in blocked.reason


def test_claim_per_simbolo_su_python_e_per_file_sul_resto(book):
    board = ClaimBoard()
    a = book.propose(tx_for(book, "create_booking", CREATE_NEW, "a"))
    b = book.propose(tx_for(book, "cancel_booking", CANCEL_NEW, "b"))
    ra = board.request(*w.claim_plan(a), a.agent_id, purpose="a")
    rb = board.request(*w.claim_plan(b), b.agent_id, purpose="b")
    assert ra.status == rb.status == "granted"  # simboli diversi, stesso file
    assert w.file_regime("booking.py") == w.REGIME_SYMBOLS
    assert w.file_regime("notes.md") == w.REGIME_DOCUMENT
    assert w.file_regime("img.bin") == w.file_regime("package-lock.json") == w.REGIME_OPAQUE
    fake = IbctTransaction.from_dict(
        {
            "task_id": "t",
            "spec": {"id": "S", "version": 1, "requirements": ["R"]},
            "agent": {"id": "x", "role": "r"},
            "base": {"project_revision": "r", "file": "img.bin", "symbol": "s", "symbol_hash": "h"},
            "intent": "i",
            "operations": [{"kind": "replace_symbol", "target": "s", "payload": "p"}],
        }
    )
    first = board.request(*w.claim_plan(fake), "x", purpose="x")
    second = board.request(*w.claim_plan(fake), "y", purpose="y")
    assert (first.status, second.status) == ("granted", "queued")  # un autore per volta


def test_spec_congelata_nuova_versione_invalida_le_transazioni_aperte(book):
    tx = book.propose(tx_for(book, "create_booking", CREATE_NEW, "a"))
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    assert book.bump_spec("S", 2) == [tx.transaction_id]
    assert book.get(tx.transaction_id).state == w.STALE
    with pytest.raises(IbctError, match="SPEC"):
        book.rebase(tx.transaction_id)
    assert "new" not in book.current_text("booking.py")
    with pytest.raises(IbctError):
        book.bump_spec("S", True)
    with pytest.raises(IbctError):
        book.bump_spec("", 3)


def test_dipendenza_cambiata_prima_dello_stage_rende_stale(book):
    dep = book.propose(tx_for(book, "create_booking", CREATE_NEW, "d"))
    helper = book.propose(tx_for(book, "helper", "def helper(x):\n    return str(x)\n", "e"))
    book.precheck(dep.transaction_id)
    book.precheck(helper.transaction_id)
    land(book, helper.transaction_id)
    stale = book.stage(dep.transaction_id)
    assert stale.state == w.STALE and "dipende" in stale.reason


def test_dipendenza_aggiunta_dal_payload_e_controllata(book):
    """Il payload aggiunge una chiamata a helper: se helper cambia prima dello stage, STALE."""
    call = 'def cancel_booking(booking):\n    booking["status"] = helper("x")\n    return booking\n'
    mine = book.propose(tx_for(book, "cancel_booking", call, "m"))
    helper = book.propose(tx_for(book, "helper", "def helper(x):\n    return str(x)\n", "e"))
    book.precheck(mine.transaction_id)
    book.precheck(helper.transaction_id)
    land(book, helper.transaction_id)
    stale = book.stage(mine.transaction_id)
    assert stale.state == w.STALE and "dipende" in stale.reason


def test_rebase_dopo_modifica_esterna_dello_stesso_simbolo(book, tmp_path):
    tx = book.propose(tx_for(book, "create_booking", CREATE_NEW, "a"))
    book.precheck(tx.transaction_id)
    book.stage(tx.transaction_id)
    path = tmp_path / "booking.py"
    path.write_text(
        path.read_text(encoding="utf-8").replace('"active"', '"external"'), encoding="utf-8"
    )
    assert book.verify(tx.transaction_id, []).state == w.STALE
    with pytest.raises(IbctError, match="stesso simbolo"):
        book.rebase(tx.transaction_id)


def test_conflict_solo_se_l_altra_ha_pubblicato_quel_simbolo(book, tmp_path):
    first = book.propose(tx_for(book, "create_booking", CREATE_NEW, "a"))
    book.precheck(first.transaction_id)
    land(book, first.transaction_id)
    path = tmp_path / "booking.py"
    path.write_text(path.read_text(encoding="utf-8").replace('"new"', '"ext"'), encoding="utf-8")
    late = book.propose(tx_for(book, "create_booking", CREATE_NEW.replace("new", "late"), "c"))
    path.write_text(path.read_text(encoding="utf-8").replace('"ext"', '"ext2"'), encoding="utf-8")
    # `first` e' stata unita prima della proposta e il testo non e' piu' il suo: STALE
    assert book.precheck(late.transaction_id).state == w.STALE


def test_protezione_sul_percorso_risolto_con_cartella_collegata(book, tmp_path):
    (tmp_path / ".github").mkdir()
    try:
        (tmp_path / "sub").symlink_to(tmp_path / ".github", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("i collegamenti simbolici non sono permessi qui")
    assert w.protected_reason("sub/x.py", tmp_path)
    assert not w.protected_reason("booking.py", tmp_path)
