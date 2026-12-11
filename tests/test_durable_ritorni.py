"""MZ0b, criterio 1b: ritorni di `fasi.json` (domanda al capo, revisione con difetti)."""

import json
import tempfile
import unittest
import uuid
from dataclasses import replace
from pathlib import Path

from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
)
from ryzhuk_os.contracts.workflow import WorkflowTransition
from ryzhuk_os.durable import (
    GIRI_REVISIONE_MAX,
    TRANSITIONS,
    PolicyError,
    WorkflowEngine,
    can_transition,
    replay,
)
from ryzhuk_os.motore.dati import soglie_predefinite
from ryzhuk_os.store import Store

RADICE = Path(__file__).resolve().parents[1]


def ordine(stato="draft", **campi) -> WorkOrder:
    return WorkOrder(
        id=campi.pop("id", "wo-ritorni"),
        project_id="progetto-finto",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Engineer",
        objective="Ritorni del motore",
        acceptance_criteria=("ritorna dove era",),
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


def ritorni():
    dati = json.loads((RADICE / "schemas" / "motore" / "fasi.json").read_text(encoding="utf-8"))
    return dati["ritorni"]


class RitorniTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
        self.addCleanup(self.store.close)
        self.engine = WorkflowEngine(self.store.workflow_store)

    def avanza(self, order, *stati):
        for stato in stati:
            order = self.engine.apply(order, passo(order.id, stato))
        return order

    def test_ritorno_domanda(self):
        domande = [r for r in ritorni() if r["nome"] == "domanda"]
        self.assertEqual(len(domande), 7)
        for i, ritorno in enumerate(domande):
            with self.subTest(da=ritorno["da"]):
                self.assertTrue(can_transition(ritorno["da"], "waiting_input"))
                self.assertTrue(can_transition("waiting_input", ritorno["ripresa"]))
                order = ordine(ritorno["da"], id="wo-domanda-%d" % i)
                fermo = self.engine.apply(order, passo(order.id, "waiting_input"))
                self.assertEqual(fermo.status, WorkOrderStatus.WAITING_INPUT)
                self.assertEqual(fermo.return_to, ritorno["da"])
                ripreso = self.engine.apply(fermo, passo(order.id, ritorno["ripresa"]))
                self.assertEqual(ripreso.status.value, ritorno["ripresa"])
                self.assertEqual(ripreso.return_to, "")
                self.assertEqual(
                    replay(self.store.workflow_store, order.id, ritorno["da"]), ritorno["ripresa"]
                )

    def test_pausa_da_risk_assessed_non_va_a_running(self):
        order = ordine("risk_assessed")
        fermo = self.engine.apply(order, passo(order.id, "waiting_input"))
        for altro in ("running", "planned", "clarified", "scoped", "draft"):
            with self.subTest(verso=altro):
                with self.assertRaises(PolicyError):
                    self.engine.apply(fermo, passo(order.id, altro))
        annullato = self.engine.apply(fermo, passo(order.id, "cancelled", reason="il capo ferma"))
        self.assertEqual(annullato.status, WorkOrderStatus.CANCELLED)

    def test_replay_rifiuta_uscita_diversa_dalla_provenienza(self):
        workflow = self.store.workflow_store
        order = ordine("risk_assessed", id="wo-registro-rotto")
        with workflow.atomic_step():
            workflow._insert_transition(passo(order.id, "waiting_input"))
            workflow._insert_transition(passo(order.id, "running"))
        with self.assertRaises(PolicyError):
            replay(workflow, order.id, "risk_assessed")

    def test_dati_vecchi_senza_provenienza(self):
        vecchio = ordine("waiting_input", id="wo-vecchio")
        self.assertEqual(vecchio.return_to, "")
        ripreso = self.engine.apply(vecchio, passo(vecchio.id, "clarified"))
        self.assertEqual(ripreso.status, WorkOrderStatus.CLARIFIED)
        altro = ordine("waiting_input", id="wo-vecchio-2")
        with self.assertRaises(PolicyError):
            self.engine.apply(altro, passo(altro.id, "running"))

    def test_ritorno_revisione_giri(self):
        revisione = [r for r in ritorni() if r["nome"] == "revisione_con_difetti"][0]
        self.assertTrue(can_transition(revisione["da"], revisione["a"]))
        self.assertIn("running", TRANSITIONS["independent_review"])
        tetto = soglie_predefinite()[revisione["tetto"]]
        self.assertEqual(GIRI_REVISIONE_MAX, tetto)
        order = ordine("running")
        for _ in range(tetto):
            order = self.avanza(order, "self_checked", "independent_review", "running")
        order = self.avanza(order, "self_checked", "independent_review")
        with self.assertRaises(PolicyError):
            self.engine.apply(order, passo(order.id, "running"))
        # Oltre il tetto decide il capo: la revisione puo' solo fallire o andare avanti.
        avanti = self.engine.apply(order, passo(order.id, "integration_review"))
        self.assertEqual(avanti.status, WorkOrderStatus.INTEGRATION_REVIEW)

    def test_tetto_dei_giri_configurabile(self):
        engine = WorkflowEngine(self.store.workflow_store, giri_revisione_max=0)
        order = ordine("independent_review", id="wo-tetto-zero")
        with self.assertRaises(PolicyError):
            engine.apply(order, passo(order.id, "running"))

    def test_provenienza_nel_contratto(self):
        order = ordine("running")
        fermo = self.engine.apply(order, passo(order.id, "waiting_input"))
        ricaricato = WorkOrder.from_dict(fermo.to_dict())
        self.assertEqual(ricaricato.return_to, "running")
        self.assertEqual(self.engine.restore(order.id).return_to, "running")
        self.assertEqual(replace(fermo, return_to="").to_dict()["returnTo"], "")


if __name__ == "__main__":
    unittest.main()
