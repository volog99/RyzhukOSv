"""T-018c2 requisito 5: la sotto-vista «Errori e correzioni» dentro il
pannello Code Memory della plancia. Nello stile di `test_code_memory_page.py`."""

from __future__ import annotations

import unittest
from pathlib import Path

PAGE = (
    Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
).read_text(encoding="utf-8")


def _failure_memory_panel() -> str:
    return PAGE.split("async function failureMemoryPanel()", 1)[1].split(
        "\nasync function ", 1
    )[0]


def _fm_scheda() -> str:
    return PAGE.split("async function fmScheda(", 1)[1].split("\nasync function ", 1)[0]


class TestFailureMemoryPanelIsReachableFromCodeMemory(unittest.TestCase):
    def test_the_code_memory_panel_opens_it(self):
        self.assertIn('id="fmBtn"', PAGE)
        self.assertIn("failureMemoryPanel()", PAGE)


class TestFailureMemoryPanelSearch(unittest.TestCase):
    def test_panel_has_a_search_box_and_a_status_filter(self):
        panel = _failure_memory_panel()
        self.assertIn('id="fmQ"', panel)
        self.assertIn('id="fmStatus"', panel)

    def test_panel_reads_the_failures_endpoint(self):
        panel = _failure_memory_panel()
        self.assertIn("/api/failures?", panel)

    def test_every_field_rendered_goes_through_esc(self):
        panel = _failure_memory_panel()
        self.assertIn("esc(e.id)", panel)
        self.assertIn("esc(e.status)", panel)
        self.assertIn("esc(e.symptoms)", panel)

    def test_results_are_clickable_into_a_detail_card(self):
        panel = _failure_memory_panel()
        self.assertIn("data-fm=", panel)
        self.assertIn("fmScheda(", panel)


class TestFailureMemoryCard(unittest.TestCase):
    def test_card_shows_the_structured_fields_escaped(self):
        scheda = _fm_scheda()
        for field in (
            "entry.symptoms",
            "entry.rootCause",
            "entry.solution",
            "entry.prevention",
        ):
            self.assertIn(f"esc({field})", scheda)

    def test_card_can_record_an_occurrence_and_mark_solved(self):
        scheda = _fm_scheda()
        self.assertIn("/occurrence", scheda)
        self.assertIn("status: 'solved'", scheda)


if __name__ == "__main__":
    unittest.main()
