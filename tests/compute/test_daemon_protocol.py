"""Ryzhuk Agent Daemon (Task 11)."""

from __future__ import annotations

import unittest

from ryzhuk_os.agent_daemon import (
    AgentDaemon,
    ProtocolError,
    checksum_bytes,
    negotiate,
    sign_message,
    verify_message,
)


class TestAuthentication(unittest.TestCase):
    def test_wrong_secret_is_rejected(self):
        daemon = AgentDaemon(secret=b"correct")
        self.assertFalse(daemon.authenticate(b"wrong"))

    def test_hmac_signature_round_trips(self):
        secret = b"k"
        payload = b"data"
        sig = sign_message(secret, payload)
        self.assertTrue(verify_message(secret, payload, sig))
        self.assertFalse(verify_message(secret, b"tampered", sig))


class TestVersionNegotiation(unittest.TestCase):
    def test_matching_versions_negotiate(self):
        self.assertTrue(negotiate("1.0", "1.0"))

    def test_version_mismatch_rejected_safely(self):
        daemon = AgentDaemon(secret=b"k", version="1.0")
        with self.assertRaises(ProtocolError):
            daemon.handshake(b"k", "2.0")

    def test_handshake_fails_on_bad_secret_before_version(self):
        daemon = AgentDaemon(secret=b"k", version="1.0")
        with self.assertRaises(ProtocolError):
            daemon.handshake(b"wrong", "1.0")


class TestDaemonLifecycle(unittest.TestCase):
    def test_checksum_is_deterministic(self):
        self.assertEqual(checksum_bytes(b"abc"), checksum_bytes(b"abc"))

    def test_execute_redacts_logs(self):
        daemon = AgentDaemon(secret=b"k")
        result = daemon.execute(
            {"command": "segreto sk-token"}, log_redact=lambda s: "[REDACTED]"
        )
        self.assertEqual(result["status"], "accepted")
        self.assertNotIn("sk-token", daemon._tasks[0]["log"])

    def test_self_stop_checkpoint(self):
        daemon = AgentDaemon(secret=b"k")
        daemon.execute({"checkpoint": "self-stop"})
        self.assertTrue(daemon.stopped)

    def test_checkpoint_captures_state(self):
        daemon = AgentDaemon(secret=b"k")
        daemon.execute({"command": "echo hi"})
        checkpoint = daemon.checkpoint()
        self.assertEqual(len(checkpoint["tasks"]), 1)


if __name__ == "__main__":
    unittest.main()
