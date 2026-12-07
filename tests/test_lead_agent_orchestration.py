import unittest

from ryzhuk_os.agent_lifecycle import (
    OrchestratedAgentLifecycle,
    OrchestrationState,
)
from ryzhuk_os.context_policy import ContextPolicy
from ryzhuk_os.lead_agent import LeadAgent
from ryzhuk_os.quality_cost_optimizer import (
    ModelCandidate,
    OptimizationRequest,
    QualityCostOptimizer,
)


class LeadOrchestrationTests(unittest.TestCase):
    def test_dynamic_team_and_activation(self):
        lead = LeadAgent()
        plan = lead.plan("m1", "p1", "implement backend API and tests", risk="high")
        self.assertEqual(["backend", "qa", "security"], [item.role for item in plan.requirements])
        lead.activate_role("m1", "backend", "a1")
        self.assertEqual(
            OrchestrationState.ACTIVE,
            lead.lifecycle.orchestration_state("a1"),
        )

    def test_dispatch_uses_existing_work_order_engine(self):
        class FakeWorkOrders:
            def create(self, **kwargs):
                return kwargs

        lead = LeadAgent()
        lead.plan("m1", "p1", "implement backend API")
        lead.activate_role("m1", "backend", "a1")
        lead.attach_work_order_engine(FakeWorkOrders())
        order = lead.dispatch(
            "m1",
            "a1",
            "API endpoint",
            "Implement the endpoint",
            acceptance_criteria=("tests pass",),
            max_context_tokens=1200,
        )
        self.assertEqual("p1", order["project_id"])
        self.assertEqual("a1", order["assigned_agent"])
        self.assertEqual(1200, order["max_context_tokens"])

    def test_dispatch_creates_persisted_order_and_agent_message(self):
        import sqlite3
        import threading

        from ryzhuk_os.agent_message_bus import AgentMessageBus
        from ryzhuk_os.contract_store import ContractRepository
        from ryzhuk_os.work_orders import WorkOrderEngine

        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        try:
            repository = ContractRepository(db, threading.RLock())
            bus = AgentMessageBus(repository)
            lead = LeadAgent()
            lead.plan("m1", "p1", "implement backend API")
            lead.activate_role("m1", "backend", "a1")
            lead.attach_work_order_engine(WorkOrderEngine(repository, bus))
            order = lead.dispatch(
                "m1",
                "a1",
                "API endpoint",
                "Implement the endpoint",
                acceptance_criteria=("tests pass",),
                max_context_tokens=1200,
            )
            self.assertEqual("assigned", order.state)
            self.assertEqual("p1", order.project_id)
            self.assertEqual(("tests pass",), order.acceptance_criteria)
            pending = bus.pending("a1", project_id="p1", task_id=order.id)
            self.assertEqual(1, len(pending))
            self.assertEqual("task_assignment", pending[0].type)
        finally:
            db.close()

    def test_dispatch_rejects_unattached_engine(self):
        lead = LeadAgent()
        lead.plan("m1", "p1", "implement backend API")
        lead.activate_role("m1", "backend", "a1")
        with self.assertRaises(RuntimeError):
            lead.dispatch("m1", "a1", "task", "objective")

    def test_dispatch_rejects_inactive_agent(self):
        class FakeWorkOrders:
            def create(self, **kwargs):
                raise AssertionError("must not dispatch")

        lead = LeadAgent()
        lead.plan("m1", "p1", "implement backend API")
        lead.attach_work_order_engine(FakeWorkOrders())
        with self.assertRaises(PermissionError):
            lead.dispatch("m1", "a1", "task", "objective")

    def test_dispatch_rejects_negative_budget(self):
        class FakeWorkOrders:
            def create(self, **kwargs):
                raise AssertionError("must not dispatch")

        lead = LeadAgent()
        lead.plan("m1", "p1", "implement backend API")
        lead.activate_role("m1", "backend", "a1")
        lead.attach_work_order_engine(FakeWorkOrders())
        with self.assertRaises(ValueError):
            lead.dispatch("m1", "a1", "task", "objective", budget_usd=-1)

    def test_context_never_accepts_transcript(self):
        with self.assertRaises(PermissionError):
            ContextPolicy().grant(
                agent_id="a",
                project_id="p",
                task_id="t",
                allow_transcript=True,
            )

    def test_context_is_capped(self):
        grant = ContextPolicy(max_refs=2).grant(
            agent_id="a",
            project_id="p",
            task_id="t",
            context_refs=["c1", "c2", "c3"],
            max_tokens=100,
        )
        self.assertEqual(("c1", "c2"), grant.context_refs)
        self.assertFalse(grant.include_transcript)

    def test_quality_floor_precedes_cost(self):
        optimizer = QualityCostOptimizer()
        choice = optimizer.choose(
            OptimizationRequest(minimum_quality=0.9),
            [
                ModelCandidate("cheap", "x", 0.85, 0.01),
                ModelCandidate("capable", "y", 0.92, 0.20),
                ModelCandidate("premium", "z", 0.99, 1.0),
            ],
        )
        self.assertEqual("capable", choice.model_id)

    def test_lifecycle_is_non_destructive(self):
        lifecycle = OrchestratedAgentLifecycle()
        lifecycle.activate("a")
        lifecycle.disable("a", "replacement required")
        with self.assertRaises(ValueError):
            lifecycle.resume("a")
        self.assertEqual(
            OrchestrationState.DISABLED,
            lifecycle.orchestration_state("a"),
        )


if __name__ == "__main__":
    unittest.main()
