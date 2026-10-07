import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.capability_registry import CapabilityRegistry, ToolClass, ToolManifest
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.improvement import AutonomyClass, ImprovementProposal
from ryzhuk_os.contracts.research import TrustLevel
from ryzhuk_os.contracts.work_order import Office
from ryzhuk_os.governor import Governor
from ryzhuk_os.model_gateway import Gateway, ProviderKind, ProviderSpec
from ryzhuk_os.resilience import CircuitRegistry
from ryzhuk_os.store import Store
from ryzhuk_os.user_tools import EditEngine


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class _FakeRepository:
    def save(self, contract):
        return 1


def _proposal(
    autonomy: AutonomyClass = AutonomyClass.SAFE_OPTIMIZATION,
) -> ImprovementProposal:
    return ImprovementProposal(
        id="prop-1",
        project_id="project-1",
        trigger="drift",
        diagnosis="latency",
        baseline="b@1",
        objective="reduce p95",
        proposed_solution="add cache",
        autonomy_class=autonomy,
    )


class TestGatewayCircuitBreaker(unittest.TestCase):
    def test_an_open_breaker_excludes_the_provider(self):
        breakers = CircuitRegistry(clock=_Clock(), failure_threshold=1)
        gateway = Gateway(
            providers=(
                ProviderSpec(
                    name="OpenAI",
                    kind=ProviderKind.OPENAI,
                    key_env="OPENAI_API_KEY",
                    endpoint="https://x",
                ),
            ),
            roster=(),
            environ={"OPENAI_API_KEY": "k"},
            breakers=breakers,
        )
        self.assertIn("OpenAI", gateway.available_providers())
        breakers.breaker("OpenAI").record_failure()
        self.assertNotIn("OpenAI", gateway.available_providers())
        self.assertTrue(gateway.breaker_open("OpenAI"))
        self.assertIn("breakerOpen", gateway.health()[0])
        self.assertTrue(gateway.health()[0]["breakerOpen"])


class TestCapabilityRegistryCircuitBreaker(unittest.TestCase):
    def _manifest(self) -> ToolManifest:
        return ToolManifest(
            name="git",
            version="1.0",
            author="core",
            signature="sig",
            inputs=("repo",),
            outputs=("status",),
            required_capabilities=("coding-strong",),
            tool_class=ToolClass.CORE_TRUSTED,
        )

    def test_a_tool_with_an_open_breaker_cannot_be_leased(self):
        registry = CapabilityRegistry()
        registry.register(self._manifest())
        for _ in range(5):
            registry.record_tool_failure("git")
        self.assertTrue(registry.breaker_open("git"))
        with self.assertRaises(ContractValidationError):
            registry.lease_for(
                "git",
                lease_id="l-1",
                subject="agent-1",
                project_id="p",
                work_order_id="wo-1",
                environment="sandbox",
                use_limit=1,
                expires_at="2099-01-01T00:00:00Z",
            )

    def test_success_resets_the_breaker(self):
        registry = CapabilityRegistry()
        registry.register(self._manifest())
        for _ in range(4):
            registry.record_tool_failure("git")
        registry.record_tool_success("git")
        self.assertFalse(registry.breaker_open("git"))


class TestGovernorKnowledgeGraph(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)

    def test_propose_and_plan_populate_the_knowledge_graph(self):
        governor = Governor(
            _FakeRepository(), knowledge_graph=self.store.knowledge_graph
        )
        governor.propose(_proposal())
        node = self.store.knowledge_graph.get_node("proposal/prop-1")
        self.assertIsNotNone(node)
        self.assertEqual(node.kind, "improvement-proposal")
        self.assertEqual(node.trust_level, TrustLevel.PRIMARY_SOURCE)

        governor.plan(_proposal(), owning_office=Office.WEB)
        order_node = self.store.knowledge_graph.get_node("work-order/wo-prop-1")
        self.assertIsNotNone(order_node)
        self.assertEqual(order_node.kind, "work-order")
        edges = self.store.knowledge_graph.edges("proposal/prop-1")
        self.assertEqual([e.relation for e in edges], ["planned_by"])


class TestEditEngineConfinement(unittest.TestCase):
    def test_a_sibling_with_a_shared_prefix_is_rejected(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        root = base / "proj"
        root.mkdir(parents=True, exist_ok=True)
        (base / "proj-secret").mkdir(parents=True, exist_ok=True)
        engine = EditEngine(root)
        with self.assertRaises(ContractValidationError):
            engine._resolve("../proj-secret/file.txt")

    def test_a_normal_edit_still_works(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        engine = EditEngine(base / "proj")
        engine.apply_edit("a.txt", "", "ciao")
        self.assertEqual(engine.read("a.txt"), "ciao")


if __name__ == "__main__":
    unittest.main()
