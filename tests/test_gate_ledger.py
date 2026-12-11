"""S16b: la decisione di `Gate.check` e di `Gate.answer` sta nel registro firmato (`ledger.py`).

`check` scriveva gia' ogni esito; `answer` no: la risposta del capo a una richiesta in attesa
spariva, e nel registro restava solo «approvato» o «negato» senza sapere chi aveva deciso.
"""

from __future__ import annotations

import threading
import time

import pytest

from ryzhuk_os import permissions
from ryzhuk_os.gate import Denied, Gate
from ryzhuk_os.store import Store

AGENTE = {"id": "a1", "name": "Esterno", "params": {}}


@pytest.fixture
def gate(tmp_path):
    store = Store(tmp_path / "archivio" / "hub.sqlite3")
    return Gate(store, lambda _event: None)


def _righe(gate: Gate, azione: str) -> list[dict]:
    return [r for r in gate.store.ledger.read(limit=50) if r.get("action") == azione]


def _rispondi_quando_arriva(gate: Gate, approvato: bool) -> threading.Thread:
    def corri() -> None:
        fine = time.monotonic() + 5
        while time.monotonic() < fine:
            attesa = gate.waiting()
            if attesa:
                gate.answer(attesa[0]["id"], approvato)
                return
            time.sleep(0.01)

    filo = threading.Thread(target=corri, daemon=True)
    filo.start()
    return filo


@pytest.mark.parametrize(
    ("stato", "esito"),
    [(permissions.ON, "fatto"), (permissions.OFF, "rifiutato")],
)
def test_check_scrive_l_esito_nel_ledger(gate, stato, esito):
    gate.store.set_setting("cap.comandi", stato)
    if stato == permissions.OFF:
        with pytest.raises(Denied):
            gate.check(AGENTE, "comandi", "ls")
    else:
        gate.check(AGENTE, "comandi", "ls")
    righe = _righe(gate, "comandi")
    assert [r["outcome"] for r in righe] == [esito]
    assert righe[0]["detail"] == "ls"


@pytest.mark.parametrize(
    ("approvato", "decisione", "esito"),
    [(True, "approvato dal capo", "approvato"), (False, "negato dal capo", "negato")],
)
def test_answer_scrive_la_decisione_del_capo(gate, approvato, decisione, esito):
    gate.store.set_setting("cap.comandi", permissions.ASK)
    filo = _rispondi_quando_arriva(gate, approvato)
    if approvato:
        gate.check(AGENTE, "comandi", "git status")
    else:
        with pytest.raises(Denied):
            gate.check(AGENTE, "comandi", "git status")
    filo.join(timeout=5)
    righe = _righe(gate, "comandi")
    # piu' recenti per prime: prima la decisione del capo, poi l'esito del controllo
    assert [r["outcome"] for r in righe] == [esito, decisione]
    capo = righe[1]
    assert capo["actor"] == "operatore"
    assert capo["actorId"] == "a1"
    assert capo["detail"] == "git status"
    assert "richiesta" in capo["why"]


def test_answer_di_una_richiesta_sconosciuta_non_scrive(gate):
    for richiesta in ("nessuna", "", None):
        risposta = gate.answer(richiesta, True)  # type: ignore[arg-type]
        assert "error" in risposta
    assert gate.store.ledger.read(limit=10) == []


def test_answer_vale_una_volta_sola(gate):
    gate.store.set_setting("cap.comandi", permissions.ASK)
    risposte: list[dict] = []

    def corri() -> None:
        fine = time.monotonic() + 5
        while time.monotonic() < fine:
            attesa = gate.waiting()
            if attesa:
                risposte.append(gate.answer(attesa[0]["id"], True))
                risposte.append(gate.answer(attesa[0]["id"], False))
                return
            time.sleep(0.01)

    filo = threading.Thread(target=corri, daemon=True)
    filo.start()
    gate.check(AGENTE, "comandi", "git log")
    filo.join(timeout=5)
    assert risposte[0] == {"answered": risposte[0]["answered"], "approved": True}
    assert "error" in risposte[1]
    assert [r["outcome"] for r in _righe(gate, "comandi")] == ["approvato", "approvato dal capo"]


def test_answer_se_il_registro_non_scrive_e_un_rifiuto(gate, monkeypatch):
    gate.store.set_setting("cap.comandi", permissions.ASK)
    vera = gate.store.note_action
    risposte: list[dict] = []

    def rotta(key, outcome, *args, **kwargs):
        if outcome.endswith("dal capo"):
            raise OSError("disco pieno")
        return vera(key, outcome, *args, **kwargs)

    monkeypatch.setattr(gate.store, "note_action", rotta)

    def corri() -> None:
        fine = time.monotonic() + 5
        while time.monotonic() < fine:
            attesa = gate.waiting()
            if attesa:
                risposte.append(gate.answer(attesa[0]["id"], True))
                return
            time.sleep(0.01)

    filo = threading.Thread(target=corri, daemon=True)
    filo.start()
    with pytest.raises(Denied):
        gate.check(AGENTE, "comandi", "git push")
    filo.join(timeout=5)
    assert "error" in risposte[0] and "OSError" not in risposte[0]["error"]
    assert [r["outcome"] for r in _righe(gate, "comandi")] == ["negato"]
    assert gate.waiting() == []


def test_answer_lenta_dopo_il_no_di_ask_non_dice_approvato(gate, monkeypatch):
    gate.store.set_setting("cap.comandi", permissions.ASK)
    gate.store.set_setting("attesa_approvazione", 1)
    gate.ANSWER_GRACE = 0.1
    vera = gate.store.note_action
    sblocca = threading.Event()
    risposte: list[dict] = []

    def lenta(key, outcome, *args, **kwargs):
        if outcome.endswith("dal capo"):
            sblocca.wait(timeout=20)
        return vera(key, outcome, *args, **kwargs)

    monkeypatch.setattr(gate.store, "note_action", lenta)

    def corri() -> None:
        fine = time.monotonic() + 5
        while time.monotonic() < fine:
            attesa = gate.waiting()
            if attesa:
                risposte.append(gate.answer(attesa[0]["id"], True))
                return
            time.sleep(0.01)

    filo = threading.Thread(target=corri, daemon=True)
    filo.start()
    with pytest.raises(Denied):
        gate.check(AGENTE, "comandi", "git push")
    sblocca.set()
    filo.join(timeout=5)
    assert "error" in risposte[0] and risposte[0].get("approved") is not True


def test_ritiro_delle_richieste_di_una_corsa(gate):
    gate.store.set_setting("cap.comandi", permissions.ASK)
    esiti: list = []

    def chiedi() -> None:
        try:
            gate.check(AGENTE, "comandi", "ls", tag="corsa-1")
            esiti.append("passato")
        except Denied:
            esiti.append("negato")

    filo = threading.Thread(target=chiedi, daemon=True)
    filo.start()
    fine = time.monotonic() + 5
    while not gate.waiting() and time.monotonic() < fine:
        time.sleep(0.01)
    assert gate.withdraw("altra-corsa") == 0 and len(gate.waiting()) == 1
    assert gate.withdraw("corsa-1") == 1
    filo.join(timeout=5)
    assert esiti == ["negato"] and gate.waiting() == []
    assert gate.withdraw("") == 0
