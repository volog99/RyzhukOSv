import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.security import PolicyOutcome
from ryzhuk_os.security_controls import (
    ApprovalGate,
    KillSwitch,
    dlp,
    fail_closed_authorize,
    is_governor_prohibited,
    requires_confirmation,
)


class TestKillSwitch(unittest.TestCase):
    def test_a_global_kill_stops_everything(self):
        switch = KillSwitch()
        switch.pull("global")
        self.assertTrue(switch.is_killed("tool", "editor"))
        self.assertTrue(switch.is_killed("provider", "OpenAI"))

    def test_a_scoped_kill_stops_that_scope_only(self):
        switch = KillSwitch()
        switch.pull("tool", "deploy")
        self.assertTrue(switch.is_killed("tool", "deploy"))
        self.assertFalse(switch.is_killed("tool", "editor"))
        self.assertFalse(switch.is_killed("provider", "OpenAI"))

    def test_a_scope_wildcard_kills_the_whole_scope(self):
        switch = KillSwitch()
        switch.pull("provider")
        self.assertTrue(switch.is_killed("provider", "OpenAI"))
        self.assertTrue(switch.is_killed("provider", "Anthropic"))

    def test_release_reopens(self):
        switch = KillSwitch()
        switch.pull("tool", "deploy")
        switch.release("tool", "deploy")
        self.assertFalse(switch.is_killed("tool", "deploy"))

    def test_unknown_scopes_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            KillSwitch().pull("nonesiste")


class TestConfirmation(unittest.TestCase):
    def test_sensitive_actions_need_a_human(self):
        self.assertTrue(requires_confirmation("deploy-production"))
        self.assertTrue(requires_confirmation("payment"))
        self.assertFalse(requires_confirmation("read-file"))

    def test_approval_is_recorded_per_subject(self):
        gate = ApprovalGate()
        with self.assertRaises(ContractValidationError):
            gate.approve("read-file", "alice")
        gate.approve("deploy-production", "alice")
        self.assertTrue(gate.is_approved("deploy-production", "alice"))
        self.assertFalse(gate.is_approved("deploy-production", "bob"))


class TestGovernorLimits(unittest.TestCase):
    def test_the_governor_cannot_touch_fundamental_controls(self):
        self.assertTrue(is_governor_prohibited("modify-policy"))
        self.assertTrue(is_governor_prohibited("change-verifier"))
        self.assertTrue(is_governor_prohibited("raise-autonomy"))
        self.assertFalse(is_governor_prohibited("open-mission"))


class TestDlp(unittest.TestCase):
    def test_secrets_and_credentials_are_blocked(self):
        payload = {"prompt": "usa questo token sk-live-1234567890abcdef"}
        self.assertTrue(dlp(payload, {"MY_KEY": "sk-live-1234567890abcdef"}))

    def test_a_clean_payload_passes(self):
        self.assertEqual(
            dlp({"prompt": "scrivi una pagina"}, {"MY_KEY": "sk-abcdefghijkl"}), ()
        )


class TestAuthorization(unittest.TestCase):
    def test_deny_by_default(self):
        decision = fail_closed_authorize(
            subject="agent:1",
            action="write",
            resource="file.txt",
            correlation_id="corr-1",
        )
        self.assertEqual(decision.outcome, PolicyOutcome.DENY)
        self.assertIn("fail-closed", decision.reason)

    def test_allowlisted_actions_pass(self):
        decision = fail_closed_authorize(
            subject="agent:1",
            action="write",
            resource="file.txt",
            correlation_id="corr-1",
            allowlist=("read", "write"),
        )
        self.assertEqual(decision.outcome, PolicyOutcome.ALLOW)
        self.assertEqual(decision.reason, "allowlisted")


if __name__ == "__main__":
    unittest.main()
