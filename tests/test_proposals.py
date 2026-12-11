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
def setup(tmp_path):
    work = tmp_path / "checkout"
    work.mkdir()
    (work / "app.py").write_text("x = 1\n", encoding="utf-8")
    store = Store(tmp_path / "archivio" / "hub.sqlite3")
    for agente in (AGENTE, ALTRO):
        _registra(store, agente)
    gate = Gate(store, lambda _event: None)
    events: list = []
    clock = FakeClock()
    editor = NativeEditor(work, clock=clock)
    desk = ProposalDesk(editor, gate=gate, squad_id="squadra-1", publish=events.append)
    return work, store, gate, desk, events, clock


def _registra(store: Store, agente: dict) -> None:
    """Agente vero nello Store con un id fisso (add_agent ne genera uno a caso)."""
    store._write(
        "INSERT INTO agents (id, name, kind, params, created_at) VALUES (?, ?, 'api', ?, 0)",
        (agente["id"], agente["name"], json.dumps(agente.get("params") or {})),
    )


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
    assert _riavvia(desk).proposals()[0].agent["id"] == "agente-1"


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


def test_file_scritto_prima_del_crash_non_si_scrive_due_volte(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    # la plancia muore dopo la scrittura del file e prima di salvare «applied»
    desk.editor.apply(proposta.edit, authorize=lambda _p: True)
    (work / "app.py").write_text("x = 3\n", encoding="utf-8")  # poi il capo lo cambia a mano
    dopo = _riavvia(desk)
    assert dopo.get(proposta.id).state == "open"
    with pytest.raises(EditConflict):
        dopo.apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 3\n"


def _manomesso(dati: dict, campo: str, valore) -> dict:
    voce = dati["proposals"][0]
    if campo in ("path", "workspace_id", "updated_text"):
        voce["edit"][campo] = valore
    else:
        voce[campo] = valore
    return dati


@pytest.mark.parametrize(
    "guasto",
    [
        lambda d: "{non json",
        lambda d: json.dumps([]),
        lambda d: json.dumps({"version": 99, "proposals": []}),
        lambda d: json.dumps({"version": 1, "proposals": [1]}),
    ],
)
def test_archivio_illeggibile_errore_in_italiano(setup, guasto):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    _proponi(desk)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    _archivio(work).write_text(guasto(dati), encoding="utf-8")
    with pytest.raises(ProposalError, match="archivio delle proposte"):
        _riavvia(desk)


@pytest.mark.parametrize(
    "guasto",
    [
        lambda d: json.dumps(_manomesso(d, "path", "../fuori.txt")),
        lambda d: json.dumps(_manomesso(d, "path", "/etc/passwd")),
        lambda d: json.dumps(_manomesso(d, "path", ".git/config")),
        lambda d: json.dumps(_manomesso(d, "path", ".env")),
        lambda d: json.dumps(_manomesso(d, "workspace_id", "altro")),
        lambda d: json.dumps(_manomesso(d, "updated_text", 5)),
        lambda d: json.dumps(_manomesso(d, "state", "sconosciuto")),
        lambda d: json.dumps(_manomesso(d, "state", "applied")),  # senza ricevuta
        lambda d: json.dumps(_manomesso(d, "id", "")),
        lambda d: json.dumps(_manomesso(d, "agent_id", "")),
        lambda d: json.dumps(
            _manomesso(_manomesso(d, "state", "applying"), "transaction_id", "../x")
        ),
    ],
)
def test_riga_manomessa_saltata_e_registrata(setup, guasto):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    _proponi(desk)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    _archivio(work).write_text(guasto(dati), encoding="utf-8")
    fuori = sorted(p for p in work.parent.rglob("*") if work not in p.parents and p != work)
    prima = checkout_hash(work)
    assert _riavvia(desk).proposals() == []
    assert ("codice", "scartata") in _righe(store)
    assert checkout_hash(work) == prima
    assert sorted(p for p in work.parent.rglob("*") if work not in p.parents and p != work) == fuori


def test_ricevuta_manomessa_non_ripristina_un_altro_file(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    desk.apply(proposta.id)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    dati["proposals"][0]["receipt"]["path"] = "altro.py"
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    with pytest.raises(ProposalError, match="sconosciuta"):
        _riavvia(desk).rollback(proposta.id, actor="capo")
    assert ("codice", "scartata") in _righe(store)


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


# -- Revisione PR 98 -------------------------------------------------------------


class Crash(BaseException):
    """La plancia muore qui: nessun `except Exception` la intercetta."""


def _riavvio_vero(desk: ProposalDesk, events: list | None = None) -> ProposalDesk:
    """Editor nuovo sulla stessa cartella: niente patch rimaste dal crash."""
    editor = NativeEditor(desk.editor.root, clock=FakeClock())
    return ProposalDesk(
        editor,
        gate=desk.gate,
        squad_id=desk.squad_id,
        publish=(events.append if events is not None else lambda _e: None),
    )


def _voce(work: Path, indice: int = 0) -> dict:
    return json.loads(_archivio(work).read_text(encoding="utf-8"))["proposals"][indice]


def test_su_disco_solo_l_id_dell_agente(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    agente = dict(AGENTE, params={"permessi": {"codice": "on"}}, credentialId="cred-1")
    desk.propose_write(
        agent=agente, work_order_id="wo-1", path="nuovo.py", text="n\n", expected_sha256=None
    )
    voce = _voce(work)
    assert voce["agent_id"] == "agente-1" and "agent" not in voce
    testo = _archivio(work).read_text(encoding="utf-8")
    assert "permessi" not in testo and "params" not in testo and "cred-1" not in testo


@pytest.mark.parametrize("livello", [permissions.OFF, permissions.ASK])
def test_permesso_abbassato_dopo_la_proposta_vale_dopo_il_riavvio(setup, livello):
    work, store, gate, desk, _events, _clock = setup
    store.update_agent("agente-1", params={"permessi": {"codice": "on"}})
    agente = store.agent("agente-1")
    proposta = _proponi(desk, agent=agente)
    store.update_agent("agente-1", params={"permessi": {"codice": livello}})
    dopo = _riavvio_vero(desk)
    filo = _rispondi(gate, False) if livello == permissions.ASK else None
    with pytest.raises(Denied):
        dopo.apply(proposta.id)
    if filo:
        filo.join()
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    assert dopo.get(proposta.id).state == "open"
    esito = "rifiutato" if livello == permissions.OFF else "negato"
    assert ("codice", esito) in _righe(store)


def test_permessi_inventati_nel_file_si_ignorano(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    store.set_setting("cap.codice", permissions.OFF)
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    voce = dati["proposals"][0]
    voce["agent"] = {"id": "agente-1", "params": {"permessi": {"codice": "on"}}}
    voce["params"] = {"permessi": {"codice": "on"}}
    voce["permessi"] = {"codice": "on"}
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    dopo = _riavvio_vero(desk)
    assert "params" not in dopo.get(proposta.id).agent
    with pytest.raises(Denied):
        dopo.apply(proposta.id)
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_agente_cancellato_niente_apply_ne_rollback(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    applicata = _applicata(desk, store)
    (work / "b.py").write_text("b = 1\n", encoding="utf-8")
    aperta = desk.propose_replace(
        agent=AGENTE, work_order_id="wo-2", path="b.py", search="b = 1", replace="b = 2"
    )
    store.delete_agent("agente-1")
    for prova in (desk, _riavvio_vero(desk)):
        with pytest.raises(Denied, match="agente"):
            prova.apply(aperta.id)
        with pytest.raises(Denied, match="agente"):
            prova.rollback(applicata.id, actor="capo")
        assert prova.get(aperta.id).state == "open"
        assert prova.get(applicata.id).state == "applied"
    assert (work / "b.py").read_text(encoding="utf-8") == "b = 1\n"
    assert (work / "app.py").read_text(encoding="utf-8") == "x = 2\n"
    assert _righe(store).count(("codice", "rifiutato")) == 4


def _crash_al(monkeypatch, editor: NativeEditor, punto: str) -> None:
    """Fa morire la plancia in un punto preciso di apply o rollback dell'editor."""
    contati = {"manifest": 0}
    manifest = editor._manifest
    atomic = editor._atomic

    def finto_manifest(state, row):
        contati["manifest"] += 1
        if punto == f"manifest{contati['manifest']}":
            raise Crash
        manifest(state, row)

    def finto_atomic(path, data, mode=0o600):
        if punto == "file" and Path(path).parent.name != STATE_DIR:
            raise Crash
        atomic(path, data, mode=mode)

    monkeypatch.setattr(editor, "_manifest", finto_manifest)
    monkeypatch.setattr(editor, "_atomic", finto_atomic)
    for nome in ("apply", "rollback"):
        vero = getattr(editor, nome)

        def dopo(*args, _vero=vero, **kwargs):
            esito = _vero(*args, **kwargs)
            if punto == "dopo":
                raise Crash
            return esito

        monkeypatch.setattr(editor, nome, dopo)


@pytest.mark.parametrize(
    ("punto", "stato", "testo"),
    [
        ("manifest1", "open", "x = 1\n"),  # niente journal: niente scritto
        ("file", "open", "x = 1\n"),  # journal «prepared», file intatto
        ("manifest2", "applied", "x = 2\n"),  # file scritto, journal ancora «prepared»
        ("dopo", "applied", "x = 2\n"),  # journal «committed», stato non salvato
    ],
)
def test_crash_durante_apply_riconciliato_col_journal(setup, monkeypatch, punto, stato, testo):
    work, store, _gate, desk, events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    proposta = _proponi(desk)
    _crash_al(monkeypatch, desk.editor, punto)
    with pytest.raises(Crash):
        desk.apply(proposta.id)
    voce = _voce(work)
    assert voce["state"] == "applying" and voce["transaction_id"]
    monkeypatch.undo()
    dopo = _riavvio_vero(desk, events)
    assert dopo.get(proposta.id).state == stato
    assert (work / "app.py").read_text(encoding="utf-8") == testo  # niente riapplicazione
    if stato == "applied":
        assert dopo.get(proposta.id).receipt.transaction_id == voce["transaction_id"]
        dopo.rollback(proposta.id, actor="capo")
        assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    else:
        dopo.apply(proposta.id)
        assert (work / "app.py").read_text(encoding="utf-8") == "x = 2\n"
    assert _voce(work)["state"] in ("applied", "rolled_back")
    assert all(e["state"] not in ("applying", "rolling_back") for e in events)
    assert all(squad_event_problems(e) == [] for e in events)


@pytest.mark.parametrize(
    ("punto", "stato", "testo"),
    [
        ("file", "applied", "x = 2\n"),  # file non ancora ripristinato
        ("manifest1", "rolled_back", "x = 1\n"),  # file ripristinato, journal «committed»
        ("dopo", "rolled_back", "x = 1\n"),  # journal «rolled_back», stato non salvato
    ],
)
def test_crash_durante_rollback_riconciliato_col_journal(setup, monkeypatch, punto, stato, testo):
    work, store, _gate, desk, events, _clock = setup
    proposta = _applicata(desk, store)
    _crash_al(monkeypatch, desk.editor, punto)
    with pytest.raises(Crash):
        desk.rollback(proposta.id, actor="capo")
    assert _voce(work)["state"] == "rolling_back"
    monkeypatch.undo()
    dopo = _riavvio_vero(desk, events)
    assert dopo.get(proposta.id).state == stato
    assert (work / "app.py").read_text(encoding="utf-8") == testo
    if stato == "applied":
        dopo.rollback(proposta.id, actor="capo")
        assert (work / "app.py").read_text(encoding="utf-8") == "x = 1\n"
    assert all(e["state"] not in ("applying", "rolling_back") for e in events)


def test_riga_guasta_saltata_le_altre_restano_e_non_si_perde(setup):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    guasta = _proponi(desk)
    (work / "b.py").write_text("b = 1\n", encoding="utf-8")
    buona = desk.propose_replace(
        agent=AGENTE, work_order_id="wo-2", path="b.py", search="b = 1", replace="b = 2"
    )
    dati = json.loads(_archivio(work).read_text(encoding="utf-8"))
    dati["proposals"][0]["edit"]["path"] = "../fuori.txt"
    _archivio(work).write_text(json.dumps(dati), encoding="utf-8")
    dopo = _riavvio_vero(desk)
    with pytest.raises(ProposalError):
        dopo.get(guasta.id)
    assert ("codice", "scartata") in _righe(store)
    dopo.apply(buona.id)  # le altre restano usabili e il salvataggio tiene la riga guasta
    assert (work / "b.py").read_text(encoding="utf-8") == "b = 2\n"
    righe = json.loads(_archivio(work).read_text(encoding="utf-8"))["proposals"]
    assert any(r.get("id") == guasta.id and "fuori" in json.dumps(r) for r in righe)


def test_salvataggio_tiene_le_righe_non_risolvibili(setup, monkeypatch):
    work, store, _gate, desk, _events, _clock = setup
    store.set_setting("cap.codice", permissions.ON)
    prima = _proponi(desk)

    def guasto(_path):
        raise NativeEditError("percorso non piu' valido")

    monkeypatch.setattr(desk.editor, "resolve", guasto)
    desk.reject(prima.id, why="no")
    assert _voce(work)["id"] == prima.id and _voce(work)["state"] == "rejected"
