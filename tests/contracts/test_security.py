import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.security import (
    CapabilityLease,
    PolicyDecision,
    PolicyOutcome,
)


class TestSecurityContracts(unittest.TestCase):
    def test_expired_or_exhausted_lease_is_denied(self):
        lease = CapabilityLease(
            id="lease-1",
            subject="agent-1",
            project_id="project-1",
            work_order_id="wo-1",
            action="read",
            resource="repo:path",
            environment="sandbox",
            use_limit=2,
            issued_at="2026-09-22T10:00:00Z",
            expires_at="2026-09-22T11:00:00Z",
        )
        self.assertTrue(lease.allows("2026-09-22T10:30:00Z", uses=1))
        self.assertFalse(lease.allows("2026-09-22T10:30:00Z", uses=2))
        self.assertFalse(lease.allows("2026-09-22T11:00:01Z", uses=0))

    def test_policy_decision_round_trip_has_reason_and_obligations(self):
        decision = PolicyDecision(
            id="decision-1",
            subject="agent-1",
            action="write",
            resource="repo:path",
            context={"risk": "high"},
            policy_version="policy@1",
            outcome=PolicyOutcome.DENY,
            reason="missing independent review",
            obligations=("request-human-approval",),
            correlation_id="corr-1",
        )
        restored = decode_contract(encode_contract(decision))
        self.assertEqual(restored, decision)
        self.assertNotIn("secret", restored.to_dict())
