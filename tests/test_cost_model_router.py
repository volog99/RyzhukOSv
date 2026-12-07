import json
import sqlite3
import tempfile
import threading
from pathlib import Path
from unittest import TestCase

from ryzhuk_os import pricing
from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.contract_store import ContractRepository
from ryzhuk_os.cost_model_router import CostModelRouter, ModelRouteRequest
from ryzhuk_os.model_gateway import Gateway

# I modelli del catalogo OpenAI non sono nel listino di serie (`pricing.TABLE`
# ha solo anthropic e deepseek): senza prezzi il Cost Governor non puo' sapere
# che sono a pagamento. Il test scrive un listino suo, cosi' la modalita'
# `zero_budget` e' verificata sul comportamento reale e non sui prezzi
# eventualmente scaricati sulla macchina che esegue i test.
_PRICED = (
    ("OpenAI", "gpt-6-astra", 10.0, 40.0),
    ("OpenAI", "gpt-5.6-terra", 5.0, 20.0),
    ("OpenAI", "gpt-5.6-luna", 2.0, 8.0),
    ("OpenAI", "gpt-5.6-sol", 2.0, 8.0),
    ("OpenAI", "gemini-3.8-flash", 1.0, 4.0),
)


class CostModelRouterTests(TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        self.repo = ContractRepository(db, threading.RLock())
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        calendar = Path(directory.name) / "calendar.json"
        calendar.write_text(
            json.dumps(
                {
                    "asOf": "2026-10-07",
                    "rows": [
                        {
                            "provider": provider,
                            "model": model,
                            "in": cost_in,
                            "out": cost_out,
                        }
                        for provider, model, cost_in, cost_out in _PRICED
                    ],
                }
            ),
            encoding="utf-8",
        )
        saved = pricing.CALENDAR_PATH
        pricing.CALENDAR_PATH = calendar
        self.addCleanup(setattr, pricing, "CALENDAR_PATH", saved)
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
        )
        decision = self.router.choose(request, store=store)
        self.assertEqual(decision.governor_decision, "deny")
        self.assertEqual(len(self.bus.pending("coder")), 1)
        self.assertEqual(self.bus.pending("coder")[0].type, "cost_warning")

    def test_budget_denial_does_not_escalate_silently(self):
        store = _Store(mode="zero_budget")
        request = ModelRouteRequest(
            project_id="p1",
            task_id="t3",
            agent_id="coder",
            alias="coding-strong",
            role="Coder",
            current_provider="OpenAI",
            current_model="gpt-5.6-luna",
        )
        decision = self.router.choose(request, store=store)
        self.assertEqual(decision.governor_decision, "deny")
        self.assertTrue(decision.fallbacks_considered)


class _Store:
    def __init__(self, mode="budget_protetto"):
        self.mode = mode

    def setting(self, key):
        return self.mode if key == "modalita_costi" else None

    def spent_today(self):
        return 0.0


if __name__ == "__main__":
    import unittest

    unittest.main()
