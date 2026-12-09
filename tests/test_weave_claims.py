"""Claim semantici con scadenza (SPEC Weave 002 §6)."""

import pytest

from ryzhuk_os.weave_claims import (
    COOPERATIVE,
    DEADLOCK,
    EDIT_EXCLUSIVE,
    GRANTED,
    MODES,
    OBSERVE,
    PROPOSE,
    QUEUED,
    REVIEW_ONLY,
    ClaimBoard,
    ClaimError,
    modes_conflict,
)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def board(clock):
    return ClaimBoard(clock=clock)


def ask(board, owner, resource="src/a.py::f", mode=EDIT_EXCLUSIVE, **kw):
    return board.request(resource, mode, owner, purpose="prova", **kw)


def test_modalita_conosciute_e_compatibilita():
    assert set(MODES) == {OBSERVE, PROPOSE, EDIT_EXCLUSIVE, COOPERATIVE, REVIEW_ONLY}
    assert modes_conflict(EDIT_EXCLUSIVE, EDIT_EXCLUSIVE)
    assert modes_conflict(EDIT_EXCLUSIVE, COOPERATIVE)
    for mode in (OBSERVE, PROPOSE, REVIEW_ONLY):
        assert not modes_conflict(mode, EDIT_EXCLUSIVE)
    assert not modes_conflict(COOPERATIVE, COOPERATIVE)


def test_esclusivo_mette_in_coda_il_secondo_ma_non_chi_osserva(board):
    assert ask(board, "a").status == GRANTED
    assert ask(board, "b").status == QUEUED
    assert ask(board, "c", mode=OBSERVE).status == GRANTED
    assert ask(board, "d", mode=PROPOSE).status == GRANTED
    assert ask(board, "e", resource="altra").status == GRANTED


def test_stesso_proprietario_non_si_blocca_da_solo(board):
    ask(board, "a")
    assert ask(board, "a").status == GRANTED


def test_rilascio_promuove_in_ordine_d_arrivo(board):
    first = ask(board, "a").claim
    second = ask(board, "b").claim
    third = ask(board, "c").claim
    board.release(first.claim_id, "a")
    states = {c.claim_id: c.state for c in board.claims()}
    assert states[second.claim_id] == GRANTED
    assert states[third.claim_id] == QUEUED


def test_coda_equa_chi_osserva_non_scavalca_ma_non_blocca(board):
    ask(board, "a")
    waiting = ask(board, "b").claim
    # un secondo esclusivo arrivato dopo non scavalca b
    later = ask(board, "c").claim
    board.release(next(c for c in board.claims() if c.owner == "a").claim_id, "a")
    states = {c.claim_id: c.state for c in board.claims()}
    assert states[waiting.claim_id] == GRANTED
    assert states[later.claim_id] == QUEUED


def test_scadenza_libera_l_agente_morto_e_promuove(clock, board):
    ask(board, "morto", ttl=60)
    waiting = ask(board, "vivo", ttl=600).claim
    clock.now += 61
    assert len(board.expire()) == 1
    assert [c.owner for c in board.claims()] == ["vivo"]
    assert board.claims()[0].claim_id == waiting.claim_id
    assert board.claims()[0].state == GRANTED


def test_battito_rinnova_la_scadenza(clock, board):
    claim = ask(board, "a", ttl=60).claim
    clock.now += 50
    board.heartbeat(claim.claim_id, "a")
    clock.now += 50
    assert board.expire() == []
    clock.now += 11
    assert board.expire() == [claim.claim_id]


def test_battito_e_rilascio_solo_del_proprietario(board):
    claim = ask(board, "a").claim
    with pytest.raises(ClaimError):
        board.heartbeat(claim.claim_id, "b")
    with pytest.raises(ClaimError):
        board.release(claim.claim_id, "b")
    with pytest.raises(ClaimError):
        board.release("claim-9999", "a")


def test_attesa_circolare_e_rilevata_e_non_accodata(board):
    ask(board, "a", resource="r1")
    ask(board, "b", resource="r2")
    assert ask(board, "a", resource="r2").status == QUEUED  # a attende b
    result = ask(board, "b", resource="r1")  # b attenderebbe a: ciclo
    assert result.status == DEADLOCK
    assert set(result.cycle) == {"a", "b"}
    assert result.claim is None
    assert all(c.owner != "b" or c.resource_id == "r2" for c in board.claims())
    assert board.find_deadlocks() == []


def test_riassegnazione_cambia_proprietario_e_registra_chi(clock):
    events = []
    board = ClaimBoard(clock=clock, on_event=events.append)
    claim = ask(board, "a").claim
    moved = board.reassign(claim.claim_id, "b", by="utente")
    assert moved.owner == "b"
    assert events[-1]["event"] == "claim.reassigned" and events[-1]["by"] == "utente"
    with pytest.raises(ClaimError):
        board.reassign(claim.claim_id, "", by="utente")
    with pytest.raises(ClaimError):
        board.reassign(claim.claim_id, "c", by=" ")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"resource": ""},
        {"resource": "   "},
        {"mode": "ZZZ"},
        {"ttl": 0},
        {"ttl": -5},
        {"ttl": 10**9},
        {"ttl": True},
        {"priority": 1.5},
    ],
)
def test_richieste_vuote_o_non_valide_sono_rifiutate(board, kwargs):
    with pytest.raises(ClaimError):
        ask(board, "a", **kwargs)


def test_proprietario_o_scopo_vuoti_rifiutati(board):
    with pytest.raises(ClaimError):
        ask(board, "")
    with pytest.raises(ClaimError):
        board.request("r", OBSERVE, "a", purpose="")


def test_eventi_e_dizionario_del_claim(clock):
    events = []
    board = ClaimBoard(clock=clock, on_event=events.append)
    claim = ask(board, "a", priority=3, dependencies=["x", " "], base_revision="sha256:1").claim
    assert claim.dependencies == ("x",)
    data = claim.to_dict()
    assert data["expires_at"] == claim.created_at + 300.0 and data["priority"] == 3
    assert [e["event"] for e in events] == ["claim.granted"]


def test_scadenza_non_tocca_le_transazioni_registrate(clock, tmp_path):
    """Rule 2: i claim scadono, le proposte registrate restano."""
    from ryzhuk_os.weave_ibct import IbctBook
    from tests.test_weave_ibct import make_tx

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "auth.py").write_text("def login():\n    return 1\n", encoding="utf-8")
    book = IbctBook(tmp_path)
    book.propose(make_tx(book))
    board = ClaimBoard(clock=clock)
    ask(board, "a", ttl=10)
    clock.now += 11
    assert board.expire()
    assert len(book.transactions()) == 1


def test_registro_che_lancia_non_ferma_scadenze_e_coda(clock):
    def boom(event):
        raise RuntimeError("registro giu'")

    board = ClaimBoard(clock=clock, on_event=boom)
    ask(board, "morto", ttl=10)
    waiting = ask(board, "vivo").claim
    clock.now += 11
    assert len(board.expire()) == 1
    assert board.claims()[0].claim_id == waiting.claim_id and board.claims()[0].state == GRANTED


def test_riassegnazione_promuove_chi_ora_non_e_piu_bloccato(board):
    first = ask(board, "a").claim
    waiting = ask(board, "b").claim
    board.reassign(waiting.claim_id, "a", by="utente")  # ora stesso proprietario
    states = {c.claim_id: c.state for c in board.claims()}
    assert states[waiting.claim_id] == GRANTED and states[first.claim_id] == GRANTED
