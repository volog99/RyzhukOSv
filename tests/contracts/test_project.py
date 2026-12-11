"""S19, criteri 1 (project) e 17: un progetto dall'inizio alla fine (spec plancia e squadra, 6bis).

Il progetto e' un work order radice nel `WorkflowStore`; la fase vive in `payload["phase"]` del
checkpoint. Tre ok del capo (idea, spec, prodotto), ciascuno legato all'impronta del documento
con `OwnerInbox.act`: senza ok il progetto resta fermo, un ok su una versione vecchia e' rifiutato.
Modelli finti scrivono i documenti; nessuna rete, nessun token.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import jsonschema
import pytest

from ryzhuk_os import project_api
from ryzhuk_os.approval_digest import ApprovalBinding, canonicalize, sha256_jcs
from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.project import (
    ApprovalGate,
    ProjectPhase,
    ProjectPhaseState,
    check_phase_step,
    phase_for,
)
from ryzhuk_os.contracts.workflow import WorkflowTransition
from ryzhuk_os.durable import PolicyError, WorkflowEngine
from ryzhuk_os.owner_inbox import OwnerInbox
from ryzhuk_os.project_flow import ProjectFlow
from ryzhuk_os.store import Store

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "project-phase.schema.json"
    ).read_text(encoding="utf-8")
)

H1 = "sha256:" + "a" * 64
H2 = "sha256:" + "b" * 64


def modello_finto(fase: str, versione: int = 1) -> str:
    """Un modello finto: scrive il documento della fase, senza rete."""
    return f"[{fase} v{versione}] documento scritto dal modello finto"


@pytest.fixture()
def store():
    archivio = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
    yield archivio
    archivio.close()


@pytest.fixture()
def flow(store):
    engine = WorkflowEngine(store.workflow_store, ledger=store.ledger)
    return ProjectFlow(engine, OwnerInbox())


def ok(flow, pid, gate, testo):
    """Il modello finto propone, il capo approva la versione che vede."""
    item = flow.propose(pid, gate, testo)
    return flow.approve(pid, item.id)


def fino_a_risk_assessed(flow, pid):
    for stato in ("clarified", "scoped", "risk_assessed"):
        flow.advance(pid, stato)


def fino_a_human_approval(flow, pid):
    fino_a_risk_assessed(flow, pid)
    ok(flow, pid, "idea", modello_finto("idea"))
    flow.advance(pid, "planned")
    ok(flow, pid, "spec", modello_finto("spec"))
    for stato in (
        "approved",
        "queued",
        "running",
        "self_checked",
        "independent_review",
    ):
        flow.advance(pid, stato)
    flow.advance(pid, "integration_review", reviews=("revisione-indipendente@1",))
    flow.advance(pid, "release_candidate")
    flow.advance(pid, "human_approval")


# ------------------------------------------------------------------- contratto


def test_andata_e_ritorno_e_schema():
    stato = ProjectPhaseState(
        project_id="prj-1",
        phase=ProjectPhase.SPEC,
        documents={"idea": H1, "spec": H2},
        approvals={"idea": H1},
    )
    dati = stato.to_dict()
    jsonschema.validate(dati, SCHEMA)
    assert ProjectPhaseState.from_dict(dati) == stato
    assert decode_contract(encode_contract(stato)) == stato
    assert stato.approved(ApprovalGate.IDEA)
    assert not stato.approved(ApprovalGate.SPEC)


@pytest.mark.parametrize(
    "cambi",
    [
        {"projectId": ""},
        {"projectId": None},
        {"phase": "collaudo"},
        {"documents": {"idea": "md5:123"}},
        {"documents": {"altro": H1}},
        {"approvals": {"spec": "sha256:corto"}},
        {"documents": "non un oggetto"},
        {"schemaVersion": 0},
    ],
)
def test_valori_non_validi_rifiutati_da_classe_e_schema(cambi):
    dati = ProjectPhaseState(project_id="prj-1").to_dict()
    dati.update(cambi)
    with pytest.raises(ContractValidationError):
        ProjectPhaseState.from_dict(dati)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dati, SCHEMA)


def test_valori_vuoti_al_predefinito():
    stato = ProjectPhaseState.from_dict({"projectId": "prj-1", "documents": None})
    assert stato.phase is ProjectPhase.REQUEST
    assert stato.documents == {} and stato.approvals == {}


def test_fase_che_salta_una_precedente_rifiutata():
    check_phase_step(ProjectPhase.IDEA, ProjectPhase.SPEC)
    check_phase_step(ProjectPhase.VERIFY, ProjectPhase.EXECUTE)  # ritorno: ammesso
    with pytest.raises(ContractValidationError):
        check_phase_step(ProjectPhase.IDEA, ProjectPhase.PLAN)
    with pytest.raises(ContractValidationError):
        check_phase_step(ProjectPhase.REQUEST, ProjectPhase.DELIVER)


def test_fase_dallo_stato():
    assert phase_for("draft", ProjectPhase.REQUEST) is ProjectPhase.REQUEST
    assert phase_for("risk_assessed", ProjectPhase.IDEA) is ProjectPhase.IDEA
    assert phase_for("planned", ProjectPhase.IDEA) is ProjectPhase.SPEC
    assert phase_for("planned", ProjectPhase.EXECUTE) is ProjectPhase.PLAN
    assert phase_for("waiting_input", ProjectPhase.SPEC) is ProjectPhase.SPEC
    assert phase_for("human_approval", ProjectPhase.VERIFY) is ProjectPhase.DELIVER


def test_impronta_stabile_e_legata_al_documento():
    assert canonicalize({"b": 1, "a": [1.0, "è"]}) == '{"a":[1,"è"],"b":1}'.encode()
    assert sha256_jcs({"a": 1, "b": 2}) == sha256_jcs({"b": 2, "a": 1})
    uno = ApprovalBinding("prj-1", "spec", "testo").digest()
    assert uno.startswith("sha256:") and len(uno) == 71
    assert uno != ApprovalBinding("prj-1", "spec", "testo cambiato").digest()
    assert uno != ApprovalBinding("prj-2", "spec", "testo").digest()
    assert uno != ApprovalBinding("prj-1", "idea", "testo").digest()


# --------------------------------------------------------------- criterio 17


def test_da_draft_a_closed_con_i_tre_ok(flow, store):
    order = flow.create("prj-1", "Un sito per le ricette di casa")
    assert order.status.value == "draft"
    assert flow.state("prj-1").phase is ProjectPhase.REQUEST
    fino_a_human_approval(flow, "prj-1")
    assert flow.state("prj-1").phase is ProjectPhase.DELIVER
    ok(flow, "prj-1", "product", modello_finto("consegna"))
    flow.advance("prj-1", "released", evidence=("test@1",))
    flow.advance("prj-1", "verified")
    chiuso = flow.advance("prj-1", "closed")
    assert chiuso.status.value == "closed"
    ultimo = store.workflow_store.latest_checkpoint("prj-1")
    assert ultimo.payload["phase"] == "deliver"
    assert ultimo.payload["project_id"] == "prj-1"
    fasi = [c.payload.get("phase") for c in store.workflow_store.checkpoints("prj-1")]
    assert [f for i, f in enumerate(fasi) if i == 0 or fasi[i - 1] != f] == [
        "request",
        "idea",
        "spec",
        "plan",
        "execute",
        "verify",
        "deliver",
    ]
    azioni = [r.get("action") for r in store.ledger.read(limit=50)]
    assert azioni.count("progetto.ok") == 3


def test_senza_ok_idea_resta_fermo(flow):
    flow.create("prj-2", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-2")
    with pytest.raises(PolicyError, match="idea"):
        flow.advance("prj-2", "planned")
    flow.propose("prj-2", "idea", modello_finto("idea"))  # proposto ma non approvato
    with pytest.raises(PolicyError):
        flow.advance("prj-2", "planned")
    assert flow.order("prj-2").status.value == "risk_assessed"


def test_senza_ok_spec_resta_fermo(flow):
    flow.create("prj-3", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-3")
    ok(flow, "prj-3", "idea", modello_finto("idea"))
    flow.advance("prj-3", "planned")
    with pytest.raises(PolicyError, match="spec"):
        flow.advance("prj-3", "approved")
    assert flow.order("prj-3").status.value == "planned"
    assert flow.state("prj-3").phase is ProjectPhase.SPEC


def test_senza_ok_prodotto_resta_fermo(flow):
    flow.create("prj-4", "Obiettivo")
    fino_a_human_approval(flow, "prj-4")
    with pytest.raises(PolicyError, match="prodotto"):
        flow.advance("prj-4", "released", evidence=("test@1",))
    assert flow.order("prj-4").status.value == "human_approval"


def test_ok_con_impronta_vecchia_rifiutato(flow):
    flow.create("prj-5", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-5")
    vecchio = flow.propose("prj-5", "idea", modello_finto("idea", 1))
    flow.propose("prj-5", "idea", modello_finto("idea", 2))  # il documento cambia
    with pytest.raises(PolicyError, match="versione"):
        flow.approve("prj-5", vecchio.id)
    with pytest.raises(PolicyError):
        flow.advance("prj-5", "planned")
    assert flow.order("prj-5").status.value == "risk_assessed"


def test_documento_cambiato_dopo_l_ok_toglie_l_ok(flow):
    flow.create("prj-6", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-6")
    ok(flow, "prj-6", "idea", modello_finto("idea", 1))
    flow.propose("prj-6", "idea", modello_finto("idea", 2))
    assert not flow.state("prj-6").approved(ApprovalGate.IDEA)
    with pytest.raises(PolicyError):
        flow.advance("prj-6", "planned")


def test_documento_solo_nella_sua_fase(flow):
    flow.create("prj-7", "Obiettivo")
    with pytest.raises(PolicyError):
        flow.propose("prj-7", "spec", modello_finto("spec"))
    with pytest.raises(PolicyError):
        flow.propose("prj-7", "idea", "   ")


def test_fallimento_chiude_con_failed_o_rolled_back(flow):
    flow.create("prj-8", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-8")
    ok(flow, "prj-8", "idea", modello_finto("idea"))
    flow.advance("prj-8", "planned")
    ok(flow, "prj-8", "spec", modello_finto("spec"))
    for stato in ("approved", "queued", "running"):
        flow.advance("prj-8", stato)
    with pytest.raises(PolicyError):
        flow.fail("prj-8", "")
    assert flow.fail("prj-8", "i test non passano").status.value == "failed"

    flow.create("prj-9", "Obiettivo")
    fino_a_human_approval(flow, "prj-9")
    # da human_approval non si fallisce in silenzio: rifiutato con il motivo
    with pytest.raises(PolicyError):
        flow.fail("prj-9", "il capo non vuole il prodotto")


def test_rolled_back_da_release_candidate(flow):
    flow.create("prj-10", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-10")
    ok(flow, "prj-10", "idea", modello_finto("idea"))
    flow.advance("prj-10", "planned")
    ok(flow, "prj-10", "spec", modello_finto("spec"))
    for stato in ("approved", "queued", "running", "self_checked", "independent_review"):
        flow.advance("prj-10", stato)
    flow.advance("prj-10", "integration_review", reviews=("revisione@1",))
    flow.advance("prj-10", "release_candidate")
    assert flow.fail("prj-10", "la consegna rompe il sito").status.value == "rolled_back"


def test_riavvolgimento_non_toglie_gli_ok(flow):
    flow.create("prj-11", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-11")
    ok(flow, "prj-11", "idea", modello_finto("idea"))
    flow.advance("prj-11", "planned")
    order = flow.order("prj-11")
    flow.engine.riavvolgi(order, "scoped", "la spec non convince")
    assert flow.state("prj-11").phase is ProjectPhase.IDEA
    flow.advance("prj-11", "risk_assessed")
    flow.propose("prj-11", "idea", modello_finto("idea", 2))
    with pytest.raises(PolicyError):
        flow.advance("prj-11", "planned")


def test_incarico_figlio_legato_al_progetto(flow, store):
    flow.create("prj-12", "Obiettivo")
    with pytest.raises(PolicyError):
        flow.add_task("prj-12", "t-1", "Pagina iniziale", "Engineer")
    fino_a_risk_assessed(flow, "prj-12")
    ok(flow, "prj-12", "idea", modello_finto("idea"))
    flow.advance("prj-12", "planned")
    ok(flow, "prj-12", "spec", modello_finto("spec"))
    figlio = flow.add_task("prj-12", "t-1", "Pagina iniziale", "Engineer")
    assert figlio.parent_id == "prj-12" and figlio.project_id == "prj-12"
    assert figlio.responsible_role == "Engineer"
    with pytest.raises(PolicyError):
        flow.add_task("prj-12", "t-1", "Di nuovo", "Engineer")
    payload = store.workflow_store.latest_checkpoint("t-1").payload
    assert payload["project_id"] == "prj-12"
    # il figlio non ha gli ok della radice: avanza da solo
    flow.engine.apply(
        figlio,
        WorkflowTransition(
            id="t-x", work_order_id="t-1", actor="Engineer", target_status="clarified"
        ),
    )
    assert store.workflow_store.latest_checkpoint("t-1").payload["project_id"] == "prj-12"


def test_valori_vuoti_e_sconosciuti(flow):
    with pytest.raises(PolicyError):
        flow.create("", "Obiettivo")
    with pytest.raises(PolicyError):
        flow.create("prj-13", "  ")
    assert flow.state("sconosciuto") is None
    with pytest.raises(PolicyError):
        flow.advance("sconosciuto", "clarified")
    flow.create("prj-13", "Obiettivo")
    with pytest.raises(PolicyError):
        flow.create("prj-13", "Di nuovo")
    with pytest.raises(PolicyError):
        flow.approve("prj-13", "voce-inesistente")


def test_linea_del_tempo(flow):
    flow.create("prj-14", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-14")
    flow.propose("prj-14", "idea", modello_finto("idea"))
    vista = flow.timeline("prj-14")
    assert vista["projectId"] == "prj-14"
    assert vista["status"] == "risk_assessed"
    assert [f["phase"] for f in vista["phases"]] == [p.value for p in ProjectPhase]
    stati = {f["phase"]: f["state"] for f in vista["phases"]}
    assert stati["request"] == "done" and stati["idea"] == "current" and stati["spec"] == "todo"
    porte = {g["gate"]: g for g in vista["gates"]}
    assert porte["idea"]["state"] == "pending" and porte["idea"]["itemId"]
    assert porte["spec"]["state"] == "missing"
    assert vista["history"][0]["status"] == "draft"
    assert flow.timeline("sconosciuto") is None


# ------------------------------------------------------------ rotte (project_api)


def test_rotte_permessi_e_registro(flow):
    righe = []

    def note(outcome, detail, why):
        righe.append((outcome, detail, why))

    corpo = {"projectId": "prj-20", "objective": "Obiettivo"}
    assert project_api.create(flow, corpo, admin=False, note=note)[1] == 403
    assert righe[-1][0] == "negato" and flow.state("prj-20") is None
    vista, stato = project_api.create(flow, corpo, admin=True, note=note)
    assert stato == 201 and vista["projectId"] == "prj-20" and righe[-1][0] == "creato"
    assert project_api.create(flow, {}, admin=True, note=note)[1] == 400
    assert project_api.create(flow, None, admin=True, note=note)[1] == 400

    def agisci(azione, corpo, admin=True, panel=False):
        return project_api.act(flow, "prj-20", azione, corpo, admin=admin, panel=panel, note=note)

    for stato_dopo in ("clarified", "scoped", "risk_assessed"):
        agisci("advance", {"target": stato_dopo})
    assert agisci("advance", {"target": "planned"})[1] == 400
    assert righe[-1][0] == "rifiutato"
    proposta = agisci("documents", {"gate": "idea", "text": modello_finto("idea")})
    assert proposta["itemId"] and proposta["hash"].startswith("sha256:")
    # l'ok solo dalla plancia, anche per l'amministratore
    assert agisci("approve", {"itemId": proposta["itemId"]}, panel=False)[1] == 403
    assert righe[-1] == ("negato", "approve prj-20", "fuori dal pannello")
    assert agisci("approve", {"itemId": proposta["itemId"]}, admin=False, panel=True)[1] == 403
    vista = agisci("approve", {"itemId": proposta["itemId"]}, panel=True)
    assert {g["gate"]: g["state"] for g in vista["gates"]}["idea"] == "approved"
    assert agisci("advance", {"target": "planned"})["phase"] == "spec"
    assert agisci("advance", None)[1] == 400
    assert agisci("fail", {"reason": ""})[1] == 400
    assert agisci("boh", {})[1] == 404
    assert project_api.timeline(flow, "prj-20", admin=False)[1] == 403
    assert project_api.timeline(flow, "nessuno", admin=True)[1] == 404
    sconosciuto = project_api.act(
        flow, "nessuno", "advance", {}, admin=True, panel=False, note=note
    )
    assert sconosciuto[1] == 404


# ------------------------------------------------------- correzioni di revisione


def test_impronta_su_tutto_il_testo(flow):
    flow.create("prj-30", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-30")
    comune = "x" * 2000
    primo = flow.propose("prj-30", "idea", comune + " versione A")
    flow.approve("prj-30", primo.id)
    secondo = flow.propose("prj-30", "idea", comune + " versione B")
    assert secondo.resource_hash != primo.resource_hash
    assert not flow.state("prj-30").approved(ApprovalGate.IDEA)
    with pytest.raises(PolicyError):
        flow.advance("prj-30", "planned")
    # un testo troppo lungo si rifiuta, mai tagliato in silenzio
    with pytest.raises(PolicyError, match="lungo"):
        flow.propose("prj-30", "idea", "y" * 200_001)
    assert flow.state("prj-30").documents["idea"] == secondo.resource_hash


def test_rolled_back_toglie_l_ok_del_prodotto(flow):
    flow.create("prj-31", "Obiettivo")
    fino_a_human_approval(flow, "prj-31")
    ok(flow, "prj-31", "product", modello_finto("product"))
    flow.advance("prj-31", "released", evidence=("test@1",))
    assert flow.fail("prj-31", "la consegna rompe il sito").status.value == "rolled_back"
    stato = flow.state("prj-31")
    assert "product" not in stato.documents and "product" not in stato.approvals
    assert stato.approved(ApprovalGate.SPEC)
    for passo in (
        "planned",
        "approved",
        "queued",
        "running",
        "self_checked",
        "independent_review",
    ):
        flow.advance("prj-31", passo)
    flow.advance("prj-31", "integration_review", reviews=("revisione@2",))
    flow.advance("prj-31", "release_candidate")
    flow.advance("prj-31", "human_approval")
    with pytest.raises(PolicyError):
        flow.advance("prj-31", "released", evidence=("test@1",))


def test_documento_salvato_e_visibile_nella_linea_del_tempo(flow):
    flow.create("prj-32", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-32")
    flow.propose("prj-32", "idea", modello_finto("idea", 1))
    flow.propose("prj-32", "idea", modello_finto("idea", 2))
    porte = {g["gate"]: g for g in flow.timeline("prj-32")["gates"]}
    assert porte["idea"]["document"] == modello_finto("idea", 2)
    assert porte["spec"]["document"] == ""


def test_id_solo_ascii_come_la_rotta(flow):
    for cattivo in ("prjè", "prj-ü1", "progetto١"):
        with pytest.raises(PolicyError):
            flow.create(cattivo, "Obiettivo")
    assert flow.create("Prj_ok-1", "Obiettivo").id == "Prj_ok-1"


def test_approva_due_volte_in_italiano(flow):
    flow.create("prj-33", "Obiettivo")
    fino_a_risk_assessed(flow, "prj-33")
    voce = flow.propose("prj-33", "idea", modello_finto("idea"))
    flow.approve("prj-33", voce.id)
    with pytest.raises(PolicyError, match="gia'"):
        flow.approve("prj-33", voce.id)


def test_rotte_corpi_cattivi_400_in_italiano(flow):
    righe = []

    def note(outcome, detail, why):
        righe.append((outcome, detail, why))

    def controlla(risposta):
        corpo, stato = risposta
        assert stato == 400
        assert "Error" not in corpo["error"] and "codec" not in corpo["error"]
        assert righe[-1][0] in ("rifiutato", "negato")

    controlla(project_api.create(flow, [1], admin=True, note=note))
    controlla(
        project_api.create(
            flow, {"projectId": "prj-40", "objective": "a\ud800"}, admin=True, note=note
        )
    )
    controlla(project_api.create(flow, {"projectId": "prjè"}, admin=True, note=note))
    project_api.create(
        flow, {"projectId": "prj-40", "objective": "Obiettivo"}, admin=True, note=note
    )

    def agisci(azione, corpo):
        return project_api.act(flow, "prj-40", azione, corpo, admin=True, panel=True, note=note)

    controlla(agisci("advance", {"target": "boh"}))
    controlla(agisci("advance", [1]))
    controlla(agisci("advance", {"target": "clarified", "reason": "x\ud800"}))
    for stato_dopo in ("clarified", "scoped", "risk_assessed"):
        agisci("advance", {"target": stato_dopo})
    controlla(agisci("documents", {"gate": "idea", "text": "doc \ud800"}))
    controlla(agisci("approve", "niente"))
    proposta = agisci("documents", {"gate": "idea", "text": modello_finto("idea")})
    agisci("approve", {"itemId": proposta["itemId"]})
    controlla(agisci("approve", {"itemId": proposta["itemId"]}))
