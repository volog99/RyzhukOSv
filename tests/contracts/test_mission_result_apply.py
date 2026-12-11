"""MZ0b, criterio 1b: `update_from_mission_result` passa dal motore e salva `return_to`."""

import tempfile
import unittest
import uuid
from dataclasses import replace
from pathlib import Path

from ryzhuk_os.contracts.work_order import WorkOrderStatus
from ryzhuk_os.contracts.workflow import WorkflowTransition
from ryzhuk_os.durable import (
    MARCA_ESITO_MISSIONE,
    MARCA_PROVENIENZA_MISSIONE,
    PolicyError,
    WorkflowEngine,
    replay,
)
from ryzhuk_os.mission import Limits
from ryzhuk_os.mission_contracts import update_from_mission_result, work_order_for_mission
from ryzhuk_os.store import Store


def passo(order_id: str, target: str, **campi) -> WorkflowTransition:
    return WorkflowTransition(
        id="t-" + uuid.uuid4().hex,
        work_order_id=order_id,
        actor="Engineer",
        target_status=target,
        **campi,
    )


class MissionResultApplyTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
        self.addCleanup(self.store.close)

    def crea(self, mission_id):
        order = work_order_for_mission(
            mission_id, {"id": "capo-finto"}, "Obiettivo finto", Limits()
        )
        self.store.contracts.save(order)
        return self.store.contracts.get("work-order", order.id)

    def test_mission_result_passa_da_apply(self):
        order = self.crea("missione-attesa")
        revisione = update_from_mission_result(
            self.store.contracts, order.id, {"waiting": True, "why": "domanda al capo"}
        )
        salvato = self.store.contracts.get("work-order", order.id)
        self.assertEqual(revisione, salvato.revision)
        self.assertEqual(salvato.status, WorkOrderStatus.WAITING_INPUT)
        self.assertEqual(salvato.return_to, "draft")
        self.assertIn("domanda al capo", salvato.reviews)
        workflow = self.store.contracts.workflow_store()
        self.assertIs(workflow, self.store.contracts.workflow_store())
        passi = workflow.transitions(order.id)
        self.assertEqual([p.target_status for p in passi], ["waiting_input"])
        self.assertEqual(workflow.latest_checkpoint(order.id).status, "waiting_input")
        engine = WorkflowEngine(workflow, self.store.contracts)
        with self.assertRaises(PolicyError):
            engine.apply(salvato, passo(order.id, "running"))
        with self.assertRaises(PolicyError):
            engine.apply(salvato, passo(order.id, "clarified"))
        ripreso = engine.apply(salvato, passo(order.id, "draft"))
        self.assertEqual(ripreso.status, WorkOrderStatus.DRAFT)
        self.assertEqual(ripreso.return_to, "")

    def test_ramo_chiuso_svuota_la_provenienza(self):
        order = self.crea("missione-chiusa")
        update_from_mission_result(self.store.contracts, order.id, {"waiting": True})
        update_from_mission_result(self.store.contracts, order.id, {"why": "finita"})
        salvato = self.store.contracts.get("work-order", order.id)
        self.assertEqual(salvato.status, WorkOrderStatus.CLOSED)
        self.assertEqual(salvato.return_to, "")
        self.assertIn("finita", salvato.reviews)
        # Niente salvataggio diretto: ritorno guardato a draft, poi l'esito marcato.
        workflow = self.store.contracts.workflow_store()
        passi = workflow.transitions(order.id)
        self.assertEqual([p.target_status for p in passi], ["waiting_input", "draft", "closed"])
        self.assertIn(MARCA_ESITO_MISSIONE, passi[-1].evidence)
        self.assertEqual(replay(workflow, order.id, "draft"), "closed")
        self.assertEqual(workflow.latest_checkpoint(order.id).status, "closed")

    def test_errore_da_bozza_scritto_come_esito_marcato(self):
        order = self.crea("missione-fallita")
        update_from_mission_result(self.store.contracts, order.id, {}, error="servizio giu'")
        salvato = self.store.contracts.get("work-order", order.id)
        self.assertEqual(salvato.status, WorkOrderStatus.FAILED)
        workflow = self.store.contracts.workflow_store()
        passi = workflow.transitions(order.id)
        self.assertEqual([p.target_status for p in passi], ["failed"])
        self.assertIn(MARCA_ESITO_MISSIONE, passi[0].evidence)
        self.assertEqual(replay(workflow, order.id, "draft"), "failed")
        # Il marcatore vale solo da draft: un replay da un altro stato lo rifiuta.
        with self.assertRaises(PolicyError):
            replay(workflow, order.id, "clarified")

    def test_marcatore_esito_rifiutato_in_apply(self):
        order = self.crea("missione-marcata")
        engine = WorkflowEngine(self.store.contracts.workflow_store(), self.store.contracts)
        with self.assertRaises(PolicyError):
            engine.apply(
                order,
                passo(order.id, "cancelled", reason="x", evidence=(MARCA_ESITO_MISSIONE,)),
            )
        with self.assertRaises(PolicyError):
            engine.esito_missione(
                engine.apply(order, passo(order.id, "clarified")), "closed", "fatto"
            )

    def test_altri_casi_rifiutati_senza_salvataggio(self):
        order = self.crea("missione-avanti")
        engine = WorkflowEngine(self.store.contracts.workflow_store(), self.store.contracts)
        avanti = engine.apply(order, passo(order.id, "clarified"))
        for risultato, errore in (({"why": "finita"}, ""), ({}, "rotta")):
            with self.subTest(errore=errore):
                with self.assertRaises(PolicyError):
                    update_from_mission_result(
                        self.store.contracts, order.id, risultato, error=errore
                    )
                salvato = self.store.contracts.get("work-order", order.id)
                self.assertEqual(salvato.status, WorkOrderStatus.CLARIFIED)
                self.assertEqual(salvato.revision, avanti.revision)

    def vecchia_in_attesa(self, mission_id, **campi):
        """Dato scritto prima di MZ0b: waiting_input senza `return_to` ne' transizioni."""
        order = self.crea(mission_id)
        vecchio = replace(order, status=WorkOrderStatus.WAITING_INPUT, return_to="", **campi)
        self.store.contracts.save(vecchio, expected_revision=order.revision)
        return self.store.contracts.get("work-order", order.id)

    def test_missione_vecchia_in_attesa_si_chiude(self):
        for nome, risultato, errore, atteso in (
            ("missione-vecchia-chiusa", {"why": "finita"}, "", WorkOrderStatus.CLOSED),
            ("missione-vecchia-rotta", {}, "rotta", WorkOrderStatus.FAILED),
        ):
            with self.subTest(nome=nome):
                order = self.vecchia_in_attesa(nome)
                update_from_mission_result(
                    self.store.contracts, order.id, risultato, error=errore
                )
                salvato = self.store.contracts.get("work-order", order.id)
                self.assertEqual(salvato.status, atteso)
                self.assertEqual(salvato.return_to, "")
                workflow = self.store.contracts.workflow_store()
                passi = workflow.transitions(order.id)
                self.assertEqual([p.target_status for p in passi], ["draft", atteso.value])
                self.assertIn(MARCA_PROVENIENZA_MISSIONE, passi[0].evidence)
                self.assertEqual(replay(workflow, order.id, "waiting_input"), atteso.value)

    def test_provenienza_missione_solo_per_missioni_senza_return_to(self):
        workflow = self.store.contracts.workflow_store()
        engine = WorkflowEngine(workflow, self.store.contracts)
        senza_missione = self.vecchia_in_attesa("ordine-non-missione", inputs={})
        con_provenienza = self.crea("missione-con-provenienza")
        con_provenienza = engine.apply(con_provenienza, passo(con_provenienza.id, "clarified"))
        con_provenienza = engine.apply(
            con_provenienza, passo(con_provenienza.id, "waiting_input")
        )
        for order in (senza_missione, con_provenienza):
            with self.subTest(ordine=order.id):
                with self.assertRaises(PolicyError):
                    engine.apply(
                        order,
                        passo(order.id, "draft", evidence=(MARCA_PROVENIENZA_MISSIONE,)),
                    )
                salvato = self.store.contracts.get("work-order", order.id)
                self.assertEqual(salvato.revision, order.revision)
        # Senza il marcatore il replay di un dato vecchio non indovina la provenienza.
        self.assertEqual(replay(workflow, senza_missione.id, "waiting_input"), "waiting_input")

    def test_esito_solo_per_ordini_di_missione(self):
        order = self.crea("ordine-generico")
        generico = replace(order, inputs={})
        self.store.contracts.save(generico, expected_revision=order.revision)
        generico = self.store.contracts.get("work-order", order.id)
        engine = WorkflowEngine(self.store.contracts.workflow_store(), self.store.contracts)
        with self.assertRaises(PolicyError):
            engine.esito_missione(generico, "closed", "fatto")
        with self.assertRaises(PolicyError):
            update_from_mission_result(self.store.contracts, order.id, {"why": "fatto"})
        salvato = self.store.contracts.get("work-order", order.id)
        self.assertEqual(salvato.status, WorkOrderStatus.DRAFT)
        self.assertEqual(salvato.revision, generico.revision)

    def test_motivo_redatto_prima_di_transizioni(self):
        segreto = "Bearer abcdefghijklmnop123456"
        attesa = self.crea("missione-segreta-attesa")
        update_from_mission_result(
            self.store.contracts, attesa.id, {"waiting": True, "why": "chiedi " + segreto}
        )
        fallita = self.crea("missione-segreta-fallita")
        update_from_mission_result(self.store.contracts, fallita.id, {}, error="giu' " + segreto)
        workflow = self.store.contracts.workflow_store()
        for order in (attesa, fallita):
            with self.subTest(ordine=order.id):
                salvato = self.store.contracts.get("work-order", order.id)
                testi = [p.reason for p in workflow.transitions(order.id)]
                testi += list(salvato.reviews)
                testi.append(str(workflow.latest_checkpoint(order.id).payload))
                for testo in testi:
                    self.assertNotIn("abcdefghijklmnop123456", testo)
                self.assertTrue(any("RIMOSSO" in t for t in testi))

    def test_risultato_vuoto_e_ordine_assente(self):
        order = self.crea("missione-vuota")
        update_from_mission_result(self.store.contracts, order.id, {})
        self.assertEqual(
            self.store.contracts.get("work-order", order.id).status, WorkOrderStatus.CLOSED
        )
        with self.assertRaises(LookupError):
            update_from_mission_result(self.store.contracts, "assente", {"waiting": True})


if __name__ == "__main__":
    unittest.main()
