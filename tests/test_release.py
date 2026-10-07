import unittest

from ryzhuk_os.model_gateway import Gateway
from ryzhuk_os.model_routing import FreePolicy, RouteRequest, route
from ryzhuk_os.release import release_ready
from ryzhuk_os.security_controls import KillSwitch
from ryzhuk_os.web_quality import assess


def green_quality():
    return assess(
        source_text="codice pulito",
        dependencies=("fastapi",),
        allowed_dependencies=("fastapi",),
        metrics={"lcpMs": 1800.0, "inpMs": 120.0, "cls": 0.05},
        staging_ok=True,
    )


class TestReleaseChecklist(unittest.TestCase):
    def test_a_clean_release_is_ready(self):
        decision = release_ready(quality=green_quality(), version="1.15.0")
        self.assertTrue(decision.ready)
        self.assertEqual(decision.blockers, ())

    def test_a_failing_gate_blocks_the_release(self):
        failing = assess(
            source_text="chiave sk-live-1234567890", secrets={"K": "sk-live-1234567890"}
        )
        decision = release_ready(quality=failing, version="1.15.0")
        self.assertFalse(decision.ready)
        self.assertIn("quality-gate", [check.name for check in decision.blockers])

    def test_open_failures_block_the_release(self):
        decision = release_ready(
            quality=green_quality(), failures=("wo-1",), version="1.15.0"
        )
        self.assertIn("no-failures", [check.name for check in decision.blockers])

    def test_an_active_kill_switch_blocks_the_release(self):
        switch = KillSwitch()
        switch.pull("tool", "deploy")
        decision = release_ready(
            quality=green_quality(), kill_switch=switch, version="1.15.0"
        )
        self.assertIn("kill-switch", [check.name for check in decision.blockers])

    def test_a_secret_in_the_payload_blocks_the_release(self):
        payload = {"releaseNotes": "usa sk-live-1234567890abcdef"}
        decision = release_ready(
            quality=green_quality(),
            payload=payload,
            secrets={"MY_KEY": "sk-live-1234567890abcdef"},
            version="1.15.0",
        )
        self.assertIn("no-secrets", [check.name for check in decision.blockers])

    def test_an_invalid_version_blocks_the_release(self):
        decision = release_ready(quality=green_quality(), version="abc")
        self.assertIn("version", [check.name for check in decision.blockers])


class TestProviderScenarios(unittest.TestCase):
    def test_without_providers_the_gateway_stays_offline(self):
        gateway = Gateway(environ={})
        self.assertEqual(gateway.ready_providers(), ("Ollama",))

    def test_with_providers_the_routing_picks_a_ready_model(self):
        decision = route(
            RouteRequest(
                alias="coding-strong", role="Backend", free_policy=FreePolicy.PAID_ONLY
            ),
            ready=("OpenAI", "Anthropic", "DeepSeek", "OpenRouter"),
        )
        self.assertEqual(decision.chosen_id, "gpt-5.6-terra")
        self.assertEqual(decision.provider, "OpenAI")


if __name__ == "__main__":
    unittest.main()
