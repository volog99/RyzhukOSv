"""T-009 requisito 6: la sezione «Code Memory» della plancia.

Nello stile di `test_compute_control_center.py`: si legge `index.html` e si
verifica che il pannello esponga davvero ricerca, filtri, scheda del pezzo,
promozione/deprecazione con conferma e registrazione d'uso.
"""

from __future__ import annotations

import unittest
from pathlib import Path

PAGE = (
    Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
).read_text(encoding="utf-8")


def _code_memory_panel() -> str:
    return PAGE.split("async function codeMemoryPanel()", 1)[1].split(
        "\nasync function ", 1
    )[0]


def _cm_scheda() -> str:
    return PAGE.split("async function cmScheda(", 1)[1].split("\nasync function ", 1)[0]


class TestCodeMemoryPanelIsReachable(unittest.TestCase):
    def test_the_code_search_page_opens_it(self):
        self.assertIn("codeMemBtn", PAGE)
        self.assertIn("codeMemoryPanel()", PAGE)


class TestCodeMemoryPanelSearch(unittest.TestCase):
    def test_panel_has_a_search_box(self):
        panel = _code_memory_panel()
        self.assertIn('id="cmQ"', panel)

    def test_panel_reads_the_search_endpoint(self):
        panel = _code_memory_panel()
        self.assertIn("/api/code-memory/pieces?", panel)

    def test_panel_has_the_four_required_filters(self):
        panel = _code_memory_panel()
        self.assertIn('id="cmType"', panel)  # tipo
        self.assertIn('id="cmScope"', panel)  # area
        self.assertIn('id="cmStatus"', panel)  # stato
        self.assertIn('id="cmStack"', panel)  # stack

    def test_results_show_the_ranking_score(self):
        panel = _code_memory_panel()
        self.assertIn("r.score", panel)

    def test_results_are_clickable_into_a_detail_card(self):
        panel = _code_memory_panel()
        self.assertIn("data-cm=", panel)
        self.assertIn("cmScheda(", panel)


class TestCodeMemoryPieceCard(unittest.TestCase):
    def test_card_shows_when_to_use_and_when_not_to_use(self):
        scheda = _cm_scheda()
        self.assertIn("whenToUse", scheda)
        self.assertIn("whenNotToUse", scheda)

    def test_card_shows_required_tests(self):
        scheda = _cm_scheda()
        self.assertIn("tests", scheda)

    def test_card_shows_files_with_their_path(self):
        scheda = _cm_scheda()
        self.assertIn("files", scheda)


class TestCodeMemoryLifecycleActions(unittest.TestCase):
    def test_reindex_button_calls_the_reindex_route(self):
        panel = _code_memory_panel()
        self.assertIn("cmReindex", panel)
        self.assertIn("/api/code-memory/reindex", panel)

    def test_promote_button_confirms_before_acting(self):
        scheda = _cm_scheda()
        self.assertIn("cmPromuovi", scheda)
        promote = scheda.split("$('cmPromuovi').onclick", 1)[1].split("};", 1)[0]
        self.assertIn("confirm(", promote)
        self.assertIn("status: 'approved'", promote)

    def test_deprecate_button_confirms_before_acting(self):
        scheda = _cm_scheda()
        self.assertIn("cmDeprecare", scheda)
        deprecate = scheda.split("$('cmDeprecare').onclick", 1)[1].split("};", 1)[0]
        self.assertIn("confirm(", deprecate)
        self.assertIn("status: 'deprecated'", deprecate)

    def test_usage_is_recorded_through_the_usage_route(self):
        scheda = _cm_scheda()
        self.assertIn("/api/code-memory/pieces/", scheda)
        self.assertIn("/usage", scheda)
        self.assertIn("reuseAgain", scheda)


class TestCodeMemoryRootField(unittest.TestCase):
    def test_panel_reads_and_writes_the_root_through_the_existing_settings_route(self):
        panel = _code_memory_panel()
        self.assertIn('id="cmRootInput"', panel)
        self.assertIn("code_memory_root", panel)
        self.assertIn("/api/settings", panel)


class TestCodeMemoryTextIsItalian(unittest.TestCase):
    def test_labels_are_in_italian(self):
        panel = _code_memory_panel()
        scheda = _cm_scheda()
        for word in (
            "reindicizza",
            "salva radice",
            "quando usarlo",
            "promuovi",
            "depreca",
        ):
            with self.subTest(word=word):
                self.assertIn(word, panel + scheda)


if __name__ == "__main__":
    unittest.main()
