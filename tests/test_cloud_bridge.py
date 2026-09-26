import unittest

from ryzhuk_os.cloud_bridge import (
    CloudBridgeConfig,
    WorkloadIdentity,
    event_parity,
    mint_identity,
)
from ryzhuk_os.contracts.events import EventEnvelope


class TestCloudBridgeConfig(unittest.TestCase):
    def test_the_bridge_is_local_first_by_default(self):
        config = CloudBridgeConfig()
        self.assertFalse(config.enabled)
        self.assertTrue(config.local_first)

    def test_enabled_turns_off_local_first(self):
        config = CloudBridgeConfig(enabled=True, postgres_dsn="postgres://x")
        self.assertFalse(config.local_first)

    def test_a_token_ttl_must_be_positive(self):
        with self.assertRaises(ValueError):
            CloudBridgeConfig(workload_token_ttl=0)


class TestWorkloadIdentity(unittest.TestCase):
    def test_a_minted_identity_carries_a_short_lived_token(self):
        identity = mint_identity("worker-1", "prod", ttl=300.0, now=1000.0)
        self.assertEqual(identity.name, "worker-1")
        self.assertEqual(identity.expires_at, 1300.0)
        self.assertTrue(identity.token)
        self.assertFalse(identity.expired(now=1299.9))
        self.assertTrue(identity.expired(now=1300.0))


class TestEventParity(unittest.TestCase):
    def test_a_full_envelope_has_common_semantics(self):
        event = EventEnvelope.new(
            event_type="ryzhukos.work-order.saved.v1",
            source="ryzhukos://ryzhuk_os",
            subject="work-order/wo-1",
            data={},
            correlation_id="corr-1",
        )
        self.assertTrue(event_parity(event))


if __name__ == "__main__":
    unittest.main()
