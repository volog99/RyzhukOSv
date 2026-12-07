"""Contract tests: no external processes, models, network or GitHub Actions."""

import unittest

from ryzhuk_os.external_engines import (
    ENGINE_CAPABILITIES,
    EngineKind,
    EngineRegistry,
    EngineRequest,
    EngineResult,
)


class FakeAdapter:
    kind = EngineKind.OPENHANDS
    capabilities = ENGINE_CAPABILITIES[EngineKind.OPENHANDS]

    def __init__(self):
        self.calls = 0

    def execute(self, request):
        self.calls += 1
        return EngineResult(request.work_order_id, self.kind, "completed", "dry-run", cost_eur=0.0)


class EngineContractTests(unittest.TestCase):
    def setUp(self):
        self.adapter = FakeAdapter()
        self.registry = EngineRegistry()
        self.registry.register(self.adapter)
        self.request = EngineRequest("order-1", "mission-1", "Run local checks", "code-test")

    def test_all_five_engines_are_described(self):
        self.assertEqual(len(ENGINE_CAPABILITIES), 5)
        self.assertEqual(set(ENGINE_CAPABILITIES), set(EngineKind))

    def test_requires_explicit_authorization(self):
        with self.assertRaises(PermissionError):
            self.registry.execute_approved(
                EngineKind.OPENHANDS, self.request, authorize=lambda *_: False
            )
        self.assertEqual(self.adapter.calls, 0)

    def test_capability_and_engine_must_match(self):
        with self.assertRaises(PermissionError):
            self.registry.execute_approved(
                EngineKind.LANGGRAPH, self.request, authorize=lambda *_: True
            )
        self.assertEqual(self.adapter.calls, 0)

    def test_approved_execution(self):
        result = self.registry.execute_approved(
            EngineKind.OPENHANDS, self.request, authorize=lambda *_: True
        )
        self.assertEqual(result.status, "completed")
        self.assertEqual(self.adapter.calls, 1)

    def test_duplicate_registration_is_rejected(self):
        with self.assertRaises(ValueError):
            self.registry.register(self.adapter)

    def test_bad_request_is_rejected(self):
        with self.assertRaises(ValueError):
            EngineRequest("", "mission", "objective", "code-test")
        with self.assertRaises(ValueError):
            EngineRequest("order", "mission", "objective", "code-test", max_cost_eur=-1)


if __name__ == "__main__":
    unittest.main()
