import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.peer import PeerCapability, PeerCard, PeerIdentity
from ryzhuk_os.contracts.work_order import RiskLevel


def capability(name: str = "repository.inspect") -> PeerCapability:
    return PeerCapability(
        name=name,
        version="1.0",
        description="Inspect a registered repository.",
        risk_level=RiskLevel.LOW,
        requires_owner_approval=False,
        network=False,
        filesystem=True,
        secret_access=False,
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    )


def identity() -> PeerIdentity:
    return PeerIdentity(
        peer_id="peer-pc-001",
        device_id="device-pc-001",
        office="pc",
        display_name="Ryzhuk OS PC",
        platform="windows",
        protocol_versions=("1.0",),
        public_key_fingerprint="sha256:" + "a" * 64,
        created_at="2026-09-24T12:00:00Z",
        metadata={"hardware": "acer-nitro-v16-ai"},
    )


def card() -> PeerCard:
    return PeerCard(
        identity=identity(),
        capabilities=(capability(),),
        a2a_endpoint="http://127.0.0.1:8801/api/a2a/rpc",
        mcp_endpoint="http://127.0.0.1:8801/api/mcp",
        health_endpoint="http://127.0.0.1:8801/health",
        issued_at="2026-09-24T12:00:00Z",
        expires_at="2026-09-25T12:00:00Z",
    )


class TestPeerContracts(unittest.TestCase):
    def test_peer_card_round_trip_preserves_identity_and_capabilities(self):
        original = card()
        self.assertEqual(decode_contract(encode_contract(original)), original)

    def test_secret_capability_requires_owner_approval(self):
        with self.assertRaisesRegex(ContractValidationError, "secret_access"):
            PeerCapability(
                name="secrets.read",
                version="1.0",
                description="Read secrets.",
                risk_level=RiskLevel.CRITICAL,
                requires_owner_approval=False,
                network=False,
                filesystem=False,
                secret_access=True,
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )

    def test_expired_card_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "expires_at"):
            PeerCard(
                identity=identity(),
                capabilities=(capability(),),
                a2a_endpoint="http://127.0.0.1:8801/a2a",
                mcp_endpoint="http://127.0.0.1:8801/mcp",
                health_endpoint="http://127.0.0.1:8801/health",
                issued_at="2026-09-24T12:00:00Z",
                expires_at="2026-09-24T11:59:59Z",
            )

    def test_duplicate_capability_names_are_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "capabilities"):
            PeerCard(
                identity=identity(),
                capabilities=(capability(), capability()),
                a2a_endpoint="http://127.0.0.1:8801/a2a",
                mcp_endpoint="http://127.0.0.1:8801/mcp",
                health_endpoint="http://127.0.0.1:8801/health",
                issued_at="2026-09-24T12:00:00Z",
                expires_at="2026-09-25T12:00:00Z",
            )

    def test_malformed_fingerprint_is_rejected(self):
        values = identity().__dict__
        values["public_key_fingerprint"] = "not-a-fingerprint"
        with self.assertRaisesRegex(ContractValidationError, "fingerprint"):
            PeerIdentity(**values)

    def test_blank_peer_id_is_rejected(self):
        values = identity().__dict__
        values["peer_id"] = " "
        with self.assertRaisesRegex(ContractValidationError, "peer_id"):
            PeerIdentity(**values)


if __name__ == "__main__":
    unittest.main()
