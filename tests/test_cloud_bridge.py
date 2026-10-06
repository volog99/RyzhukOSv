import unittest

from ryzhuk_os.cloud_bridge import (
    CloudBridgeConfig,
    CloudConfigurationError,
    LiteLLMCloudGateway,
    VaultCloudStore,
    event_parity,
    mint_identity,
)
from ryzhuk_os.contracts.events import EventEnvelope


class TestCloudBridgeConfig(unittest.TestCase):
    def test_bridge_is_local_first_by_default(self):
        config = CloudBridgeConfig()
        self.assertFalse(config.enabled)
        self.assertTrue(config.local_first)

    def test_enabled_turns_off_local_first(self):
        config = CloudBridgeConfig(enabled=True, postgres_dsn="postgres://x")
        self.assertFalse(config.local_first)

    def test_token_ttl_must_be_positive(self):
        with self.assertRaises(ValueError):
            CloudBridgeConfig(workload_token_ttl=0)


class TestWorkloadIdentity(unittest.TestCase):
    def test_minted_identity_is_short_lived(self):
        identity = mint_identity("worker-1", "prod", ttl=300.0, now=1000.0)
        self.assertEqual(identity.expires_at, 1300.0)
        self.assertTrue(identity.token)
        self.assertFalse(identity.expired(now=1299.9))
        self.assertTrue(identity.expired(now=1300.0))


class TestFailClosedAdapters(unittest.TestCase):
    def test_vault_requires_configuration(self):
        with self.assertRaises(CloudConfigurationError):
            VaultCloudStore("", "")

    def test_litellm_requires_configuration(self):
        with self.assertRaises(CloudConfigurationError):
            LiteLLMCloudGateway("")


class TestEventParity(unittest.TestCase):
    def test_full_envelope_has_common_semantics(self):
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
