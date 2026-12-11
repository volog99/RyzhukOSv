"""S15b, criterio 15: nessun file del checkout cambia prima dell'approvazione (gate.py).

Store e Gate veri su una cartella temporanea; il capo risponde da un filo del test.
Ogni azione lascia una riga nel registro firmato. Niente rete, niente programmi veri.
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from ryzhuk_os import permissions
from ryzhuk_os.edit_proposals import PROPOSALS_FILE, ProposalDesk, ProposalError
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
def setup(tmp_path, monkeypatch):
    work = tmp_path / "checkout"
    work.mkdir()
    (work / "app.py").write_text("x = 1\n", encoding="utf-8")
    store = Store(tmp_path / "archivio" / "hub.sqlite3")
    # AGENTE e ALTRO esistono nello Store (id fissi per i test); gli altri sono quelli veri.
    veri = store.agent
    finti = {"agente-1": AGENTE, "agente-2": ALTRO}
    monkeypatch.setattr(store, "agent", lambda agent_id: finti.get(agent_id) or veri(agent_id))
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
    assert stati == ["open", "accepted", "applied", "rolled_back"]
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


# -- S15b parte B1: alias rifiutati nel registro --------------------------------


@pytest.mark.parametrize("alias", ["ENV~1:x", "ENV~1.", ".env:x", "GIT~1/config"])
def test_alias_rifiutato_lascia_riga_nel_registro(setup, monkeypatch, alias):
    work, store, _gate, desk, events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    (work / "ENV~1").write_text("TOKEN=segreto\n", encoding="utf-8")
    (work / "GIT~1").mkdir()
    (work / "GIT~1" / "config").write_text("[core]\n", encoding="utf-8")
    _finto_8_3(monkeypatch, {"ENV~1": ".env", "GIT~1": ".git"})
    with pytest.raises(NativeEditError):
        desk.propose_write(
            agent=AGENTE, work_order_id="wo-1", path=alias, text="x\n", expected_sha256=None
        )
    assert desk.proposals() == [] and events == []
    assert _righe(store) == [("codice", "rifiutato")]
    assert all("segreto" not in str(r) for r in store.ledger.read(limit=50))


# -- S15b parte B1: proposte persistenti e stato rolled_back ----------------------


def _riavvia(desk: ProposalDesk, events: list | None = None) -> ProposalDesk:
    """Un desk nuovo sullo stesso editor: come la plancia dopo un riavvio."""
    return ProposalDesk(
        desk.editor,
        gate=desk.gate,
        squad_id=desk.squad_id,
        publish=(events.append if events is not None else lambda _e: None),
    )


def _archivio(work: Path) -> Path:
    return work / STATE_DIR / PROPOSALS_FILE


def test_rollback_pubblica_rolled_back_valido(setup):
    _work, store, _gate, desk, events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    desk.apply(proposta.id)
    desk.rollback(proposta.id, actor="capo")
    stati = [e["state"] for e in events if e["kind"] == "edit.proposal"]
    assert stati == ["open", "accepted", "applied", "rolled_back"]
    assert all(squad_event_problems(e) == [] for e in events)


def test_proposte_tornano_dopo_il_riavvio_con_lo_stesso_stato(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    (work / "b.py").write_text("b = 1\n", encoding="utf-8")
    applicata = _proponi(desk)
    respinta = desk.propose_replace(
        agent=ALTRO, work_order_id="wo-2", path="b.py", search="b = 1", replace="b = 2"
    )
    aperta = desk.propose_write(
        agent=AGENTE, work_order_id="wo-3", path="nuovo.py", text="n\n", expected_sha256=None
    )
    desk.apply(applicata.id)
    desk.reject(respinta.id, why="non serve")
    assert _archivio(work).is_file()

    dopo = _riavvia(desk)
    stati = {p.id: (p.state, p.why, p.diff, p.path) for p in dopo.proposals()}
    assert stati == {p.id: (p.state, p.why, p.diff, p.path) for p in desk.proposals()}
    assert stati[aperta.id][0] == "open" and stati[respinta.id][:2] == ("rejected", "non serve")
    # la ricevuta sopravvive: il ripristino funziona dopo il riavvio
    dopo.rollback(applicata.id, actor="capo")
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    assert _riavvia(dopo).get(applicata.id).state == "rolled_back"


def test_archivio_senza_dati_dell_agente_oltre_il_necessario(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    agente = dict(AGENTE, credentialId="cred-1", system_prompt="istruzioni private")
    desk.propose_write(
        agent=agente, work_order_id="wo-1", path="nuovo.py", text="n\n", expected_sha256=None
    )
    testo = _archivio(work).read_text(encoding="utf-8")
    assert "cred-1" not in testo and "istruzioni private" not in testo
    assert "permessi" not in testo  # i permessi si rileggono dallo Store, mai dal file
    assert _riavvia(desk).proposals()[0].agent["id"] == "agente-1"


def _agente_vero(store: Store, livello: str) -> dict:
    return store.add_agent(name="Scrittore", params={"permessi": {"codice": livello}})


def test_permesso_abbassato_dal_capo_vale_dopo_il_riavvio(setup):
    work, store, _gate, desk, _events, _clock = setup
    agente = _agente_vero(store, permissions.ON)
    proposta = _proponi(desk, agent=agente)
    store.update_agent(agente["id"], params={"permessi": {"codice": permissions.OFF}})
    with pytest.raises(Denied):
        _riavvia(desk).apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_permessi_scritti_nel_file_non_contano(setup):
    work, store, _gate, desk, _events, _clock = setup
    agente = _agente_vero(store, permissions.ON)
    proposta = _proponi(desk, agent=agente)
    store.update_agent(agente["id"], params={})  # ora vale il globale: spento
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    dati["proposals"][0]["agent"]["params"] = {"permessi": {"codice": permissions.ON}}
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    with pytest.raises(Denied):
        _riavvia(desk).apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_agente_sparito_dopo_il_riavvio_non_applica(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk, agent={"id": "agente-3", "name": "Sparito", "params": {}})
    with pytest.raises(Denied):
        _riavvia(desk).apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    assert ("codice", "rifiutato") in _righe(store)


def test_proposta_su_segreto_mai_su_disco_neanche_se_entra_in_memoria(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    segreta = replace(
        proposta,
        id="f" * 32,
        edit=replace(proposta.edit, path=".env", updated_text="TOKEN=segreto-nuovo\n"),
    )
    desk._put(segreta)
    testo = _archivio(work).read_text(encoding="utf-8")
    assert "segreto-nuovo" not in testo and ".env" not in testo
    assert any("non salvata" in problema for problema in desk.problems)
    assert [p.id for p in _riavvia(desk).proposals()] == [proposta.id]


def test_apply_interrotto_non_si_riapplica_da_solo(setup):
    work, store, gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ASK)
    prima = checkout_hash(work)
    proposta = _proponi(desk)
    # il capo non ha ancora risposto: la plancia si riavvia mentre apply aspetta
    filo = threading.Thread(target=lambda: _prova_apply(desk, proposta.id), daemon=True)
    filo.start()
    fine = time.monotonic() + 5
    while not gate.waiting() and time.monotonic() < fine:
        time.sleep(0.01)
    assert desk.get(proposta.id).state == "applying"
    dopo = _riavvia(desk)
    assert dopo.get(proposta.id).state == "open"
    assert checkout_hash(work) == prima
    gate.answer(gate.waiting()[0]["id"], False)
    filo.join(5)


def _prova_apply(desk: ProposalDesk, proposal_id: str) -> None:
    try:
        desk.apply(proposal_id)
    except Exception:  # noqa: BLE001 - il test guarda lo stato, non l'errore
        pass


@pytest.mark.parametrize("stato", ["accepted", "applying"])
def test_stato_a_meta_sul_disco_torna_aperto_senza_scrivere(setup, stato):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    prima = checkout_hash(work)
    proposta = _proponi(desk)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    dati["proposals"][0]["state"] = stato
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    dopo = _riavvia(desk)
    assert dopo.get(proposta.id).state == "open"
    assert checkout_hash(work) == prima


def test_file_scritto_prima_del_crash_torna_applicata_e_si_ripristina(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    prima = checkout_hash(work)
    proposta = _proponi(desk)
    # la plancia muore dopo la scrittura del file e prima di salvare «applied»
    desk.editor.apply(proposta.edit, authorize=lambda _p: True)
    dopo = _riavvia(desk)
    assert dopo.get(proposta.id).state == "applied"
    with pytest.raises(ProposalError):
        dopo.apply(proposta.id)  # non si riapplica
    dopo.rollback(proposta.id, actor="capo")
    assert checkout_hash(work) == prima


def test_ripristino_prima_del_crash_torna_ripristinata(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = desk.apply(_proponi(desk).id)
    # la plancia muore dopo il ripristino del file e prima di salvare «rolled_back»
    desk.editor.rollback(proposta.receipt, authorize=lambda _r: True)
    assert _riavvia(desk).get(proposta.id).state == "rolled_back"
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_journal_di_un_altro_testo_non_conta(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    agente = _agente_vero(store, permissions.ON)
    proposta = _proponi(desk, agent=agente)
    altra = desk.editor.propose_write(
        work_order_id="wo-1",
        agent_id=agente["id"],
        path="app.py",
        text="x = 9\n",
        expected_sha256=digest(b"x = 1\n"),
    )
    desk.editor.apply(altra, authorize=lambda _p: True)
    dopo = _riavvia(desk)
    assert dopo.get(proposta.id).state == "open"
    with pytest.raises(EditConflict):
        dopo.apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 9\n"


def _manomesso(dati: dict, campo: str, valore) -> dict:
    voce = dati["proposals"][0]
    if campo in ("path", "workspace_id", "updated_text"):
        voce["edit"][campo] = valore
    else:
        voce[campo] = valore
    return dati


def _fuori(work: Path) -> list:
    return sorted(p for p in work.parent.rglob("*") if work not in p.parents and p != work)


@pytest.mark.parametrize(
    "guasto",
    [
        lambda d: "{non json",
        lambda d: json.dumps([]),
        lambda d: json.dumps({"version": 99, "proposals": []}),
        lambda d: json.dumps({"version": 1, "proposals": [3]}),
    ],
)
def test_archivio_illeggibile_errore_in_italiano(setup, guasto):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    _proponi(desk)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    _archivio(work).write_text(guasto(dati), encoding="utf-8")
    fuori, prima = _fuori(work), checkout_hash(work)
    with pytest.raises(ProposalError, match="archivio delle proposte illeggibile"):
        _riavvia(desk)
    assert checkout_hash(work) == prima and _fuori(work) == fuori


@pytest.mark.parametrize(
    "guasto",
    [
        lambda d: _manomesso(d, "path", "../fuori.txt"),
        lambda d: _manomesso(d, "path", "/etc/passwd"),
        lambda d: _manomesso(d, "path", ".git/config"),
        lambda d: _manomesso(d, "path", ".env"),
        lambda d: _manomesso(d, "workspace_id", "altro"),
        lambda d: _manomesso(d, "updated_text", 5),
        lambda d: _manomesso(d, "state", "sconosciuto"),
        lambda d: _manomesso(d, "state", "applied"),  # senza ricevuta
        lambda d: _manomesso(d, "id", ""),
        lambda d: _manomesso(d, "agent", {}),
    ],
)
def test_riga_manomessa_messa_da_parte_le_altre_restano(setup, guasto):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    _proponi(desk)
    buona = desk.propose_write(
        agent=AGENTE, work_order_id="wo-2", path="b.py", text="b\n", expected_sha256=None
    )
    dati = guasto(json.loads(_archivio(work).read_text(encoding="utf-8")))
    cattiva = dati["proposals"][0]
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    fuori, prima = _fuori(work), checkout_hash(work)
    dopo = _riavvia(desk)
    assert [p.id for p in dopo.proposals()] == [buona.id]
    assert len(dopo.problems) == 1 and "archivio delle proposte manomesso" in dopo.problems[0]
    assert checkout_hash(work) == prima and _fuori(work) == fuori
    # la riga messa da parte resta com'era sul disco, anche dopo un salvataggio
    dopo.reject(buona.id)
    righe = json.loads(_archivio(work).read_text(encoding="utf-8"))["proposals"]
    assert cattiva in righe


def test_ricevuta_manomessa_non_ripristina_un_altro_file(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    desk.apply(proposta.id)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    dati["proposals"][0]["receipt"]["path"] = "altro.py"
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    dopo = _riavvia(desk)
    assert dopo.proposals() == [] and dopo.problems


def test_due_squadre_sullo_stesso_checkout_non_si_cancellano(setup):
    work, store, gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    altra = ProposalDesk(desk.editor, gate=gate, squad_id="squadra-2")
    mia = _proponi(desk)
    sua = altra.propose_write(
        agent=ALTRO, work_order_id="wo-9", path="z.py", text="z\n", expected_sha256=None
    )
    assert [p.id for p in _riavvia(desk).proposals()] == [mia.id]
    assert [p.id for p in _riavvia(altra).proposals()] == [sua.id]


def test_archivio_proposte_non_confuso_con_i_journal(setup):
    _work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    _proponi(desk)
    assert desk.editor.recover() == {}


# -- S15b-B1, delta-revisione (0b58c74..ebaa00d) ---------------------------------


def _journal(work: Path) -> Path:
    (manifest,) = list((work / STATE_DIR).glob("*.json"))
    return manifest


def test_agente_della_riga_diverso_da_quello_della_modifica_messo_da_parte(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    dati["proposals"][0]["agent"]["id"] = ALTRO["id"]  # A firma la modifica, B la applica
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    dopo = _riavvia(desk)
    assert dopo.proposals() == [] and "agente" in dopo.problems[0]
    with pytest.raises(ProposalError):
        dopo.apply(proposta.id)


def test_journal_prepared_con_il_file_gia_scritto_torna_applicata(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    desk.editor.apply(proposta.edit, authorize=lambda _p: True)
    riga = json.loads(_journal(work).read_text(encoding="utf-8"))
    _journal(work).write_text(json.dumps(dict(riga, status="prepared")), encoding="utf-8")
    assert _riavvia(desk).get(proposta.id).state == "applied"


def test_journal_prepared_con_il_file_vecchio_resta_aperta(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    desk.editor.apply(proposta.edit, authorize=lambda _p: True)
    (work / "app.py").write_text("x = 1\n", encoding="utf-8")  # la scrittura non e' arrivata
    riga = json.loads(_journal(work).read_text(encoding="utf-8"))
    _journal(work).write_text(json.dumps(dict(riga, status="prepared")), encoding="utf-8")
    dopo = _riavvia(desk)
    assert dopo.get(proposta.id).state == "open"
    dopo.apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 2\n"


def test_file_riportato_com_era_da_un_altro_non_e_un_ripristino(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = desk.apply(_proponi(desk).id)
    # B riscrive il testo di prima: nessun ripristino e' stato chiesto
    (work / "app.py").write_text("x = 1\n", encoding="utf-8")
    assert _riavvia(desk).get(proposta.id).state == "applied"


def test_file_nuovo_cancellato_da_un_altro_non_e_un_ripristino(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = desk.propose_write(
        agent=AGENTE, work_order_id="wo-1", path="nuovo.py", text="n\n", expected_sha256=None
    )
    desk.apply(proposta.id)
    (work / "nuovo.py").unlink()  # impronta `before` None, ma nessun ripristino
    assert _riavvia(desk).get(proposta.id).state == "applied"


class _Crash(BaseException):
    """La plancia muore: non e' un errore che `rollback` intercetta."""


def test_crash_vero_durante_il_ripristino_torna_ripristinata(setup, monkeypatch):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = desk.apply(_proponi(desk).id)
    vero = desk.editor.rollback

    def muore_dopo(receipt, **kwargs):
        undone = vero(receipt, **kwargs)
        # il file e' ripristinato; il journal torna «committed» come se fosse morto prima
        riga = json.loads(_journal(work).read_text(encoding="utf-8"))
        _journal(work).write_text(json.dumps(dict(riga, status="committed")), encoding="utf-8")
        raise _Crash(undone)

    monkeypatch.setattr(desk.editor, "rollback", muore_dopo)
    with pytest.raises(_Crash):
        desk.rollback(proposta.id, actor="capo")
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    assert _riavvia(desk).get(proposta.id).state == "rolled_back"


def test_crash_prima_della_scrittura_del_ripristino_resta_applicata(setup, monkeypatch):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = desk.apply(_proponi(desk).id)
    vero = desk.editor.rollback

    def muore_prima(_receipt, **_kwargs):
        raise _Crash()

    monkeypatch.setattr(desk.editor, "rollback", muore_prima)
    with pytest.raises(_Crash):
        desk.rollback(proposta.id, actor="capo")
    monkeypatch.setattr(desk.editor, "rollback", vero)
    dopo = _riavvia(desk)
    assert dopo.get(proposta.id).state == "applied"
    dopo.rollback(proposta.id, actor="capo")
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_agente_cancellato_rifiutato_anche_senza_riavvio(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    sparito = {"id": "agente-3", "name": "Sparito", "params": {"permessi": {"codice": "on"}}}
    proposta = _proponi(desk, agent=sparito)
    with pytest.raises(Denied):
        desk.apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    assert desk.get(proposta.id).state == "open"


def test_agente_di_sistema_letto_dalla_sua_manopola(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    assistente = permissions.assistant_agent(store)
    proposta = _proponi(desk, agent=dict(assistente, params={"permessi": {"codice": "on"}}))
    desk.apply(proposta.id)  # niente riga in `agents`, ma e' un agente di sistema
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 2\n"


def test_riga_ripetuta_scartata_e_scritta_dopo_quella_attiva(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    copia = dict(dati["proposals"][0], state="rejected", why="vecchia")
    dati["proposals"].append(copia)
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    dopo = _riavvia(desk)
    assert dopo.get(proposta.id).state == "open" and dopo.problems
    dopo.propose_write(
        agent=AGENTE, work_order_id="wo-2", path="b.py", text="b\n", expected_sha256=None
    )
    righe = json.loads(_archivio(work).read_text(encoding="utf-8"))["proposals"]
    assert [r["state"] for r in righe if r["id"] == proposta.id] == ["open"]
    assert _riavvia(dopo).get(proposta.id).state == "open"


def test_righe_messe_da_parte_dopo_quelle_attive(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    _proponi(desk)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    dati["proposals"][0]["edit"]["path"] = "../fuori.txt"
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    dopo = _riavvia(desk)
    buona = dopo.propose_write(
        agent=AGENTE, work_order_id="wo-2", path="b.py", text="b\n", expected_sha256=None
    )
    righe = json.loads(_archivio(work).read_text(encoding="utf-8"))["proposals"]
    assert righe[0]["id"] == buona.id and righe[-1]["edit"]["path"] == "../fuori.txt"


def test_salvataggio_dell_intento_fallito_lascia_la_proposta_applicata(setup, monkeypatch):
    """LOW dalla revisione della PR 98: se l'intento non va sul disco, nulla resta «applying»."""
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = desk.apply(_proponi(desk).id)
    vero = desk._save

    def disco_pieno() -> None:
        raise OSError("disco pieno")

    monkeypatch.setattr(desk, "_save", disco_pieno)
    with pytest.raises(OSError):
        desk.rollback(proposta.id, actor="capo")
    monkeypatch.setattr(desk, "_save", vero)
    assert desk.get(proposta.id).state == "applied"
    assert desk._stable[proposta.id].undoing is False
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 2\n"
    desk.rollback(proposta.id, actor="capo")
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
