import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from ryzhuk_os.contracts import EventEnvelope
from ryzhuk_os.contracts.artifacts import Artifact
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
)
from ryzhuk_os.control_center import ControlCenter
from ryzhuk_os.store import Store


def new_order(order_id="wo-1", status=WorkOrderStatus.RUNNING, correlation="corr-1"):
    return WorkOrder(
        id=order_id,
        project_id="project-1",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Frontend/UI Engineer",
        objective="Publish",
        acceptance_criteria=("live",),
        required_evidence=("report",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        status=status,
        correlation_id=correlation,
    )


def new_artifact(
    artifact_id="art-1", model_id="claude-sonnet-5", provider="Anthropic", cost="0.37"
):
    return Artifact(
        id=artifact_id,
        project_id="project-1",
        work_order_id="wo-1",
        kind="code",
        uri="file:///x",
        sha256="a" * 64,
        version="1",
        author_role="Frontend/UI Engineer",
        model_provider=provider,
        model_name="Claude Sonnet 5",
        model_id=model_id,
        model_snapshot=model_id,
        environment={"costUsd": cost},
    )


class _FakeRepository:
    def __init__(self):
        self._by_type = {}
        self._events = []

    def save(self, contract):
        self._by_type.setdefault(contract.CONTRACT_TYPE, {})[contract.id] = contract
        return 1

    def list(self, contract_type, project_id=""):
        items = list(self._by_type.get(contract_type, {}).values())
        if project_id:
            items = [
                item for item in items if getattr(item, "project_id", "") == project_id
            ]
        return items

    def events(self):
        return list(self._events)

    def add_event(self, event):
        self._events.append(event)


class TestControlCenter(unittest.TestCase):
    def setUp(self):
        self.repo = _FakeRepository()
        self.center = ControlCenter(self.repo)

    def test_health_counts_failures_blocked_and_missions(self):
        self.repo.save(new_order("wo-1", WorkOrderStatus.RUNNING))
        self.repo.save(new_order("wo-2", WorkOrderStatus.FAILED, "corr-2"))
        self.repo.save(new_order("wo-3", WorkOrderStatus.WAITING_DEPENDENCY, "corr-1"))
        report = self.center.health()
        self.assertEqual(report.failures, 1)
        self.assertEqual(report.blocked, 1)
        self.assertEqual(report.missions, 2)
        self.assertEqual(report.open_work_orders, 2)
        self.assertLess(report.index, 100)

    def test_models_and_costs_come_from_artifacts(self):
        self.repo.save(
            new_artifact(
                "art-1", model_id="claude-sonnet-5", provider="Anthropic", cost="0.37"
            )
        )
        self.repo.save(
            new_artifact(
                "art-2", model_id="gpt-6-astra", provider="OpenAI", cost="1.10"
            )
        )
        self.assertEqual(self.center.models_used(), ("claude-sonnet-5", "gpt-6-astra"))
        self.assertEqual(self.center.providers_used(), ("Anthropic", "OpenAI"))
        self.assertEqual(self.center.costs(), Decimal("1.47"))

    def test_a_clean_board_has_full_health(self):
        self.repo.save(new_order("wo-1", WorkOrderStatus.CLOSED))
        report = self.center.health()
        self.assertEqual(report.index, 100)
        self.assertEqual(report.open_work_orders, 0)
        self.assertEqual(report.failures, 0)

    def test_audit_trail_lists_domain_events(self):
        event = EventEnvelope.new(
            event_type="ryzhukos.work-order.saved.v1",
            source="ryzhukos://ryzhuk_os",
            subject="work-order/wo-1",
            data={},
            correlation_id="corr-1",
        )
        self.repo.add_event(event)
        trail = self.center.audit_trail()
        self.assertEqual(trail[0]["type"], "ryzhukos.work-order.saved.v1")
        self.assertEqual(trail[0]["correlationId"], "corr-1")

    def test_snapshot_reports_health_and_audit(self):
        self.repo.save(new_artifact("art-1", model_id="claude-sonnet-5"))
        snapshot = self.center.snapshot()
        self.assertIn("health", snapshot)
        self.assertIn("claude-sonnet-5", snapshot["modelsUsed"])
        self.assertEqual(snapshot["totalCostUsd"], "0.37")

    def test_artifact_breakdown_lists_models_costs_evidence_and_provenance(self):
        self.repo.save(
            new_artifact(
                "art-1", model_id="claude-sonnet-5", provider="Anthropic", cost="0.37"
            )
        )
        breakdown = self.center.artifact_breakdown()
        self.assertEqual(len(breakdown), 1)
        self.assertEqual(breakdown[0]["modelId"], "claude-sonnet-5")
        self.assertEqual(breakdown[0]["modelProvider"], "Anthropic")
        self.assertEqual(breakdown[0]["costUsd"], "0.37")
        self.assertEqual(breakdown[0]["approvalState"], "draft")
        self.assertIn("artifacts", self.center.snapshot())


class TestRecovery(unittest.TestCase):
    def test_state_survives_a_restart(self):
        path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        store = Store(path)
        store.contracts.save(new_order("wo-1", WorkOrderStatus.RUNNING))
        store.contracts.save(
            new_artifact("art-1", model_id="claude-sonnet-5", provider="Anthropic")
        )
        store.close()

        reopened = Store(path)
        center = ControlCenter.from_store(reopened)
        report = center.health()
        self.assertEqual(report.models_used, ("claude-sonnet-5",))
        self.assertEqual(report.missions, 1)
        self.assertEqual(report.total_cost_usd, Decimal("0.37"))
        reopened.close()


if __name__ == "__main__":
    unittest.main()
