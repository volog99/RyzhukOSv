import unittest

from ryzhuk_os.onboarding import diagnose, report, steps_for


class TestOnboarding(unittest.TestCase):
    def test_without_keys_the_system_is_still_ready_through_local(self):
        onboarding = report()
        self.assertTrue(onboarding.ready)
        self.assertIn("OPENAI_API_KEY", onboarding.missing_keys)
        step_ids = {step.id for step in onboarding.steps}
        self.assertIn("offices", step_ids)
        self.assertIn("providers-ready", step_ids)

    def test_a_present_key_completes_that_provider_step(self):
        from ryzhuk_os.model_gateway import Gateway

        steps = steps_for(Gateway(environ={"OPENAI_API_KEY": "sk-1234567890"}))
        openai = next(step for step in steps if step.id == "provider-openai")
        self.assertTrue(openai.done)
        self.assertIn("chiave presente", openai.detail)

    def test_missing_keys_list_only_the_unconfigured_ones(self):
        from ryzhuk_os.model_gateway import Gateway

        onboarding = report(Gateway(environ={"OPENAI_API_KEY": "sk-1234567890"}))
        self.assertNotIn("OPENAI_API_KEY", onboarding.missing_keys)
        self.assertIn("ANTHROPIC_API_KEY", onboarding.missing_keys)

    def test_offices_are_always_present(self):
        steps = steps_for()
        offices = next(step for step in steps if step.id == "offices")
        self.assertTrue(offices.done)
        self.assertIn("uffici", offices.detail)

    def test_diagnose_answers_known_issues_and_falls_back(self):
        self.assertIn("Ollama", diagnose("provider-not-ready"))
        self.assertEqual(
            diagnose("cosa-misteriosa"),
            "Problema non riconosciuto: controlla il registro degli eventi.",
        )


if __name__ == "__main__":
    unittest.main()
