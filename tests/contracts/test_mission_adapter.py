import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from ryzhuk_os.contracts.work_order import WorkOrderStatus
from ryzhuk_os.mission import Limits, start
from ryzhuk_os.mission_contracts import (
    update_from_mission_result,
    work_order_for_mission,
)
from ryzhuk_os.store import Store


class TestMissionAdapter(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
        self.addCleanup(self.store.close)

    def test_mission_becomes_a_draft_work_order_without_secrets(self):
        order = work_order_for_mission(
            "mission-1",
            {"id": "boss-1", "name": "Capo"},
            "Analizza il progetto",
            Limits(max_rounds=3),
        )
        self.assertEqual(order.id, "mission-1")
        self.assertEqual(order.status, WorkOrderStatus.DRAFT)
        self.assertNotIn("credential", str(order.to_dict()).lower())

    def test_waiting_result_maps_to_waiting_input(self):
        order = work_order_for_mission(
            "mission-2",
            {"id": "boss-1", "name": "Capo"},
            "Raccogli dati",
            Limits(),
        )
        self.store.contracts.save(order)
        revision = update_from_mission_result(
            self.store.contracts,
            order.id,
            {"missionId": "mission-2", "why": "in attesa", "waiting": "chiave"},
        )
        restored = self.store.contracts.get("work-order", order.id)
        self.assertEqual(revision, 2)
        self.assertEqual(restored.status, WorkOrderStatus.WAITING_INPUT)

    def test_error_maps_to_failed_without_hiding_reason(self):
        order = work_order_for_mission(
            "mission-3",
            {"id": "boss-1", "name": "Capo"},
            "Esegui",
            Limits(),
        )
        self.store.contracts.save(order)
        update_from_mission_result(
            self.store.contracts,
            order.id,
            {},
            error="provider unavailable",
        )
        restored = self.store.contracts.get("work-order", order.id)
        self.assertEqual(restored.status, WorkOrderStatus.FAILED)
        self.assertIn("provider unavailable", restored.reviews)

    def test_start_bridges_mission_to_work_order(self):
        boss = {"id": "boss-1", "name": "Capo", "role": "dirige"}
        with mock.patch.object(threading.Thread, "start"):
            started = start(
                self.store, None, lambda _event: None, boss, "Obiettivo", Limits()
            )
        self.assertIn("missionId", started)
        self.assertIn("thread", started)
        self.assertIn("limits", started)
        self.assertIn("workOrderId", started)
        order = self.store.contracts.get("work-order", started["workOrderId"])
        self.assertIsNotNone(order)
        self.assertEqual(order.status, WorkOrderStatus.DRAFT)
