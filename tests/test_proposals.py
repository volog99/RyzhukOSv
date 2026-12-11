"""S15b, criterio 15: nessun file del checkout cambia prima dell'approvazione (gate.py).

Store e Gate veri su una cartella temporanea; il capo risponde da un filo del test.
Ogni azione lascia una riga nel registro firmato. Niente rete, niente programmi veri.
"""

from __future__ import annotations

import hashlib
import sys
import threading
import time
from pathlib import Path

import pytest

from ryzhuk_os import permissions
from ryzhuk_os.edit_proposals import ProposalDesk, ProposalError
from ryzhuk_os.event_buffer import squad_event_problems
from ryzhuk_os.gate import Denied, Gate
from ryzhuk_os.native_edit import (
    STATE_DIR,
    EditConflict,
    EditProposal,
    NativeEditError,
    NativeEditor,
    digest,
)
from ryzhuk_os.store import Store

AGENTE = {"id": "agente-1", "name": "Scrittore", "params": {}}
ALTRO = {"id": "agente-2", "name": "Altro", "params": {}}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def checkout_hash(root: Path) -> str:
    """Hash dei file del checkout, senza l'archivio delle modifiche."""
    h = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if rel.parts[0] == STATE_DIR or not path.is_file():
            continue
        h.update(str(rel).encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


@pytest.fixture
def setup(tmp_path):
    work = tmp_path / "checkout"
    work.mkdir()
    (work / "app.py").write_text("x = 1\n", encoding="utf-8")
    store = Store(tmp_path / "archivio" / "hub.sqlite3")
    gate = Gate(store, lambda _event: None)
    events: list = []
    clock = FakeClock()
    editor = NativeEditor(work, clock=clock)
    desk = ProposalDesk(editor, gate=gate, squad_id="squadra-1", publish=events.append)
    return work, store, gate, desk, events, clock


def _rispondi(gate: Gate, approvato: bool) -> threading.Thread:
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


def _righe(store: Store) -> list[tuple[str, str]]:
    return [
        (r["action"], r["outcome"])
        for r in reversed(store.ledger.read(limit=50))
        if r["action"] == "codice"
    ]


def _proponi(desk: ProposalDesk, agent=AGENTE, text="x = 2\n"):
    return desk.propose_write(
        agent=agent,
        work_order_id="wo-1",
        path="app.py",
        text=text,
        expected_sha256=digest(b"x = 1\n"),
    )


def test_ciclo_completo_hash_e_registro(setup):
    work, store, gate, desk, events, _clock = setup
    store.set_setting("cap.codice", permissions.ASK)
    prima = checkout_hash(work)
    proposta = _proponi(desk)
    assert checkout_hash(work) == prima
    assert proposta.state == "open" and "+x = 2" in proposta.diff

    filo = _rispondi(gate, True)
    desk.apply(proposta.id)
    filo.join()
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 2\n"
    assert desk.get(proposta.id).state == "applied"

    filo = _rispondi(gate, True)
    desk.rollback(proposta.id)
    filo.join()
    assert checkout_hash(work) == prima
    assert desk.get(proposta.id).state == "rolled_back"

    assert ("codice", "proposta") in _righe(store)
    assert _righe(store).count(("codice", "approvato")) == 2
    stati = [e["state"] for e in events if e["kind"] == "edit.proposal"]
    assert stati == ["open", "accepted", "applied"]
    assert all(squad_event_problems(e) == [] for e in events)


def test_capo_dice_no_nessun_file_cambia(setup):
    work, store, gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ASK)
    prima = checkout_hash(work)
    proposta = _proponi(desk)
    filo = _rispondi(gate, False)
    with pytest.raises(Denied):
        desk.apply(proposta.id)
    filo.join()
    assert checkout_hash(work) == prima
    assert desk.get(proposta.id).state == "open"
    assert ("codice", "negato") in _righe(store)


def test_permesso_spento_rifiuta_anche_la_proposta(setup):
    work, store, _gate, desk, events, _clock = setup
    store.set_setting("cap.codice", permissions.OFF)
    prima = checkout_hash(work)
    with pytest.raises(Denied):
        _proponi(desk)
    assert checkout_hash(work) == prima
    assert events == []
    assert ("codice", "rifiutato") in _righe(store)


def test_freno_tirato_blocca_la_proposta(setup, monkeypatch):
    _work, store, gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    monkeypatch.setattr(gate, "paused", lambda: True)
    with pytest.raises(Denied):
        _proponi(desk)
    assert ("codice", "rifiutato") in _righe(store)


def test_respingi_e_modifica_prima_di_approvare(setup):
    work, store, _gate, desk, events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    prima = checkout_hash(work)
    proposta = _proponi(desk)
    rivista = desk.revise(proposta.id, text="x = 3\n")
    assert rivista.state == "open" and "+x = 3" in rivista.diff
    assert checkout_hash(work) == prima
    respinta = desk.reject(proposta.id, why="non serve")
    assert respinta.state == "rejected" and respinta.why == "non serve"
    with pytest.raises(ProposalError):
        desk.apply(proposta.id)
    assert checkout_hash(work) == prima
    assert [e["state"] for e in events] == ["open", "open", "rejected"]
    assert ("codice", "respinta") in _righe(store)


def test_proposta_scaduta_da_conflitto_resta_aperta(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    (work / "app.py").write_text("cambiato a mano\n", encoding="utf-8")
    with pytest.raises(EditConflict):
        desk.apply(proposta.id)
    assert desk.get(proposta.id).state == "open"
    assert (work / "app.py").read_text(encoding="utf-8") == "cambiato a mano\n"
    # la plancia non resta su «accepted»: torna «open»
    assert [e["state"] for e in _events] == ["open", "accepted", "open"]
    assert ("codice", "fallito") in _righe(store)


def test_stato_sconosciuto_e_rollback_senza_apply(setup):
    _work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    with pytest.raises(ProposalError):
        desk.apply("nessuna")
    proposta = _proponi(desk)
    with pytest.raises(ProposalError):
        desk.rollback(proposta.id)
    assert [p.id for p in desk.proposals()] == [proposta.id]


# --- lease sopra _lock -------------------------------------------------------


def test_lease_di_un_altro_agente_blocca_apply(setup):
    work, store, _gate, desk, _events, clock = setup
    store.set_setting("cap.codice", permissions.ON)
    editor = desk.editor
    lease = editor.lease("app.py", "agente-2", seconds=60)
    assert lease.agent_id == "agente-2" and lease.expires_at == clock.now + 60
    prima = checkout_hash(work)
    proposta = _proponi(desk)
    with pytest.raises(EditConflict):
        desk.apply(proposta.id)
    assert checkout_hash(work) == prima
    clock.now += 61  # scaduta: il file torna libero
    assert editor.lease_of("app.py") is None
    desk.apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 2\n"


def test_lease_rinnovo_rilascio_e_conflitto(setup):
    _work, _store, _gate, desk, _events, clock = setup
    editor = desk.editor
    editor.lease("app.py", "agente-1", seconds=10)
    clock.now += 5
    assert editor.lease("app.py", "agente-1", seconds=10).expires_at == clock.now + 10
    with pytest.raises(EditConflict):
        editor.lease("app.py", "agente-2", seconds=10)
    assert editor.release("app.py", "agente-2") is False
    assert editor.release("app.py", "agente-1") is True
    assert editor.lease("app.py", "agente-2", seconds=10).agent_id == "agente-2"


def test_lease_proprio_non_blocca_e_valori_vuoti(setup):
    _work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    editor = desk.editor
    editor.lease("app.py", "agente-1", seconds=60)
    desk.apply(_proponi(desk).id)
    for agent, seconds in (("", 10), ("a", 0), ("a", -1)):
        with pytest.raises(ValueError):
            editor.lease("app.py", agent, seconds=seconds)
    with pytest.raises(Exception):
        editor.lease("../fuori.py", "a", seconds=10)


# --- revisione #93 -----------------------------------------------------------


def test_revise_e_reject_scritti_come_capo(setup):
    _work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    desk.revise(proposta.id, text="x = 3\n")
    desk.reject(proposta.id)
    attori = {
        r["outcome"]: r["actor"] for r in store.ledger.read(limit=50) if r["action"] == "codice"
    }
    assert attori["rivista"] == "capo" and attori["respinta"] == "capo"


@pytest.mark.parametrize("contenuto", ["[]", '{"app.py": {"agent_id": "a", "expires_at": "x"}}'])
def test_archivio_lease_malformato_errore_in_italiano(setup, contenuto):
    work, _store, _gate, desk, _events, _clock = setup
    (work / STATE_DIR).mkdir(mode=0o700, exist_ok=True)
    (work / STATE_DIR / "leases.json").write_text(contenuto, encoding="utf-8")
    with pytest.raises(NativeEditError, match="lease illeggibile"):
        desk.editor.lease_of("app.py")


# --- correzioni PR #93 -------------------------------------------------------


def _applicata(desk: ProposalDesk, store: Store):
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    desk.apply(proposta.id)
    return proposta


def test_ripristino_del_capo_passa_freno_e_permesso_spento(setup, monkeypatch):
    work, store, gate, desk, _events, _clock = setup
    proposta = _applicata(desk, store)
    store.set_setting("cap.codice", permissions.OFF)
    monkeypatch.setattr(gate, "paused", lambda: True)
    desk.rollback(proposta.id, actor="capo")
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    assert desk.get(proposta.id).state == "rolled_back"
    righe = [r for r in store.ledger.read(limit=50) if r["outcome"] == "ripristinata"]
    assert len(righe) == 1 and "capo" in str(righe[0])


def test_ripristino_dell_agente_resta_soggetto_a_freno_e_permesso(setup, monkeypatch):
    work, store, gate, desk, _events, _clock = setup
    proposta = _applicata(desk, store)
    store.set_setting("cap.codice", permissions.OFF)
    with pytest.raises(Denied):
        desk.rollback(proposta.id)
    store.set_setting("cap.codice", permissions.ON)
    monkeypatch.setattr(gate, "paused", lambda: True)
    with pytest.raises(Denied):
        desk.rollback(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 2\n"
    assert desk.get(proposta.id).state == "applied"


@pytest.mark.parametrize("nome", [".env", "id_rsa", "conf\\.env", "credentials.json"])
def test_proposta_su_file_di_segreti_rifiutata(setup, nome):
    work, store, _gate, desk, events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    (work / "conf").mkdir()
    segreto = nome.replace("\\", "/")
    (work / segreto).write_text("TOKEN=segreto\n", encoding="utf-8")
    with pytest.raises(ProposalError):
        desk.propose_write(
            agent=AGENTE, work_order_id="wo-1", path=nome, text="x\n", expected_sha256=None
        )
    with pytest.raises(ProposalError):
        desk.propose_replace(
            agent=AGENTE, work_order_id="wo-1", path=nome, search="TOKEN", replace="Y"
        )
    assert desk.proposals() == [] and events == []


@pytest.mark.parametrize("percorso", [".Git/config", "Data/x.txt", "DATA/x.txt", "x.Egg-Info/a"])
def test_cartelle_vietate_senza_maiuscole(setup, percorso):
    _work, _store, _gate, desk, _events, _clock = setup
    with pytest.raises(NativeEditError):
        desk.editor.propose_write(
            work_order_id="wo-1", agent_id="a", path=percorso, text="x\n", expected_sha256=None
        )


def test_lease_senza_maiuscole(setup):
    _work, _store, _gate, desk, _events, _clock = setup
    editor = desk.editor
    editor.lease("app.py", "agente-2", seconds=60)
    with pytest.raises(EditConflict):
        editor.lease("App.py", "agente-1", seconds=60)
    assert editor.lease_of("APP.PY") is not None


# -- delta-revisione #93: controllo unico del percorso ------------------------


def _finto_8_3(monkeypatch, mappa: dict[str, str]) -> None:
    """Simula su Linux la risoluzione dei nomi corti 8.3 di Windows."""
    import os

    import ryzhuk_os.native_edit as ne

    def risolvi(percorso: str) -> str:
        reale = os.path.realpath(percorso)
        for corto, lungo in mappa.items():
            reale = reale.replace(os.sep + corto, os.sep + lungo)
        return reale

    monkeypatch.setattr(ne, "_realpath", risolvi)


@pytest.mark.parametrize(
    "percorso",
    [".git./hooks/pre-commit", "data /x", ".env::$DATA", "app.py.", "app.py ", "a:b.txt"],
)
def test_parti_non_canoniche_rifiutate(setup, percorso):
    _work, _store, _gate, desk, _events, _clock = setup
    editor = desk.editor
    with pytest.raises(NativeEditError):
        editor.propose_write(
            work_order_id="wo-1", agent_id="a", path=percorso, text="x\n", expected_sha256=None
        )
    with pytest.raises(NativeEditError):
        editor.lease(percorso, "a", seconds=60)


def test_nome_corto_git_rifiutato(setup, monkeypatch):
    work, _store, _gate, desk, _events, _clock = setup
    (work / ".git").mkdir()
    _finto_8_3(monkeypatch, {"GIT~1": ".git"})
    with pytest.raises(NativeEditError):
        desk.editor.propose_write(
            work_order_id="wo-1",
            agent_id="a",
            path="GIT~1/config",
            text="x\n",
            expected_sha256=None,
        )


def test_nome_corto_env_rifiutato_in_proposta_e_registrato(setup, monkeypatch):
    work, store, _gate, desk, events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    (work / "ENV~1").write_text("TOKEN=segreto\n", encoding="utf-8")
    _finto_8_3(monkeypatch, {"ENV~1": ".env"})
    with pytest.raises(ProposalError):
        desk.propose_write(
            agent=AGENTE, work_order_id="wo-1", path="ENV~1", text="x\n", expected_sha256=None
        )
    assert desk.proposals() == [] and events == []
    assert _righe(store) == [("codice", "rifiutato")]
    assert all("segreto" not in str(r) for r in store.ledger.read(limit=50))


def test_rifiuto_file_riservato_lascia_riga_nel_registro(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    (work / ".env").write_text("TOKEN=segreto\n", encoding="utf-8")
    with pytest.raises(ProposalError):
        desk.propose_replace(
            agent=AGENTE, work_order_id="wo-1", path=".env", search="TOKEN", replace="Y"
        )
    assert _righe(store) == [("codice", "rifiutato")]
    righe = store.ledger.read(limit=50)
    assert ".env" in str(righe) and "segreto" not in str(righe)


def test_lease_dal_percorso_risolto(setup, monkeypatch):
    work, _store, _gate, desk, _events, _clock = setup
    editor = desk.editor
    editor.lease("app.py", "agente-2", seconds=60)
    _finto_8_3(monkeypatch, {"APP~1.PY": "app.py"})
    (work / "APP~1.PY").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(EditConflict):
        editor.lease("APP~1.PY", "agente-1", seconds=60)
    proposta = editor.propose_write(
        work_order_id="wo-1",
        agent_id="agente-1",
        path="APP~1.PY",
        text="y\n",
        expected_sha256=digest(b"x = 1\n"),
    )
    with pytest.raises(EditConflict):
        editor.apply(proposta, authorize=lambda _p: True)


def test_punto_finale_non_aggira_il_lease(setup):
    work, _store, _gate, desk, _events, _clock = setup
    editor = desk.editor
    editor.lease("app.py", "agente-2", seconds=60)
    proposta = EditProposal(
        "wo-1", "agente-1", "app.py.", digest(b"x = 1\n"), "y\n", "", editor.workspace_id
    )
    with pytest.raises(NativeEditError):
        editor.apply(proposta, authorize=lambda _p: True)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"


@pytest.mark.parametrize(
    "percorso",
    ["file~", "~$bozza.txt", ".gitignore", ".github/workflows/x.yml", "nome con spazi.txt"],
)
def test_nomi_legittimi_restano_accettati(setup, percorso):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = desk.propose_write(
        agent=AGENTE, work_order_id="wo-1", path=percorso, text="x\n", expected_sha256=None
    )
    assert proposta.state == "open"
    assert desk.editor.resolve(percorso) == percorso


@pytest.mark.skipif(sys.platform != "win32", reason="nomi corti 8.3 solo su Windows")
def test_nomi_corti_veri_su_windows(setup):
    import ctypes

    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    (work / ".env").write_text("TOKEN=segreto\n", encoding="utf-8")
    buf = ctypes.create_unicode_buffer(512)
    ctypes.windll.kernel32.GetShortPathNameW(str(work / ".env"), buf, 512)
    corto = Path(buf.value).name
    if not corto or corto == ".env":
        pytest.skip("nomi corti 8.3 spenti su questo disco")
    assert desk.editor.resolve(corto) == ".env"
    with pytest.raises(ProposalError):
        desk.propose_write(
            agent=AGENTE, work_order_id="wo-1", path=corto, text="x\n", expected_sha256=None
        )
