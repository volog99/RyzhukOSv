"""Contract tests: no external processes, models, network or GitHub Actions."""

import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import cost_governor
from ryzhuk_os.external_engines import (
    ENGINE_CAPABILITIES,
    EngineKind,
    EngineRegistry,
    EngineRequest,
    EngineResult,
)
from ryzhuk_os.store import Store


class FakeAdapter:
    kind = EngineKind.OPENHANDS
    capabilities = ENGINE_CAPABILITIES[EngineKind.OPENHANDS]

    def __init__(self, cost_eur=None, error=None):
        self.calls = 0
        self.cost_eur = cost_eur
        self.error = error

    def execute(self, request):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return EngineResult(
            request.work_order_id, self.kind, "completed", "dry-run", cost_eur=self.cost_eur
        )


def _request(max_cost_eur=0.0):
    return EngineRequest(
        "order-1", "mission-1", "Run local checks", "code-test", max_cost_eur=max_cost_eur
    )


class EngineContractTests(unittest.TestCase):
    def setUp(self):
        self.adapter = FakeAdapter()
        self.registry = EngineRegistry()
        self.registry.register(self.adapter)
        self.request = _request()
        self.store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
        self.addCleanup(cost_governor.forget_reservations, self.store)

    def test_all_engines_are_described(self):
        # cinque motori Python e le quattro CLI esterne del contratto S16a
        self.assertEqual(len(ENGINE_CAPABILITIES), 9)
        self.assertEqual(set(ENGINE_CAPABILITIES), set(EngineKind))

    def test_external_clis_match_the_contract(self):
        from ryzhuk_os.contracts.external_agent import ExternalCli

        for cli in ExternalCli:
            kind = EngineKind(cli.value)
            self.assertIn("external-cli", ENGINE_CAPABILITIES[kind])
            self.assertIn("code-edit", ENGINE_CAPABILITIES[kind])
        python_engines = [k for k in EngineKind if k.value not in {c.value for c in ExternalCli}]
        self.assertEqual(len(python_engines), 5)

    def test_requires_explicit_authorization(self):
        with self.assertRaises(PermissionError):
            self.registry.execute_approved(
                EngineKind.OPENHANDS, self.request, authorize=lambda *_: False, store=self.store
            )
        self.assertEqual(self.adapter.calls, 0)

    def test_capability_and_engine_must_match(self):
        with self.assertRaises(PermissionError):
            self.registry.execute_approved(
                EngineKind.LANGGRAPH, self.request, authorize=lambda *_: True, store=self.store
            )
        self.assertEqual(self.adapter.calls, 0)

    def test_approved_execution(self):
        result = self.registry.execute_approved(
            EngineKind.OPENHANDS, self.request, authorize=lambda *_: True, store=self.store
        )
        self.assertEqual(result.status, "completed")
        self.assertEqual(self.adapter.calls, 1)
        self.assertEqual(self.store.spent_month(), 0)  # budget zero: nessuna spesa

    def test_duplicate_registration_is_rejected(self):
        with self.assertRaises(ValueError):
            self.registry.register(self.adapter)

    def test_bad_request_is_rejected(self):
        with self.assertRaises(ValueError):
            EngineRequest("", "mission", "objective", "code-test")
        with self.assertRaises(ValueError):
            EngineRequest("order", "mission", "objective", "code-test", max_cost_eur=-1)


class EngineBudgetTests(unittest.TestCase):
    """S02: il budget del motore si riserva prima di partire e si salda sempre."""

    def setUp(self):
        self.store = Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")
        self.addCleanup(cost_governor.forget_reservations, self.store)

    def _run(self, adapter, max_cost_eur):
        registry = EngineRegistry()
        registry.register(adapter)
        return registry.execute_approved(
            EngineKind.OPENHANDS,
            _request(max_cost_eur),
            authorize=lambda *_: True,
            store=self.store,
        )

    def test_a_budget_over_the_cap_never_starts_the_engine(self):
        self.store.set_setting("governor.monthly_cap_eur", 1)
        adapter = FakeAdapter(cost_eur=0.5)
        with self.assertRaises(PermissionError) as caught:
            self._run(adapter, 2.0)
        self.assertEqual(adapter.calls, 0)
        self.assertIn("tetto del mese", str(caught.exception))
        self.assertEqual(self.store.spent_month(), 0)

    def test_the_declared_cost_is_settled(self):
        self._run(FakeAdapter(cost_eur=0.5), 2.0)
        self.assertAlmostEqual(self.store.spent_month(), 0.5, places=6)

    def test_a_failed_engine_pays_the_whole_budget(self):
        with self.assertRaises(RuntimeError):
            self._run(FakeAdapter(error=RuntimeError("caduto")), 2.0)
        self.assertAlmostEqual(self.store.spent_month(), 2.0, places=6)

    def test_nothing_declared_on_a_paid_budget_pays_the_budget(self):
        self._run(FakeAdapter(cost_eur=None), 1.0)
        self.assertAlmostEqual(self.store.spent_month(), 1.0, places=6)

    def test_a_declared_zero_on_a_paid_budget_pays_nothing(self):
        result = self._run(FakeAdapter(cost_eur=0.0), 1.0)
        self.assertEqual(result.cost_eur, 0.0)
        self.assertEqual(self.store.spent_month(), 0)

    def test_an_empty_cost_is_not_negative(self):
        result = EngineResult("order-1", EngineKind.OPENHANDS, "completed", "ok")
        self.assertIsNone(result.cost_eur)
        with self.assertRaises(ValueError):
            EngineResult("order-1", EngineKind.OPENHANDS, "completed", "ok", cost_eur=-1)

    def test_an_engine_over_its_budget_still_counts_what_it_spent(self):
        with self.assertRaises(RuntimeError):
            self._run(FakeAdapter(cost_eur=3.0), 2.0)
        self.assertAlmostEqual(self.store.spent_month(), 3.0, places=6)


if __name__ == "__main__":
    unittest.main()
