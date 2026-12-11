"""MZ0b, criterio 1b: `update_from_mission_result` passa dal motore e salva `return_to`."""

import tempfile
import unittest
import uuid
from pathlib import Path

from ryzhuk_os.contracts.work_order import WorkOrderStatus
from ryzhuk_os.contracts.workflow import WorkflowTransition
from ryzhuk_os.durable import PolicyError, WorkflowEngine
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
        return order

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
