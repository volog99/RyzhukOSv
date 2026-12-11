"""MZ4d: ripresa dei Progetti-run dopo il riavvio (spec motore, L2; criteri 22 e 42).

Il riavvio si simula chiudendo lo Store e riaprendo lo stesso file: e' un processo nuovo
per tutto cio' che non sta su disco. Solo dati finti, niente rete.
"""

from __future__ import annotations

import os
import sqlite3
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from ryzhuk_os import mission as mission_module
from ryzhuk_os import permissions
from ryzhuk_os.blocco_avvio import BloccoAvvio, cartella_per
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
)
from ryzhuk_os.contracts.workflow import WorkflowCheckpoint
from ryzhuk_os.durable_execution import GovernedRecovery, resume_decision
from ryzhuk_os.gate import Gate
from ryzhuk_os.long_running_runtime import DurableFact, ResumePacket
from ryzhuk_os.motore.ripresa import EsitoRipresa, recover
from ryzhuk_os.permissions import ASK, ON, Actor
from ryzhuk_os.store import Store

PROGETTO = "wo-progetto"
CHIUSA = "wo-tappa-chiusa"
A_META = "wo-tappa-a-meta"
VECCHIO = "2000-01-01T00:00:00+00:00"


def ordine(id_, stato, parent_id="", **campi) -> WorkOrder:
    return WorkOrder(
        id=id_,
        project_id="progetto-finto",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Engineer",
        objective="Ripresa dopo il riavvio",
        acceptance_criteria=("riparte senza rifare il fatto",),
        required_evidence=("test@1",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        status=WorkOrderStatus(stato),
        parent_id=parent_id,
        **campi,
    )


def punto(store, work_order_id, stato) -> WorkflowCheckpoint:
    flusso = store.workflow_store
    return flusso.checkpoint(
        WorkflowCheckpoint(
            id="cp_" + uuid.uuid4().hex,
            work_order_id=work_order_id,
            status=stato,
            position=flusso.next_position(work_order_id),
            payload={},
        )
    )


def riga(percorso: Path, sql: str, valori: tuple) -> None:
    conn = sqlite3.connect(percorso)
    try:
        conn.execute(sql, valori)
        conn.commit()
    finally:
        conn.close()


def run_attivo(percorso: Path, run_id: str, work_order_id: str, stato="attivo") -> None:
    riga(
        percorso,
        "INSERT INTO projects_runs (id, work_order_id, nome, stato) VALUES (?, ?, ?, ?)",
        (run_id, work_order_id, "Progetto finto", stato),
    )


def tappa_run(percorso: Path, run_id: str, work_order_id: str, pr: int, branch: str) -> None:
    riga(
        percorso,
        "INSERT INTO stage_runs (id, project_run_id, work_order_id, passo, branch, pr)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("sr-" + uuid.uuid4().hex, run_id, work_order_id, "esecuzione", branch, pr),
    )


def permesso(store, livello=ON) -> None:
    store.set_setting("cap.sessioni_controllo", livello)
    store.set_setting(
        "agent_permessi." + permissions.MANAGER_AGENT_ID, {"sessioni_controllo": livello}
    )


def motore(store, **campi) -> GovernedRecovery:
    gate = campi.pop("gate", None) or Gate(store, lambda _evento: None)
    return GovernedRecovery(store, gate, Actor("gestore"), **campi)


@pytest.fixture
def percorso(tmp_path) -> Path:
    """Un Progetto-run con una tappa chiusa e una a meta', poi il processo «muore»."""
    file = tmp_path / "archivio" / "hub.sqlite3"
    store = Store(file)
    store.contracts.save(ordine(PROGETTO, "running"))
    store.contracts.save(ordine(CHIUSA, "closed", parent_id=PROGETTO))
    store.contracts.save(
        ordine(A_META, "running", parent_id=PROGETTO, inputs={"agentId": "agente-finto"})
    )
    punto(store, CHIUSA, "running")
    punto(store, CHIUSA, "closed")
    punto(store, A_META, "running")
    permesso(store)
    store.close()
    run_attivo(file, "pr-1", PROGETTO)
    tappa_run(file, "pr-1", CHIUSA, 6, "tappa-chiusa")
    tappa_run(file, "pr-1", A_META, 7, "tappa-a-meta")
    return file


@pytest.fixture
def riaperto(percorso):
    store = Store(percorso)
    yield store
    store.close()


def in_coda(store) -> list[dict]:
    righe = store.workflow_store._db.execute(
        "SELECT work_order_id, status, payload FROM workflow_queue ORDER BY rowid"
    ).fetchall()
    return [dict(r) for r in righe]


# --- criteri 22 e 42 ----------------------------------------------------------------------


def test_ripresa_dopo_riavvio(riaperto):
    esito = motore(riaperto).recover()
    assert isinstance(esito, EsitoRipresa)
    assert esito.riprese == (A_META,)
    coda = in_coda(riaperto)
    assert [voce["work_order_id"] for voce in coda] == [A_META]
    voce = riaperto.workflow_store.live_item(A_META)
    assert voce is not None and voce.status == "pending"
    # dall'ultimo checkpoint, con la PR gia' aperta: niente PR nuova
    ultimo = riaperto.workflow_store.latest_checkpoint(A_META)
    assert voce.payload["checkpoint"] == ultimo.position
    assert voce.payload["pr"] == 7 and voce.payload["branch"] == "tappa-a-meta"
    assert voce.payload["progetto"] == "pr-1"
    assert riaperto.contracts.get("work-order", CHIUSA).status == WorkOrderStatus.CLOSED


def test_ripresa_all_avvio(percorso):
    """Store su disco e processo nuovo: la tappa a meta' riparte senza clic."""
    primo = Store(percorso)
    try:
        assert motore(primo).recover().riprese == (A_META,)
        # il lavoratore la prende, poi il processo muore senza piu' battiti
        preso = primo.workflow_store.dequeue()
        assert preso is not None and preso.work_order_id == A_META
    finally:
        primo.close()
    riga(percorso, "UPDATE workflow_queue SET heartbeat_at=?", (VECCHIO,))
    secondo = Store(percorso)
    try:
        esito = motore(secondo).recover()
        assert esito.riprese == (A_META,)
        assert secondo.contracts.get("work-order", A_META).status == WorkOrderStatus.RUNNING
        coda = in_coda(secondo)
        assert [(v["work_order_id"], v["status"]) for v in coda] == [(A_META, "pending")]
    finally:
        secondo.close()


def test_secondo_recover_non_duplica(riaperto):
    primo = motore(riaperto).recover()
    secondo = recover(riaperto, motore(riaperto))
    assert primo.riprese == (A_META,)
    assert secondo.riprese == () and secondo.gia_in_coda == (A_META,)
    assert len(in_coda(riaperto)) == 1


def test_battito_ancora_vivo_non_si_riaccoda(riaperto):
    motore(riaperto).recover()
    riaperto.workflow_store.dequeue()
    esito = motore(riaperto).recover()
    assert esito.gia_in_coda == (A_META,) and esito.riprese == ()
    assert [v["status"] for v in in_coda(riaperto)] == ["dequeued"]


def test_voce_ferma_riaccodata_prende_ramo_e_pr(percorso):
    """La voce del processo morto aveva un payload vecchio: si aggiorna col CAS sul battito."""
    primo = Store(percorso)
    try:
        primo.workflow_store.enqueue_once(A_META, 0, {"pr": 0, "branch": "", "altro": 1})
        assert primo.workflow_store.dequeue() is not None
    finally:
        primo.close()
    riga(percorso, "UPDATE workflow_queue SET heartbeat_at=?", (VECCHIO,))
    secondo = Store(percorso)
    try:
        pacchetti = SimpleNamespace(resume=lambda _missione, _ordine: pacchetto_finto())
        esito = motore(secondo, packets=pacchetti).recover()
        assert esito.riprese == (A_META,)
        voce = secondo.workflow_store.live_item(A_META)
        assert voce is not None and voce.status == "pending"
        assert voce.payload["pr"] == 7 and voce.payload["branch"] == "tappa-a-meta"
        assert voce.payload["pacchetto"]["work_order_id"] == A_META
        assert voce.payload["altro"] == 1 and voce.payload["motivo"] == "ripresa"
    finally:
        secondo.close()


def test_requeue_stale_col_payload_rispetta_il_cas(riaperto):
    flusso = riaperto.workflow_store
    flusso.enqueue_once(A_META, 0, {"pr": 0})
    vista = flusso.dequeue()
    riga_cambiata = "UPDATE workflow_queue SET heartbeat_at=? WHERE id=?"
    riaperto.workflow_store._db.execute(riga_cambiata, ("2001-01-01T00:00:00+00:00", vista.id))
    assert flusso.requeue_stale(vista, payload={"pr": 7}) is None
    assert flusso.live_item(A_META).payload == {"pr": 0}


def _morto_entro_la_scadenza(percorso):
    primo = Store(percorso)
    try:
        assert motore(primo).recover().riprese == (A_META,)
        assert primo.workflow_store.dequeue() is not None
    finally:
        primo.close()  # muore subito: il battito resta recente


def test_riavvio_entro_la_scadenza_riprende_la_voce_morta(percorso):
    _morto_entro_la_scadenza(percorso)
    secondo = Store(percorso)
    try:
        esito = motore(secondo).recover(all_avvio=True)
        assert esito.riprese == (A_META,)
        assert [v["status"] for v in in_coda(secondo)] == ["pending"]
    finally:
        secondo.close()


def test_fuori_dall_avvio_il_battito_recente_si_rispetta(percorso):
    _morto_entro_la_scadenza(percorso)
    secondo = Store(percorso)
    try:
        esito = motore(secondo).recover()
        assert esito.gia_in_coda == (A_META,)
        assert [v["status"] for v in in_coda(secondo)] == ["dequeued"]
    finally:
        secondo.close()


def test_all_avvio_non_ruba_il_lavoro_di_questo_processo(riaperto):
    motore(riaperto).recover()
    riaperto.workflow_store.dequeue()
    esito = motore(riaperto).recover(all_avvio=True)
    assert esito.gia_in_coda == (A_META,) and esito.riprese == ()
    assert [v["status"] for v in in_coda(riaperto)] == ["dequeued"]


def test_all_avvio_non_ruba_la_voce_di_un_altro_processo_vivo(percorso):
    """Due archivi sulla stessa base (due Avvia.cmd): il primo e' vivo e tiene il blocco."""
    primo = Store(percorso)
    secondo = None
    try:
        assert motore(primo).recover().riprese == (A_META,)
        assert primo.workflow_store.dequeue() is not None
        secondo = Store(percorso)
        esito = motore(secondo).recover(all_avvio=True)
        assert esito.gia_in_coda == (A_META,) and esito.riprese == ()
        assert [v["status"] for v in in_coda(secondo)] == ["dequeued"]
    finally:
        if secondo is not None:
            secondo.close()
        primo.close()


def test_la_chiusura_libera_il_blocco(percorso):
    cartella = percorso.with_name(percorso.name + ".avvii")
    primo = Store(percorso)
    try:
        motore(primo).recover()
        voce = primo.workflow_store.dequeue()
        assert len(list(cartella.glob("*.lock"))) == 1
    finally:
        primo.close()
    assert list(cartella.glob("*.lock")) == []
    secondo = Store(percorso)
    try:
        assert secondo.workflow_store.claim_alive(voce.id) is False
    finally:
        secondo.close()


def test_processo_morto_senza_pulire(percorso):
    """Il sistema operativo libera il blocco, ma il file resta: la voce e' morta."""
    cartella = percorso.with_name(percorso.name + ".avvii")
    primo = Store(percorso)
    try:
        motore(primo).recover()
        voce = primo.workflow_store.dequeue()
        blocco = primo.workflow_store._avvio
        fd, blocco._fd = blocco._fd, None
        os.close(fd)  # come alla morte del processo: blocco libero, file rimasto
        assert len(list(cartella.glob("*.lock"))) == 1
        secondo = Store(percorso)
        try:
            assert secondo.workflow_store.claim_alive(voce.id) is False
            assert list(cartella.glob("*.lock")) == []
            assert motore(secondo).recover(all_avvio=True).riprese == (A_META,)
        finally:
            secondo.close()
    finally:
        primo.close()


@pytest.mark.parametrize("battito, attesa", [(None, "gia_in_coda"), (VECCHIO, "riprese")])
def test_voce_senza_id_di_avvio_vale_il_battito(percorso, battito, attesa):
    _morto_entro_la_scadenza(percorso)
    riga(percorso, "DELETE FROM workflow_claims", ())
    if battito:
        riga(percorso, "UPDATE workflow_queue SET heartbeat_at=?", (battito,))
    store = Store(percorso)
    try:
        esito = motore(store).recover(all_avvio=True)
        assert getattr(esito, attesa) == (A_META,)
    finally:
        store.close()


def test_blocco_di_un_archivio_in_memoria():
    blocco = BloccoAvvio(cartella_per(""))
    assert blocco.tieni() is True
    assert blocco.vivo(blocco.id) is True and blocco.vivo("altro") is None
    assert blocco.vivo("") is None
    blocco.chiudi()
    blocco.chiudi()


def test_tappa_in_coda_mai_partita_non_parte(riaperto):
    riaperto.contracts.save(ordine("wo-mai-partita", "queued", parent_id=PROGETTO))
    esito = motore(riaperto).recover()
    assert esito.riprese == (A_META,)
    assert [v["work_order_id"] for v in in_coda(riaperto)] == [A_META]


def test_tappa_in_coda_con_un_passo_riparte(percorso):
    tappa_run(percorso, "pr-1", "wo-partita", 0, "tappa-partita")
    store = Store(percorso)
    try:
        store.contracts.save(ordine("wo-partita", "queued", parent_id=PROGETTO))
        esito = motore(store).recover()
        assert set(esito.riprese) == {A_META, "wo-partita"}
    finally:
        store.close()


def test_passo_senza_pr_non_copre_quello_con_la_pr(percorso):
    tappa_run(percorso, "pr-1", A_META, 0, "")
    store = Store(percorso)
    try:
        passo = store.workflow_store.stage_run(A_META)
        assert passo["pr"] == 7 and passo["branch"] == "tappa-a-meta"
    finally:
        store.close()


def test_enqueue_once_e_atomico(riaperto):
    flusso = riaperto.workflow_store
    primo, nuovo = flusso.enqueue_once(A_META, 1, {"a": 1})
    secondo, ancora = flusso.enqueue_once(A_META, 1, {"a": 2})
    assert nuovo is True and ancora is False
    assert secondo.id == primo.id and secondo.payload == {"a": 1}


# --- freno, pausa e permesso --------------------------------------------------------------


def test_col_freno_tirato_nulla_riparte(riaperto):
    riaperto.set_setting("pausa", True)
    righe_prima = len(riaperto.ledger.read(limit=500))
    esito = motore(riaperto).recover()
    assert esito.fermo and esito.riprese == ()
    assert in_coda(riaperto) == []
    assert len(riaperto.ledger.read(limit=500)) == righe_prima + 1


def test_gestore_in_pausa_nulla_riparte(riaperto):
    gate = Gate(riaperto, lambda _evento: None)
    gate.agent_paused = lambda agente: agente == permissions.MANAGER_AGENT_ID
    esito = motore(riaperto, gate=gate).recover()
    assert esito.fermo and in_coda(riaperto) == []


def test_agente_della_tappa_in_pausa_resta_ferma(riaperto):
    gate = Gate(riaperto, lambda _evento: None)
    gate.agent_paused = lambda agente: agente == "agente-finto"
    esito = motore(riaperto, gate=gate).recover()
    assert esito.in_pausa == (A_META,) and in_coda(riaperto) == []


def test_capo_della_tappa_in_pausa_resta_ferma(riaperto):
    riaperto.contracts.save(
        ordine(A_META, "running", parent_id=PROGETTO, inputs={"bossId": "capo-finto"})
    )
    gate = Gate(riaperto, lambda _evento: None)
    gate.agent_paused = lambda agente: agente == "capo-finto"
    esito = motore(riaperto, gate=gate).recover()
    assert esito.in_pausa == (A_META,) and in_coda(riaperto) == []


def test_permesso_da_chiedere_diventa_proposta(riaperto):
    permesso(riaperto, ASK)
    esito = motore(riaperto).recover()
    assert esito.proposte == (A_META,) and in_coda(riaperto) == []


def test_permesso_spento_ferma_il_giro(riaperto):
    permesso(riaperto, permissions.OFF)
    esito = motore(riaperto).recover()
    assert esito.fermo and in_coda(riaperto) == []


def test_ogni_ripresa_lascia_una_riga_firmata(riaperto):
    motore(riaperto).recover()
    righe = riaperto.ledger.read(limit=50)
    assert any(r["action"] == "sessioni_controllo" and r["outcome"] == "fatto" for r in righe)
    assert riaperto.ledger.verify()["ok"] is True


# --- esecuzione non confermata e decisione ------------------------------------------------


def test_esecuzione_non_confermata_va_verificata(riaperto):
    punto(riaperto, A_META, "execution_running")
    esito = motore(riaperto).recover()
    assert esito.riprese == () and in_coda(riaperto) == []
    assert [tappa for tappa, _motivo in esito.da_verificare] == [A_META]


@pytest.mark.parametrize(
    ("stato", "attesa"),
    [
        (None, "fresh"),
        ("execution_running", "verify"),
        ("execution_returned", "finish"),
        ("execution_succeeded", "done"),
        ("execution_finished", "done"),
        ("execution_failed", "verify"),
        ("dead_letter", "verify"),
    ],
)
def test_resume_decision(riaperto, stato, attesa):
    if stato:
        punto(riaperto, A_META, stato)
    decisione, posizione = resume_decision(riaperto.workflow_store, A_META)
    assert decisione == attesa
    assert posizione == riaperto.workflow_store.latest_checkpoint(A_META).position


def test_resume_decision_senza_ordine(riaperto):
    assert resume_decision(riaperto.workflow_store, "") == ("fresh", 0)
    assert resume_decision(riaperto.workflow_store, "wo-mai-visto") == ("fresh", 0)


# --- errori, valori vuoti, database vecchi e nuovi ----------------------------------------


def test_errore_su_un_run_non_ferma_gli_altri(percorso):
    run_attivo(percorso, "pr-rotto", "wo-che-non-esiste")
    store = Store(percorso)
    try:
        esito = motore(store).recover()
        assert esito.riprese == (A_META,)
        assert [run for run, _testo in esito.errori] == ["pr-rotto"]
        assert all("Error" not in testo for _run, testo in esito.errori)
    finally:
        store.close()


def test_errore_su_una_tappa_non_ferma_le_altre(riaperto):
    altra = "wo-altra-tappa"
    riaperto.contracts.save(ordine(altra, "running", parent_id=PROGETTO))
    originale = riaperto.workflow_store.enqueue_once

    def guasto(work_order_id, priority, payload):
        if work_order_id == A_META:
            raise sqlite3.OperationalError("disco finto pieno")
        return originale(work_order_id, priority, payload)

    with mock.patch.object(riaperto.workflow_store, "enqueue_once", guasto):
        esito = motore(riaperto).recover()
    assert esito.riprese == (altra,)
    assert [tappa for tappa, _ in esito.errori] == [A_META]
    righe = riaperto.ledger.read(limit=50)
    assert any(r["outcome"] == "non riuscito" for r in righe)


def test_run_chiuso_o_progetto_terminale_si_salta(percorso):
    riga(percorso, "UPDATE projects_runs SET stato='chiuso'", ())
    store = Store(percorso)
    try:
        assert motore(store).recover().riprese == ()
        assert in_coda(store) == []
    finally:
        store.close()


def test_senza_progetti_non_scrive_nulla(tmp_path):
    store = Store(tmp_path / "hub.sqlite3")
    try:
        prima = len(store.ledger.read(limit=500))
        esito = motore(store).recover()
        assert esito == EsitoRipresa()
        assert esito.totale == 0
        assert len(store.ledger.read(limit=500)) == prima
    finally:
        store.close()


def test_tabelle_mancanti_non_rompono(tmp_path):
    file = tmp_path / "hub.sqlite3"
    Store(file).close()
    riga(file, "DROP TABLE projects_runs", ())
    riga(file, "DROP TABLE stage_runs", ())
    store = Store(file)
    try:
        assert store.workflow_store.active_project_runs() == []
        assert store.workflow_store.stage_run("qualunque") is None
        assert motore(store).recover() == EsitoRipresa()
    finally:
        store.close()


def test_database_piu_nuovo_resta_in_sola_lettura(percorso):
    riga(percorso, "PRAGMA user_version = 99", ())
    store = Store(percorso)
    try:
        assert store.sola_lettura is True
        esito = motore(store).recover()
        assert esito.fermo and esito.riprese == ()
    finally:
        store.close()


def test_valori_vuoti_nelle_righe_non_rompono(percorso):
    riga(percorso, "UPDATE stage_runs SET branch='', pr=0", ())
    store = Store(percorso)
    try:
        esito = motore(store).recover()
        voce = store.workflow_store.live_item(A_META)
        assert esito.riprese == (A_META,)
        assert voce.payload["pr"] == 0 and voce.payload["branch"] == ""
    finally:
        store.close()


# --- porte opzionali: pacchetto di ripresa e sessioni -------------------------------------


def pacchetto_finto() -> ResumePacket:
    return ResumePacket(
        mission_id="m-1",
        work_order_id=A_META,
        objective="Ripresa dopo il riavvio",
        resume_from_sequence=3,
        state="a meta'",
        next_actions=("finire i test",),
        durable_facts=(DurableFact("pr", "7", "stage_runs"),),
        artifact_refs=(),
        context_refs=(),
        blockers=(),
        compact_summary="fatto meta' lavoro",
        prior_token_spent=10,
        state_hash="h",
        completed=("scritto il test",),
    )


def test_pacchetto_e_sessioni_viaggiano_con_la_ripresa(riaperto):
    pacchetti = SimpleNamespace(resume=lambda _missione, _ordine: pacchetto_finto())
    sessioni = mock.Mock(return_value=2)
    esito = motore(riaperto, packets=pacchetti, requeue_sessions=sessioni).recover()
    voce = riaperto.workflow_store.live_item(A_META)
    assert ResumePacket.from_dict(voce.payload["pacchetto"]) == pacchetto_finto()
    assert esito.sessioni == 2
    sessioni.assert_called_once()


def test_resume_packet_andata_e_ritorno():
    pacchetto = pacchetto_finto()
    assert ResumePacket.from_dict(pacchetto.to_dict()) == pacchetto
    vuoto = ResumePacket.from_dict({})
    assert vuoto.work_order_id == "" and vuoto.durable_facts == ()
    assert ResumePacket.from_dict(None) == vuoto
    rotto = ResumePacket.from_dict({"durable_facts": [{"key": "k"}, "x"], "prior_token_spent": "?"})
    assert rotto.prior_token_spent == 0
    assert rotto.durable_facts == (DurableFact("k", "", ""),)


# --- mission.resume: freno e doppia ripresa -----------------------------------------------


class _FiloFinto:
    avviati: list = []

    def __init__(self, target=None, daemon=None):
        self.target = target

    def start(self):
        _FiloFinto.avviati.append(self.target)


@pytest.fixture
def missione(tmp_path):
    store = Store(tmp_path / "hub.sqlite3")
    store.add_agent(name="Capo", kind="api", provider="deepseek", model="deepseek-chat")
    filo = "mission:" + "a" * 12
    store.add_message(filo, "system", "Missione", "Missione affidata a Capo: sistemare il tetto")
    hub = SimpleNamespace(gate=Gate(store, lambda _evento: None))
    _FiloFinto.avviati = []
    yield store, hub
    with mission_module.ACTIVE_LOCK:
        mission_module.ACTIVE.discard("a" * 12)
    store.close()


def test_mission_resume_rispetta_il_freno(missione):
    store, hub = missione
    store.set_setting("pausa", True)
    with mock.patch.object(mission_module.threading, "Thread", _FiloFinto):
        esito = mission_module.resume(store, hub, lambda _e: None, "a" * 12)
    assert "freno" in esito["error"]
    assert _FiloFinto.avviati == []


def test_mission_resume_due_volte_un_solo_filo(missione):
    store, hub = missione
    with mock.patch.object(mission_module.threading, "Thread", _FiloFinto):
        primo = mission_module.resume(store, hub, lambda _e: None, "a" * 12)
        secondo = mission_module.resume(store, hub, lambda _e: None, "a" * 12)
    assert primo.get("resumed") is True
    assert "gia' girando" in secondo["error"]
    assert len(_FiloFinto.avviati) == 1
