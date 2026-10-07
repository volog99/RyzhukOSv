import unittest

from ryzhuk_os.agent_lifecycle import AgentLifecycle, AgentState
from ryzhuk_os.contracts.common import ContractValidationError


class TestAgentLifecycle(unittest.TestCase):
    def setUp(self):
        self.registry = AgentLifecycle(default_ttl=10)
        self.registry.register("agent-1", "Backend & Systems Engineer", now=100)

    def test_registration_starts_ready(self):
        self.assertEqual(self.registry.get("agent-1").state, AgentState.READY)
        self.assertTrue(self.registry.get("agent-1").alive(109))

    def test_expired_heartbeat_is_offline(self):
        self.assertEqual(self.registry.sweep(now=111), ("agent-1",))
        self.assertEqual(self.registry.get("agent-1").state, AgentState.OFFLINE)
        self.assertFalse(self.registry.can_accept("agent-1", now=111))

    def test_claim_and_release(self):
        self.registry.claim("agent-1", "wo-1", now=105)
        self.registry.heartbeat("agent-1", now=106)
        self.assertEqual(self.registry.get("agent-1").state, AgentState.BUSY)
        self.registry.release("agent-1", now=107)
        self.assertEqual(self.registry.get("agent-1").state, AgentState.READY)

    def test_degraded_agent_cannot_claim(self):
        self.registry.heartbeat(
            "agent-1", now=105, health="degraded", detail="provider slow"
        )
        with self.assertRaisesRegex(ContractValidationError, "degraded"):
            self.registry.claim("agent-1", "wo-1", now=106)

    def test_stop_is_terminal(self):
        self.registry.stop("agent-1")
        with self.assertRaisesRegex(ContractValidationError, "stopped"):
            self.registry.heartbeat("agent-1", now=105)

    def test_duplicate_registration_is_blocked(self):
        with self.assertRaisesRegex(ContractValidationError, "already registered"):
            self.registry.register("agent-1", "Reviewer", now=101)

    def test_health_projection(self):
        self.registry.register("agent-2", "Independent Verifier", now=100)
        self.assertEqual(self.registry.health(now=100)["total"], 2)


if __name__ == "__main__":
    unittest.main()
