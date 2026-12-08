import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "ryzhuk_os" / "web" / "index.html").read_text(
    encoding="utf-8"
)


class TestAccessibility(unittest.TestCase):
    def test_the_page_declares_its_language(self):
        self.assertIn('<html lang="it">', HTML)

    def test_the_cognitive_view_controls_have_aria_labels(self):
        self.assertIn('aria-label="comando"', HTML)
        self.assertIn('aria-label="esegui comando"', HTML)
        self.assertIn('aria-label="approva"', HTML)

    def test_the_data_center_view_controls_have_aria_labels(self):
        self.assertIn('aria-label="identificativo evento"', HTML)
        self.assertIn('aria-label="testo evento"', HTML)
        self.assertIn('aria-label="cattura evento"', HTML)

    def test_buttons_declare_their_type(self):
        self.assertIn('type="button"', HTML)

    def test_the_shell_declares_responsive_operability_rules(self):
        self.assertIn(".schede{display:flex", HTML)
        self.assertIn("overflow-x:auto", HTML)
        self.assertIn("@media (max-width:700px)", HTML)
        self.assertIn("#paginaCorpo{overflow:auto}", HTML)
        self.assertIn(".topbar{height:auto", HTML)


if __name__ == "__main__":
    unittest.main()
