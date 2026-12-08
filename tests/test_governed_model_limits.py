"""Private routing and budget checks without model/provider calls."""

import unittest
from ryzhuk_os import local_team
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import replace
from decimal import Decimal
from unittest.mock import patch

from ryzhuk_os.agent_execution import AgentCycle, AgentProposal
from ryzhuk_os.governed_runtime import GovernedAgentRuntime
from ryzhuk_os.model_escalation import RecoveryPlan
from ryzhuk_os.store import Store
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import DataClassification
from ryzhuk_os.cost_model_router import CostModelRouter, ModelRouteRequest
from ryzhuk_os.model_gateway import PROVIDERS, CatalogEntry, Gateway
from ryzhuk_os.model_routing import RouteRequest, route

LOCAL = CatalogEntry(
    "Ollama", "Local model", "local-test", ("economy-fast",), 2000, "free", free=True,
)
REMOTE_FREE = CatalogEntry(
    "OpenRouter", "Free remote model", "remote-free-test", ("economy-fast",),
    10000, "free", free=True,
)
PAID = CatalogEntry(
    "OpenAI", "Paid model", "paid-test", ("economy-fast",), 10000, "economy",
)


class Limits:
    def setting(self, _key):
        return None

    def spent_today(self):
        return 0.0


def request(**changes):
    return replace(ModelRouteRequest("p", "t", "a", "economy-fast", "worker"), **changes)


class GovernedModelLimitsTests(unittest.TestCase):
    def test_confidential_and_restricted_never_fall_back_to_remote(self):
        for classification in (DataClassification.CONFIDENTIAL, DataClassification.RESTRICTED):
            with self.subTest(classification=classification):
                task = RouteRequest("economy-fast", "worker", data_classification=classification)
                gateway = Gateway(roster=(LOCAL, REMOTE_FREE), environ={}, offline_providers=("Ollama",))
                selected = route(task, gateway=gateway, ready=("Ollama", "OpenRouter"))
                self.assertEqual(selected.chosen_id, LOCAL.model_id)
                self.assertEqual(selected.alternatives, ())
                with self.assertRaisesRegex(ContractValidationError, "no remote fallback"):
                    route(task, gateway=gateway, ready=("OpenRouter",))

    def test_loopback_without_verified_isolation_is_not_privacy_proof(self):
        task = RouteRequest("economy-fast", "worker", data_classification=DataClassification.RESTRICTED)
        gateway = Gateway(roster=(LOCAL, REMOTE_FREE), environ={})
        with self.assertRaisesRegex(ContractValidationError, "verified offline"):
            route(task, gateway=gateway, ready=("Ollama", "OpenRouter"))
        providers = tuple(
            replace(p, endpoint="https://compute.example.invalid") if p.name == "Ollama" else p
            for p in PROVIDERS
        )
        remote_gateway = Gateway(providers=providers, roster=(LOCAL,), offline_providers=("Ollama",))
        with self.assertRaisesRegex(ContractValidationError, "verified offline"):
            route(task, gateway=remote_gateway, ready=("Ollama",))

    def test_cost_router_propagates_privacy_and_token_window(self):
        gateway = Gateway(roster=(LOCAL, REMOTE_FREE), environ={}, offline_providers=("Ollama",))
        router = CostModelRouter(gateway)
        task = request(data_classification=DataClassification.CONFIDENTIAL, max_context_tokens=2001)
        with self.assertRaisesRegex(ContractValidationError, "no remote fallback"):
            router.choose(task, store=Limits(), ready=("Ollama", "OpenRouter"))
        result = router.choose(replace(task, max_context_tokens=1200), store=Limits(), ready=("Ollama", "OpenRouter"))
        self.assertTrue(result.allowed)
        self.assertEqual(result.chosen.chosen_id, LOCAL.model_id)

    def test_paid_unknown_or_over_remaining_budget_is_never_allowed(self):
        gateway = Gateway(roster=(PAID,), environ={})
        router = CostModelRouter(gateway)
        with patch("ryzhuk_os.pricing.rates", return_value=None):
            unpriced = router.choose(request(), store=Limits(), ready=("OpenAI",))
        self.assertFalse(unpriced.allowed)
        self.assertIn("confirmed price", unpriced.governor_reason)
        # 800 input and 400 output at $10 / $20 per million costs $0.016.
        price = {"in": 10.0, "out": 20.0, "cacheRead": 0.0, "cacheWrite": 0.0}
        with patch("ryzhuk_os.pricing.rates", return_value=price):
            unapproved = router.choose(
                request(budget_usd=Decimal("0.020"), mission_spent_usd=0.005),
                store=Limits(), ready=("OpenAI",),
            )
            approved = router.choose(
                request(budget_usd=Decimal("0.020")), store=Limits(), ready=("OpenAI",),
            )
        self.assertFalse(unapproved.allowed)
        self.assertIn("budget", unapproved.governor_reason)
        self.assertTrue(approved.allowed)

    def test_budget_zero_means_no_paid_fallback(self):
        gateway = Gateway(roster=(PAID,), environ={})
        with self.assertRaisesRegex(ContractValidationError, "no model"):
            CostModelRouter(gateway).choose(
                request(budget_usd=Decimal(0)), store=Limits(), ready=("OpenAI",)
            )

    def test_persisted_private_classification_and_budget_survive_continuation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "data.sqlite"
            store = Store(path)
            runtime = GovernedAgentRuntime(store.contracts)
            parent = runtime.work_orders.create(
                project_id="p", title="Parent", objective="Benign task",
                assigned_agent="a", budget_usd=0.25,
                data_classification=DataClassification.RESTRICTED,
            )
            cycle = AgentCycle("first", AgentProposal("a", parent.id, "task", "review"))
            child = runtime.create_continuation_work_order(
                parent.id, cycle, RecoveryPlan("reuse", "continue", "draft", 8, "quality"),
                budget_remaining_usd=Decimal("3"),
            )
            reopened = Store(path)
            restored = GovernedAgentRuntime(reopened.contracts).work_orders.get(child.id)
            self.assertEqual(restored.data_classification, DataClassification.RESTRICTED)
            self.assertEqual(restored.budget_usd, 0.25)
            with self.assertRaisesRegex(ValueError, "isolated, bound adapter"):
                runtime.execute(parent.id, object())

    def test_an_explicit_refusal_or_block_never_calls_an_adapter(self):
        with TemporaryDirectory() as folder:
            runtime = GovernedAgentRuntime(Store(Path(folder) / "data.sqlite").contracts)
            def unexpected(*_args):
                self.fail("attempted to create an adapter for a refused request")

            for status, failure, result in (
                ("succeeded", "provider_refusal", {}),
                ("blocked", "quality", {}),
                ("failed", "quality", {}),
                ("succeeded", "quality", {"refusal": "not allowed"}),
            ):
                cycle = AgentCycle("denied", AgentProposal("a", "wo", "task", "review"),
                                   status=status, result=result)
                outcome = runtime.recover("wo", cycle, unexpected, failure_class=failure)
                self.assertEqual(outcome.status, "stop")
                self.assertEqual(outcome.attempts, 0)

    def test_inventory_accepts_only_enabled_existing_local_model_profiles(self):
        profiles = [
            {"ollama_tag": "good:latest", "roles": {"assigned": ["general", "code"]},
             "generation": {"num_ctx": 4000}},
            {"ollama_tag": "cloud:latest", "roles": {"assigned": ["general"]}},
            {"ollama_tag": "disabled:latest", "enabled": False, "roles": {"assigned": ["general"]}},
        ]
        rows = [
            {"name": "good:latest", "size": 20},
            {"name": "cloud:latest", "size": 20, "remote_host": "proxy.invalid"},
            {"name": "disabled:latest", "size": 20},
            {"name": "missing-profile", "size": 20},
        ]
        with patch.object(local_team.local_model_profile, "list_profiles", return_value=profiles),              patch.object(local_team.httpx, "get") as get:
            get.return_value.json.return_value = {"models": rows}
            found = local_team.preview_catalog()
            get.assert_called_once_with(
                "http://127.0.0.1:11434/api/tags", timeout=1.5,
                follow_redirects=False, trust_env=False,
            )
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].model_id, "ollama/good:latest")
        self.assertIn("coding-strong", found[0].capabilities)
        preview = Gateway(environ={}).with_preview_models(found)
        self.assertFalse(preview.offline_verified("Ollama"))
