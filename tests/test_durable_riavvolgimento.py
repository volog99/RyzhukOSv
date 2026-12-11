"""MZ0b, criterio 1c: riavvolgimento con evento `rewound`, passi invalidati e riga nel ledger."""

import json
import sqlite3
import tempfile
import unittest
import uuid
from dataclasses import replace
from pathlib import Path
from unittest import mock

from ryzhuk_os.contracts.common import ContractConflict
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
)
from ryzhuk_os.contracts.workflow import WorkflowTransition
from ryzhuk_os.durable import RIAVVOLGIMENTI, PolicyError, WorkflowEngine, replay
from ryzhuk_os.store import Store

SEGRETO = "Bearer abcdefghijklmnopqrstuvwxyz0123"


def ordine(stato="draft", **campi) -> WorkOrder:
    return WorkOrder(
        id=campi.pop("id", "wo-riavvolgi"),
        project_id="progetto-finto",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Engineer",
        objective="Riavvolgimento del motore",
        acceptance_criteria=("torna indietro senza perdere la storia",),
        required_evidence=("test@1",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        status=WorkOrderStatus(stato),
        **campi,
    )


def passo(order_id: str, target: str, **campi) -> WorkflowTransition:
    return WorkflowTransition(
        id="t-" + uuid.uuid4().hex,
        work_order_id=order_id,
        actor="Engineer",
        target_status=target,
        **campi,
    )


class RiavvolgimentoTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.engine = WorkflowEngine(
            self.store.workflow_store, self.store.contracts, ledger=self.store.ledger
        )

    def crea(self, stato="draft", **campi) -> WorkOrder:
        order = ordine(stato, **campi)
        self.store.contracts.save(order)
        return self.store.contracts.get("work-order", order.id)

    def avanza(self, order, *stati, **campi):
        for stato in stati:
            order = self.engine.apply(order, passo(order.id, stato, **campi))
        return order

    def sql(self, query, args=()):
        conn = sqlite3.connect(str(self.path))
        try:
            righe = conn.execute(query, args).fetchall()
            conn.commit()
            return righe
        finally:
            conn.close()

    def righe_ledger(self):
        return [
            r
            for r in self.store.ledger.read(limit=500)
            if r.get("action") == "workflow.riavvolgimento"
        ]

    def test_replay_dopo_riavvolgimento(self):
        casi = (
            ("spec-rifiutata", ("clarified", "scoped", "risk_assessed"), "scoped"),
            (
                "piano-rifiutato",
                ("clarified", "scoped", "risk_assessed", "planned"),
                "risk_assessed",
            ),
            (
                "cambio-decisione",
                (
                    "clarified",
                    "scoped",
                    "risk_assessed",
                    "planned",
                    "approved",
                    "queued",
                    "running",
                ),
                "planned",
            ),
        )
        for nome, cammino, verso in casi:
            with self.subTest(caso=nome):
                order = self.avanza(self.crea(id="wo-" + nome), *cammino)
                tornato = self.engine.riavvolgi(order, verso, "il capo cambia idea", "capo")
                self.assertEqual(tornato.status.value, verso)
                self.assertEqual(tornato.revision, order.revision + 1)
                self.assertEqual(replay(self.store.workflow_store, order.id, "draft"), verso)
                ultima = self.store.workflow_store.transitions(order.id)[-1]
                self.assertIn("rewound", ultima.evidence)
                self.assertIn("da:" + cammino[-1], ultima.evidence)
                self.assertEqual(
                    self.store.workflow_store.latest_checkpoint(order.id).status, verso
                )
                tipi = [e.event_type for e in self.store.workflow_store.events(order.id)]
                self.assertIn("ryzhukos.workflow.rewound.v1", tipi)
                # Dopo il riavvolgimento si riparte normalmente.
                avanti = {
                    "scoped": "risk_assessed",
                    "risk_assessed": "planned",
                    "planned": "approved",
                }[verso]
                campi = {"evidence": ("ok-capo",)} if nome == "cambio-decisione" else {}
                ripreso = self.avanza(tornato, avanti, **campi)
                self.assertEqual(replay(self.store.workflow_store, order.id, "draft"), avanti)
                self.assertEqual(ripreso.status.value, avanti)

    def test_replay_rifiuta_riavvolgimento_fuori_tabella(self):
        workflow = self.store.workflow_store
        with workflow.atomic_step():
            for stato in ("clarified", "scoped", "risk_assessed"):
                workflow._insert_transition(passo("wo-registro", stato))
            workflow._insert_transition(
                passo("wo-registro", "draft", evidence=("rewound", "da:risk_assessed"))
            )
        with self.assertRaises(PolicyError):
            replay(workflow, "wo-registro", "draft")

    def test_riavvolgimento_fuori_tabella_rifiutato(self):
        order = self.avanza(self.crea(id="wo-fuori"), "clarified", "scoped", "risk_assessed")
        for verso in ("altrove", "planned", "running", "draft", "risk_assessed", ""):
            with self.subTest(verso=verso):
                with self.assertRaises(PolicyError):
                    self.engine.riavvolgi(order, verso, "motivo", "capo")
        for stato in ("human_approval", "released", "verified", "closed"):
            with self.subTest(da=stato):
                self.assertEqual(RIAVVOLGIMENTI.get(stato, frozenset()), frozenset())
                tardi = self.crea(stato, id="wo-tardi-" + stato)
                with self.assertRaises(PolicyError):
                    self.engine.riavvolgi(tardi, "scoped", "motivo", "capo")
        mai = self.crea("risk_assessed", id="wo-mai-visto")
        with self.assertRaises(PolicyError):
            self.engine.riavvolgi(mai, "scoped", "passo mai eseguito", "capo")
        self.assertEqual(
            self.store.contracts.get("work-order", order.id).status.value, "risk_assessed"
        )
        self.assertEqual(self.righe_ledger(), [])

    def test_riavvolgimento_senza_ledger_rifiutato(self):
        engine = WorkflowEngine(self.store.workflow_store, self.store.contracts)
        order = self.avanza(self.crea(id="wo-senza-ledger"), "clarified", "scoped", "risk_assessed")
        with self.assertRaises(PolicyError):
            engine.riavvolgi(order, "scoped", "motivo", "capo")

    def test_riavvolgimento_con_revisione_vecchia(self):
        order = self.avanza(self.crea(id="wo-vecchio"), "clarified", "scoped", "risk_assessed")
        with self.assertRaises(ContractConflict):
            self.engine.riavvolgi(
                replace(order, revision=order.revision - 1), "scoped", "motivo", "capo"
            )

    def test_marcatore_rewound_rifiutato_in_apply(self):
        order = self.avanza(self.crea(id="wo-marcatore"), "clarified", "scoped")
        with self.assertRaises(PolicyError):
            self.engine.apply(order, passo(order.id, "risk_assessed", evidence=("rewound",)))

    def test_riavvolgimento_invalida_e_registra(self):
        order = self.avanza(
            self.crea(id="wo-invalida"), "clarified", "scoped", "risk_assessed", "planned"
        )
        self.sql(
            "INSERT INTO stage_runs (id, project_run_id, work_order_id, passo, stato, created_at, updated_at)"
            " VALUES (?, '', ?, ?, 'attivo', '', '')",
            ("sr-1", order.id, "risk_assessed"),
        )
        self.sql(
            "INSERT INTO stage_runs (id, project_run_id, work_order_id, passo, stato, created_at, updated_at)"
            " VALUES (?, '', ?, ?, 'attivo', '', '')",
            ("sr-2", order.id, "clarified"),
        )
        prima = {c.status: c.id for c in self.store.workflow_store.checkpoints(order.id)}
        tornato = self.engine.riavvolgi(order, "scoped", "spec rifiutata " + SEGRETO, "capo")
        self.assertEqual(tornato.status, WorkOrderStatus.SCOPED)
        invalidati = self.store.workflow_store.invalidated_checkpoints(order.id)
        self.assertEqual(invalidati, {prima["risk_assessed"], prima["planned"]})
        stati = dict(self.sql("SELECT id, stato FROM stage_runs ORDER BY id"))
        self.assertEqual(stati, {"sr-1": "invalidato", "sr-2": "attivo"})
        righe = self.righe_ledger()
        self.assertEqual(len(righe), 1)
        dettaglio = json.loads(righe[0]["detail"])
        self.assertEqual(dettaglio["ordine"], order.id)
        self.assertEqual(dettaglio["da"], "planned")
        self.assertEqual(dettaglio["a"], "scoped")
        self.assertEqual(sorted(dettaglio["invalidati"]), ["planned", "risk_assessed"])
        self.assertTrue(self.store.ledger.verify()["ok"])
        # Il motivo resta leggibile, il segreto no: ne' nel ledger ne' nel registro.
        testo_ledger = (self.path.parent / "registro.log").read_text(encoding="utf-8")
        self.assertNotIn(SEGRETO, testo_ledger)
        self.assertIn("spec rifiutata", testo_ledger)
        ultima = self.store.workflow_store.transitions(order.id)[-1]
        self.assertNotIn(SEGRETO, ultima.reason)
        eventi = json.dumps([e.to_dict() for e in self.store.workflow_store.events(order.id)])
        self.assertNotIn(SEGRETO, eventi)

    def test_cambio_decisione_compensa_le_figlie_e_chiede_ok(self):
        order = self.avanza(
            self.crea(id="wo-padre"),
            "clarified",
            "scoped",
            "risk_assessed",
            "planned",
            "approved",
            "queued",
            "running",
        )
        in_corso = self.crea("running", id="wo-figlia-1", parent_id=order.id)
        in_coda = self.crea("queued", id="wo-figlia-2", parent_id=order.id)
        chiusa = self.crea("closed", id="wo-figlia-3", parent_id=order.id)
        estranea = self.crea("running", id="wo-estranea")
        tornato = self.engine.riavvolgi(order, "planned", "cambio di decisione", "capo")
        stato = lambda oid: self.store.contracts.get("work-order", oid).status.value  # noqa: E731
        self.assertEqual(stato(in_corso.id), "compensating")
        self.assertEqual(stato(in_coda.id), "cancelled")
        self.assertEqual(stato(chiusa.id), "closed")
        self.assertEqual(stato(estranea.id), "running")
        self.assertIn(
            "ok-capo-richiesto", self.store.workflow_store.transitions(order.id)[-1].evidence
        )
        with self.assertRaises(PolicyError):
            self.engine.apply(tornato, passo(order.id, "approved"))
        approvato = self.engine.apply(tornato, passo(order.id, "approved", evidence=("ok-capo",)))
        self.assertEqual(approvato.status, WorkOrderStatus.APPROVED)
        # L'ok vale una volta: le mosse successive non lo chiedono piu'.
        self.assertEqual(self.avanza(approvato, "queued").status, WorkOrderStatus.QUEUED)

    def test_cambio_decisione_si_puo_annullare_senza_ok(self):
        order = self.avanza(
            self.crea(id="wo-annulla"),
            "clarified",
            "scoped",
            "risk_assessed",
            "planned",
            "approved",
        )
        tornato = self.engine.riavvolgi(order, "planned", "cambio di decisione", "capo")
        annullato = self.engine.apply(tornato, passo(order.id, "cancelled", reason="basta"))
        self.assertEqual(annullato.status, WorkOrderStatus.CANCELLED)

    def test_giri_di_revisione_invalidati_non_contano(self):
        order = self.crea("draft", id="wo-giri")
        order = self.avanza(
            order,
            "clarified",
            "scoped",
            "risk_assessed",
            "planned",
            "approved",
            "queued",
            "running",
        )
        for _ in range(2):
            order = self.avanza(order, "self_checked", "independent_review", "running")
        order = self.engine.riavvolgi(order, "planned", "si rifa il piano", "capo")
        order = self.avanza(order, "approved", evidence=("ok-capo",))
        order = self.avanza(order, "queued", "running", "self_checked", "independent_review")
        rifatto = self.engine.apply(order, passo(order.id, "running"))
        self.assertEqual(rifatto.status, WorkOrderStatus.RUNNING)

    def lavoro_avviato(self, oid):
        return self.avanza(
            self.crea(id=oid),
            "clarified",
            "scoped",
            "risk_assessed",
            "planned",
            "approved",
            "queued",
            "running",
        )

    def stato(self, oid):
        return self.store.contracts.get("work-order", oid).status.value

    def test_secondo_riavvolgimento_non_aggira_l_ok(self):
        order = self.lavoro_avviato("wo-aggira")
        tornato = self.engine.riavvolgi(order, "planned", "cambio di decisione", "capo")
        # Da planned il lavoro non e' avviato: il secondo riavvolgimento non chiede
        # l'ok, ma la richiesta del primo resta pendente.
        tornato = self.engine.riavvolgi(tornato, "scoped", "si rifa la spec", "capo")
        with self.assertRaises(PolicyError):
            self.engine.apply(tornato, passo(order.id, "risk_assessed"))
        ok = self.engine.apply(tornato, passo(order.id, "risk_assessed", evidence=("ok-capo",)))
        self.assertEqual(self.avanza(ok, "planned").status, WorkOrderStatus.PLANNED)

    def test_ferma_figlie_idempotente_e_ritentativi_falliti(self):
        order = self.lavoro_avviato("wo-padre-2")
        riprova = self.crea("retry_scheduled", id="wo-figlia-riprova", parent_id=order.id)
        in_corso = self.crea("running", id="wo-figlia-corso", parent_id=order.id)
        attesa = self.crea("waiting_dependency", id="wo-figlia-dipende", parent_id=order.id)
        tornato = self.engine.riavvolgi(order, "planned", "cambio di decisione", "capo")
        self.assertEqual(self.stato(riprova.id), "failed")
        self.assertEqual(self.stato(in_corso.id), "compensating")
        revisioni = {
            oid: self.store.contracts.get("work-order", oid).revision
            for oid in (riprova.id, in_corso.id, attesa.id)
        }
        # Ripresa dopo un arresto: la stessa chiamata non tocca le figlie gia' ferme
        # e ferma quelle rimaste indietro.
        rimasta = self.crea("running", id="wo-figlia-rimasta", parent_id=order.id)
        self.engine.ferma_figlie(tornato, "capo", "ripresa")
        self.engine.ferma_figlie(tornato, "capo", "ripresa")
        for oid, revisione in revisioni.items():
            self.assertEqual(self.store.contracts.get("work-order", oid).revision, revisione)
        self.assertEqual(self.stato(rimasta.id), "compensating")
        # Un padre mai riavvolto con un cambio di decisione non ferma niente.
        altro = self.lavoro_avviato("wo-padre-3")
        with self.assertRaises(PolicyError):
            self.engine.ferma_figlie(altro, "capo", "nessun riavvolgimento")
        senza_ledger = WorkflowEngine(self.store.workflow_store, self.store.contracts)
        with self.assertRaises(PolicyError):
            senza_ledger.ferma_figlie(tornato, "capo", "ripresa")

    def test_figlia_non_fermata_con_ledger_rotto(self):
        order = self.lavoro_avviato("wo-padre-4")
        rotta = self.crea("running", id="wo-figlia-a", parent_id=order.id)
        sana = self.crea("running", id="wo-figlia-b", parent_id=order.id)
        vero_write = self.store.ledger.write
        vero_apply = self.engine.apply

        def scrivi(action, *args, **kwargs):
            if action == "workflow.figlia_non_fermata":
                raise OSError("disco pieno")
            return vero_write(action, *args, **kwargs)

        def applica(target, step, **kwargs):
            if target.id == rotta.id:
                raise PolicyError("figlia bloccata")
            return vero_apply(target, step, **kwargs)

        with mock.patch.object(self.store.ledger, "write", side_effect=scrivi):
            with mock.patch.object(self.engine, "apply", side_effect=applica):
                tornato = self.engine.riavvolgi(order, "planned", "cambio di decisione", "capo")
        self.assertEqual(tornato.status, WorkOrderStatus.PLANNED)
        self.assertEqual(self.stato(rotta.id), "running")
        self.assertEqual(self.stato(sana.id), "compensating")

    def test_ledger_corto_anche_con_attore_lungo(self):
        order = self.lavoro_avviato("wo-lungo")
        self.engine.riavvolgi(order, "scoped", "x" * 5000, "a" * 5000 + SEGRETO)
        riga = self.righe_ledger()[0]
        self.assertLess(len(riga["detail"]), 600)
        self.assertLessEqual(len(riga["why"]), 300)
        self.assertNotIn(SEGRETO, json.dumps(riga))

    def test_rifacimento_non_riusa_l_esecuzione_vecchia(self):
        ws = self.store.workflow_store
        order = self.lavoro_avviato("wo-rifai")
        primo, nuovo = ws.begin_work_execution(order.id)
        self.assertTrue(nuovo)
        self.assertFalse(ws.begin_work_execution(order.id)[1])
        # Giro di revisione: il rifacimento parte con un'esecuzione nuova.
        order = self.avanza(order, "self_checked", "independent_review", "running")
        secondo, nuovo = ws.begin_work_execution(order.id)
        self.assertTrue(nuovo)
        self.assertNotEqual(secondo.id, primo.id)
        # Riavvolgimento: anche le esecuzioni invalidate non si riusano.
        order = self.engine.riavvolgi(order, "planned", "cambio di decisione", "capo")
        order = self.avanza(order, "approved", evidence=("ok-capo",))
        self.assertIsNone(ws.current_work_execution(order.id))
        order = self.avanza(order, "queued", "running")
        terzo, nuovo = ws.begin_work_execution(order.id)
        self.assertTrue(nuovo)
        self.assertNotIn(terzo.id, {primo.id, secondo.id})


if __name__ == "__main__":
    unittest.main()
