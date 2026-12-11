"""Private routing and budget checks without model/provider calls."""

import json
import os
import threading
import unittest
from dataclasses import replace
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ryzhuk_os import local_team
from ryzhuk_os.agent_execution import AgentCycle, AgentProposal
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import DataClassification
from ryzhuk_os.cost_model_router import CostModelRouter, ModelRouteRequest
from ryzhuk_os.governed_runtime import GovernedAgentRuntime
from ryzhuk_os.model_escalation import RecoveryPlan
from ryzhuk_os.model_gateway import PROVIDERS, CatalogEntry, Gateway
from ryzhuk_os.model_routing import RouteRequest, route
from ryzhuk_os.store import Store

LOCAL = CatalogEntry(
    "Ollama",
    "Local model",
    "local-test",
    ("economy-fast",),
    2000,
    "free",
    free=True,
)
REMOTE_FREE = CatalogEntry(
    "OpenRouter",
    "Free remote model",
    "remote-free-test",
    ("economy-fast",),
    10000,
    "free",
    free=True,
)
PAID = CatalogEntry(
    "OpenAI",
    "Paid model",
    "paid-test",
    ("economy-fast",),
    10000,
    "economy",
)


class Limits:
    def setting(self, _key):
        return None

    def spent_today(self):
        return 0.0


class SpendByTask(Limits):
    def __init__(self):
        self.spent = {}

    def mission_spent(self, task_id):
        return self.spent.get(task_id, 0.0)


PRICE = {"in": 10.0, "out": 20.0, "cacheRead": 0.0, "cacheWrite": 0.0}


def request(**changes):
    return replace(ModelRouteRequest("p", "t", "a", "economy-fast", "worker"), **changes)


class GovernedModelLimitsTests(unittest.TestCase):
    def test_confidential_and_restricted_never_fall_back_to_remote(self):
        for classification in (DataClassification.CONFIDENTIAL, DataClassification.RESTRICTED):
            with self.subTest(classification=classification):
                task = RouteRequest("economy-fast", "worker", data_classification=classification)
                gateway = Gateway(
                    roster=(LOCAL, REMOTE_FREE), environ={}, offline_providers=("Ollama",)
                )
                selected = route(task, gateway=gateway, ready=("Ollama", "OpenRouter"))
                self.assertEqual(selected.chosen_id, LOCAL.model_id)
                self.assertEqual(selected.alternatives, ())
                with self.assertRaisesRegex(ContractValidationError, "no remote fallback"):
                    route(task, gateway=gateway, ready=("OpenRouter",))

    def test_loopback_without_verified_isolation_is_not_privacy_proof(self):
        task = RouteRequest(
            "economy-fast", "worker", data_classification=DataClassification.RESTRICTED
        )
        gateway = Gateway(roster=(LOCAL, REMOTE_FREE), environ={})
        with self.assertRaisesRegex(ContractValidationError, "verified offline"):
            route(task, gateway=gateway, ready=("Ollama", "OpenRouter"))
        providers = tuple(
            replace(p, endpoint="https://compute.example.invalid") if p.name == "Ollama" else p
            for p in PROVIDERS
        )
        remote_gateway = Gateway(
            providers=providers, roster=(LOCAL,), offline_providers=("Ollama",)
        )
        with self.assertRaisesRegex(ContractValidationError, "verified offline"):
            route(task, gateway=remote_gateway, ready=("Ollama",))

    def test_cost_router_propagates_privacy_and_token_window(self):
        gateway = Gateway(roster=(LOCAL, REMOTE_FREE), environ={}, offline_providers=("Ollama",))
        router = CostModelRouter(gateway)
        task = request(data_classification=DataClassification.CONFIDENTIAL, max_context_tokens=2001)
        with self.assertRaisesRegex(ContractValidationError, "no remote fallback"):
            router.choose(task, store=Limits(), ready=("Ollama", "OpenRouter"))
        result = router.choose(
            replace(task, max_context_tokens=1200), store=Limits(), ready=("Ollama", "OpenRouter")
        )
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
                store=Limits(),
                ready=("OpenAI",),
            )
            approved = router.choose(
                request(budget_usd=Decimal("0.020")),
                store=Limits(),
                ready=("OpenAI",),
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

    def budget_runtime(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = Store(Path(folder.name) / "data.sqlite")
        self.addCleanup(store.close)
        cost = SpendByTask()
        gateway = Gateway(roster=(PAID,), environ={"OPENAI_API_KEY": "test"})
        runtime = GovernedAgentRuntime(store.contracts, gateway=gateway, cost_store=cost)
        return runtime, cost

    def continuation(self, runtime, parent, attempt="1"):
        # One continuation per parent attempt (S20): siblings come from distinct attempts.
        cycle = AgentCycle(f"c-{parent.id}-{attempt}", AgentProposal("a", parent.id, "o", "o"))
        plan = RecoveryPlan("reuse", "continua", "bozza", 8, "quality")
        return runtime.create_continuation_work_order(parent.id, cycle, plan)

    def test_continuation_cannot_spend_beyond_the_parent_residual(self):
        with patch("ryzhuk_os.pricing.rates", return_value=PRICE):
            runtime, cost = self.budget_runtime()
            parent = runtime.work_orders.create(
                project_id="p", title="t", objective="o", assigned_agent="a", budget_usd=0.02
            )
            cost.spent[parent.id] = 0.019
            self.assertFalse(runtime.route_model(parent, alias="economy-fast").allowed)
            child = self.continuation(runtime, parent)
            self.assertLessEqual(child.budget_usd, 0.001 + 1e-12)
            # The estimate (about $0.014) exceeds the $0.001 left on the chain.
            decision = runtime.route_model(child, alias="economy-fast")
            self.assertFalse(decision.allowed)
            self.assertIn("budget", decision.governor_reason)

    def test_siblings_and_grandchildren_share_one_chain_budget(self):
        with patch("ryzhuk_os.pricing.rates", return_value=PRICE):
            runtime, cost = self.budget_runtime()
            parent = runtime.work_orders.create(
                project_id="p", title="t", objective="o", assigned_agent="a", budget_usd=0.05
            )
            first = self.continuation(runtime, parent)
            second = self.continuation(runtime, parent, attempt="2")
            grandchild = self.continuation(runtime, first)
            self.assertTrue(runtime.route_model(grandchild, alias="economy-fast").allowed)
            # Each order alone is under budget; together they leave only $0.010.
            cost.spent.update({parent.id: 0.01, first.id: 0.015, second.id: 0.015})
            for order in (parent, first, second, grandchild):
                with self.subTest(order=order.title):
                    decision = runtime.route_model(order, alias="economy-fast")
                    self.assertFalse(decision.allowed)
                    self.assertIn("budget", decision.governor_reason)

    def test_persisted_private_classification_and_budget_survive_continuation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "data.sqlite"
            store = Store(path)
            runtime = GovernedAgentRuntime(store.contracts)
            parent = runtime.work_orders.create(
                project_id="p",
                title="Parent",
                objective="Benign task",
                assigned_agent="a",
                budget_usd=0.25,
                data_classification=DataClassification.RESTRICTED,
            )
            cycle = AgentCycle("first", AgentProposal("a", parent.id, "task", "review"))
            child = runtime.create_continuation_work_order(
                parent.id,
                cycle,
                RecoveryPlan("reuse", "continue", "draft", 8, "quality"),
                budget_remaining_usd=Decimal("3"),
            )
            reopened = Store(path)
            restored = GovernedAgentRuntime(reopened.contracts).work_orders.get(child.id)
            self.assertEqual(restored.data_classification, DataClassification.RESTRICTED)
            self.assertEqual(restored.budget_usd, 0.25)
            with self.assertRaisesRegex(ValueError, "isolated, bound adapter"):
                runtime.execute(parent.id, object())
            reopened.close()
            store.close()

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
                cycle = AgentCycle(
                    "denied",
                    AgentProposal("a", "wo", "task", "review"),
                    status=status,
                    result=result,
                )
                outcome = runtime.recover("wo", cycle, unexpected, failure_class=failure)
                self.assertEqual(outcome.status, "stop")
                self.assertEqual(outcome.attempts, 0)

    def test_inventory_reports_missing_profiles_separately_from_an_empty_listing(self):
        with (
            patch.object(
                local_team.local_model_profile, "list_profiles", return_value=[]
            ) as profiles,
            patch.object(local_team, "_preview_inventory", return_value=[]) as inventory,
        ):
            self.assertEqual(local_team.preview_catalog().status, "not_configured")
            inventory.assert_not_called()
            profiles.return_value = [{"enabled": True, "ollama_tag": "demo:latest"}]
            self.assertEqual(local_team.preview_catalog().status, "no_eligible_model")
            inventory.assert_called_once_with()
            profiles.side_effect = OSError("fixture-only")
            self.assertEqual(local_team.preview_catalog().status, "profiles_unreadable")
            inventory.assert_called_once_with()

    def test_inventory_accepts_only_enabled_existing_local_model_profiles(self):
        profiles = [
            {
                "ollama_tag": "good:latest",
                "roles": {"assigned": ["general", "code"]},
                "generation": {"num_ctx": 4000},
            },
            {"ollama_tag": "cloud:latest", "roles": {"assigned": ["general"]}},
            {"ollama_tag": "disabled:latest", "enabled": False, "roles": {"assigned": ["general"]}},
        ]
        rows = [
            {"name": "good:latest", "size": 20},
            {"name": "cloud:latest", "size": 20, "remote_host": "proxy.invalid"},
            {"name": "disabled:latest", "size": 20},
            {"name": "missing-profile", "size": 20},
        ]
        seen = []
        mode = ["normal"]

        class InventoryHandler(BaseHTTPRequestHandler):
            def log_message(self, _format, *_args):
                pass

            def do_GET(self):
                seen.append((self.path, self.headers.get("Accept-Encoding")))
                if self.path != "/api/tags":
                    self.send_error(404)
                    return
                if mode[0] == "redirect":
                    self.send_response(302)
                    self.send_header("Location", "/different-path")
                    self.end_headers()
                    return
                self.send_response(200)
                if mode[0] == "encoded":
                    self.send_header("Content-Encoding", "gzip")
                if mode[0] == "oversized-header":
                    self.send_header("Content-Length", str(local_team._PREVIEW_MAX_BYTES + 1))
                self.end_headers()
                if mode[0] == "normal":
                    self.wfile.write(json.dumps({"models": rows}).encode())
                if mode[0] == "oversized-stream":
                    try:
                        self.wfile.write(b"x" * (local_team._PREVIEW_MAX_BYTES + 1))
                    except OSError:
                        pass  # The client is expected to close before reading it all.

        with ThreadingHTTPServer(("127.0.0.1", 0), InventoryHandler) as fixture:
            thread = threading.Thread(target=fixture.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            try:
                base = f"http://127.0.0.1:{fixture.server_port}"
                with (
                    patch.object(local_team, "DEFAULT_BASE_URL", base),
                    patch.object(
                        local_team.local_model_profile, "list_profiles", return_value=profiles
                    ),
                    patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "NO_PROXY": ""}),
                ):
                    listing = local_team.preview_catalog()
                    verdicts = {
                        "redirect": "unavailable",
                        "encoded": "invalid",
                        "oversized-header": "invalid",
                        "oversized-stream": "invalid",
                    }
                    for value, verdict in verdicts.items():
                        with self.subTest(value=value):
                            mode[0] = value
                            report = local_team.preview_catalog()
                            self.assertEqual(report.entries, ())
                            self.assertEqual(report.status, verdict)
                self.assertEqual(seen, [("/api/tags", "identity")] * 5)
            finally:
                fixture.shutdown()
                thread.join(3)
        self.assertEqual(listing.status, "listed")
        found = listing.entries
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].model_id, "ollama/good:latest")
        self.assertIn("coding-strong", found[0].capabilities)
        preview = Gateway(environ={}).with_preview_models(found)
        self.assertFalse(preview.offline_verified("Ollama"))
