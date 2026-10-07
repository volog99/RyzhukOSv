import unittest

from ryzhuk_os.prompt_studio import build, list_templates


class TestPromptStudio(unittest.TestCase):
    def test_the_library_lists_every_template_with_its_variables(self):
        found = {t["name"]: t for t in list_templates()}
        self.assertIn("supporto", found)
        self.assertIn("DOMANDA", found["supporto"]["variables"])
        self.assertIn("CODICE", found["revisione"]["variables"])

    def test_build_fills_the_variables(self):
        text = build(
            "supporto", {"AGENT_NAME": "Dora", "DOMANDA": "dov'è il mio ordine?"}
        )
        self.assertIn("Dora", text)
        self.assertIn("dov'è il mio ordine?", text)
        self.assertNotIn("{{", text)

    def test_build_leaves_unknown_variables_intact(self):
        text = build("supporto", {"AGENT_NAME": "Dora"})
        self.assertIn("Dora", text)
        self.assertIn("{{DOMANDA}}", text)

    def test_an_unknown_template_is_refused(self):
        with self.assertRaises(KeyError):
            build("sconosciuto", {})

    def test_a_template_without_context_keeps_its_placeholders(self):
        text = build("sintesi", {})
        self.assertIn("{{TESTO}}", text)


if __name__ == "__main__":
    unittest.main()
