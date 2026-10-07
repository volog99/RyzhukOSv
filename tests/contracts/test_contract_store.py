import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from ryzhuk_os.contracts.common import ContractConflict
from ryzhuk_os.contracts.handoff import Handoff, HandoffStatus
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
)
from ryzhuk_os.store import Store


def new_order() -> WorkOrder:
    return WorkOrder(
        id="wo-store-1",
        project_id="project-1",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Engineer",
        objective="Persist contract",
        acceptance_criteria=("loads",),
        required_evidence=("test",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
    )


class TestContractStore(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)

    def test_save_get_and_list_round_trip(self):
        revision = self.store.contracts.save(new_order())
        self.assertEqual(revision, 1)
        restored = self.store.contracts.get("work-order", "wo-store-1")
        self.assertEqual(restored.revision, 1)
        self.assertEqual(
            [
                item.id
                for item in self.store.contracts.list(
                    "work-order", project_id="project-1"
                )
            ],
            ["wo-store-1"],
        )

    def test_stale_revision_cannot_overwrite(self):
        self.store.contracts.save(new_order())
        current = self.store.contracts.get("work-order", "wo-store-1")
        changed = replace(current, objective="new objective")
        self.assertEqual(self.store.contracts.save(changed, expected_revision=1), 2)
        with self.assertRaises(ContractConflict):
            self.store.contracts.save(changed, expected_revision=1)

    def test_old_database_is_extended_without_losing_messages(self):
        self.store.add_message("agent:1", "user", "Io", "resta")
        self.store.close()
        old = sqlite3.connect(self.path)
        old.execute("DROP TABLE contract_records")
        old.execute("DROP TABLE domain_events")
        old.commit()
        old.close()
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        reopened.contracts.save(new_order())
        self.assertEqual(reopened.messages("agent:1")[0]["text"], "resta")

    def test_save_emits_a_domain_event(self):
        self.store.contracts.save(new_order())
        emitted = self.store.contracts.events()
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0].event_type, "ryzhukos.work-order.saved.v1")
        self.assertEqual(emitted[0].correlation_id, "wo-store-1")

    def test_a_handoff_is_persisted_and_emits_its_event(self):
        handoff = Handoff(
            id="handoff-store-1",
            project_id="project-1",
            work_order_id="wo-store-1",
            correlation_id="corr-store-1",
            from_office=Office.DESIGN,
            to_office=Office.WEB,
            from_role="Product Designer",
            to_role="Frontend/UI Engineer",
            deliverable="specifiche di interfaccia",
            acceptance="ogni stato documentato",
            evidence=("design-spec@1",),
        )
        self.assertEqual(self.store.contracts.save(handoff), 1)
        restored = self.store.contracts.get("handoff", "handoff-store-1")
        self.assertEqual(restored.correlation_id, "corr-store-1")
        self.assertEqual(restored.to_office, Office.WEB)
        self.assertEqual(restored.evidence, ("design-spec@1",))
        self.assertEqual(restored.status, HandoffStatus.PROPOSED)
        self.assertEqual(
            [
                item.id
                for item in self.store.contracts.list("handoff", project_id="project-1")
            ],
            ["handoff-store-1"],
        )
        emitted = self.store.contracts.events(correlation_id="corr-store-1")
        self.assertEqual(
            [event.event_type for event in emitted], ["ryzhukos.handoff.saved.v1"]
        )
