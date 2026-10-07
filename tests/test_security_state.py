"""Il kill switch persistente e il DLP collegati allo stato autorevole (§11)."""

import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.security import KillSwitchState
from ryzhuk_os.security_state import SecurityState
from ryzhuk_os.store import Store


class TestSecurityState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "hub.sqlite3"
        self.store = Store(self.path)
        self.security = self.store.security

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_nothing_is_killed_at_the_start(self):
        self.assertEqual(self.security.active(), [])
        self.assertFalse(self.security.is_killed("tool", "shell-run"))

    def test_a_global_kill_stops_everything(self):
        self.security.pull("global", "*")
        self.assertTrue(self.security.is_killed("tool", "shell-run"))
        self.assertTrue(self.security.is_killed("provider", "openai"))

    def test_a_scoped_kill_stops_only_that_scope(self):
        self.security.pull("tool", "shell-run")
        self.assertTrue(self.security.is_killed("tool", "shell-run"))
        self.assertFalse(self.security.is_killed("tool", "fs-read"))
        self.assertFalse(self.security.is_killed("provider", "openai"))

    def test_a_wildcard_kills_the_whole_scope(self):
        self.security.pull("project", "*")
        self.assertTrue(self.security.is_killed("project", "qualsiasi"))

    def test_an_unknown_scope_is_refused(self):
        with self.assertRaises(ContractValidationError):
            self.security.pull("pianeta", "*")

    def test_the_kill_survives_a_restart(self):
        self.security.pull("tool", "shell-run")
        self.store.close()
        riaperto = Store(self.path)
        try:
            self.assertTrue(riaperto.security.is_killed("tool", "shell-run"))
            self.assertEqual(
                riaperto.security.active(), [{"scope": "tool", "target": "shell-run"}]
            )
        finally:
            riaperto.close()

    def test_release_reopens(self):
        self.security.pull("tool", "shell-run")
        self.security.release("tool", "shell-run")
        self.assertFalse(self.security.is_killed("tool", "shell-run"))

    def test_the_state_is_a_versioned_contract(self):
        self.security.pull("tool", "shell-run")
        saved = self.store.contracts.get("kill-switch-state", "kill-switch")
        self.assertIsInstance(saved, KillSwitchState)
        self.assertEqual(saved.schema_version, "1.0")
        self.assertEqual(saved.active, (("tool", "shell-run"),))

    def test_dlp_blocks_a_plaintext_secret(self):
        result = self.security.check_payload({"nota": "password=hunter2"})
        self.assertTrue(result["blocked"])
        self.assertTrue(result["reasons"])

    def test_dlp_lets_a_clean_payload_through(self):
        result = self.security.check_payload({"nota": "nessun segreto qui"})
        self.assertFalse(result["blocked"])
        self.assertEqual(result["reasons"], [])

    def test_the_dlp_works_on_a_fresh_state_too(self):
        fresh = SecurityState(self.store.contracts)
        self.assertTrue(fresh.check_payload({"chiave": "api_key=abc123"})["blocked"])
