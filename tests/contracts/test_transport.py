import hashlib
import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError, canonical_json
from ryzhuk_os.contracts.transport import PairingRecord, PeerEnvelope


def envelope(**changes) -> PeerEnvelope:
    payload = {"workOrderId": "wo-1", "objective": "add a test"}
    values = {
        "message_id": "msg-1",
        "correlation_id": "corr-1",
        "sender_peer_id": "peer-mobile",
        "recipient_peer_id": "peer-pc",
        "message_type": "work-order.submit",
        "protocol_version": "1.0",
        "issued_at": "2026-09-24T12:00:00Z",
        "expires_at": "2026-09-24T12:05:00Z",
        "nonce": "nonce-1",
        "payload": payload,
        "payload_sha256": hashlib.sha256(canonical_json(payload).encode()).hexdigest(),
    }
    values.update(changes)
    return PeerEnvelope(**values)


class TestTransportContracts(unittest.TestCase):
    def test_envelope_round_trip(self):
        original = envelope()
        self.assertEqual(decode_contract(encode_contract(original)), original)

    def test_payload_hash_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "payload_sha256"):
            envelope(payload_sha256="a" * 64)

    def test_accept_rejects_wrong_recipient_and_reused_nonce(self):
        current = set()
        with self.assertRaisesRegex(ContractValidationError, "recipient"):
            envelope().accept("peer-other", "2026-09-24T12:01:00Z", current)
        envelope().accept("peer-pc", "2026-09-24T12:01:00Z", current)
        with self.assertRaisesRegex(ContractValidationError, "nonce"):
            envelope().accept("peer-pc", "2026-09-24T12:01:00Z", current)

    def test_expired_envelope_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "expired"):
            envelope().accept("peer-pc", "2026-09-24T12:06:00Z", set())

    def test_pairing_record_rejects_invalid_state(self):
        with self.assertRaisesRegex(ContractValidationError, "state"):
            PairingRecord(
                pairing_id="pair-1",
                local_peer_id="peer-pc",
                remote_peer_id="peer-mobile",
                remote_public_key_fingerprint="sha256:" + "a" * 64,
                transport="qr-code",
                state="unknown",
                created_at="2026-09-24T12:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
