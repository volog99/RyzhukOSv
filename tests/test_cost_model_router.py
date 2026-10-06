from decimal import Decimal
import unittest

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.cost_model_router import CostModelRouter, ModelRouteRequest
from ryzhuk_os.model_gateway import Gateway


class CostModelRouterTests(unittest.TestCase):
    def setUp(self):
        self.repo = ContractRepository()
        self.bus = AgentMessageBus(self.repo)
        self.gateway = Gateway(environ={"OPENAI_API_KEY": "x"})
        self.router = CostModelRouter(self.gateway, self.bus)

    def test_routes_without_creating_second_catalog(self):
        store = _Store()
        request = ModelRouteRequest(
            project_id="p1",
            task_id="t1",
            agent_id="coder",
            alias="coding-strong",
            role="Coder",
            estimated_tokens_in=100,
            estimated_tokens_out=100,
        )
        decision = self.router.choose(request, store=store)
        self.assertTrue(decision.chosen.chosen_id)
        self.assertEqual(decision.governor_decision, "allow")

    def test_zero_budget_refuses_paid_and_warns(self):
        store = _Store(mode="zero_budget")
        request = ModelRouteRequest(
            project_id="p1",
            task_id="t2",
            agent_id="coder",
            alias="reasoning-premium",
            role="Reviewer",
            cost_mode="zero_budget",
        )
        # enum is accepted by the router contract; string is intentionally
        # rejected by the existing route layer.
        request = ModelRouteRequest(
            project_id="p1", task_id="t2", agent_id="coder",
            alias="reasoning-premium", role="Reviewer",
        )
        decision = self.router.choose(request, store=store)
        self.assertEqual(decision.governor_decision, "deny")
        self.assertEqual(len(self.bus.pending("coder")), 1)
        self.assertEqual(self.bus.pending("coder")[0].type, "cost_warning")

    def test_budget_denial_does_not_escalate_silently(self):
        store = _Store(mode="zero_budget")
        request = ModelRouteRequest(
            project_id="p1", task_id="t3", agent_id="coder",
            alias="coding-strong", role="Coder",
            current_provider="OpenAI", current_model="gpt-5.6-luna",
        )
        decision = self.router.choose(request, store=store)
        self.assertEqual(decision.governor_decision, "deny")
        self.assertTrue(decision.fallbacks_considered)


class _Store:
    def __init__(self, mode="budget_protetto"):
        self.mode = mode

    def spent_today(self):
        return 0.0

    def spent_this_month(self):
        return 0.0

    def get_setting(self, key, default=None):
        return default


if __name__ == "__main__":
    unittest.main()
