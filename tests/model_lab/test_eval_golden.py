"""T-011c: punteggio deterministico sui gruppi golden e confronto base/candidato."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ryzhuk_os.model_lab import eval_golden


class TestScoreAnswer(unittest.TestCase):
    def test_group_satisfied_by_any_alternative_case_insensitive(self) -> None:
        score = eval_golden.score_answer("Sono CINQUE le divisioni.", ["cinque|5"])
        self.assertEqual(score, 1.0)

    def test_missing_group_lowers_score_proportionally(self) -> None:
        score = eval_golden.score_answer("È una factory AI.", ["factory", "divisioni"])
        self.assertEqual(score, 0.5)

    def test_no_groups_means_full_score(self) -> None:
        self.assertEqual(eval_golden.score_answer("qualsiasi risposta", []), 1.0)

    def test_zero_groups_satisfied(self) -> None:
        score = eval_golden.score_answer(
            "risposta senza relazione", ["factory", "divisioni"]
        )
        self.assertEqual(score, 0.0)


class TestRunComparison(unittest.TestCase):
    def _golden_path(self, tmp: str) -> Path:
        rows = [
            {
                "id": "g1",
                "question": "Che cos'è X?",
                "must_include_any_of_each": ["factory"],
            },
            {
                "id": "g2",
                "question": "Chi è Y?",
                "must_include_any_of_each": ["cinque|5"],
            },
        ]
        path = Path(tmp) / "golden.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        return path

    def test_candidate_better_than_base_is_promotable(self) -> None:
        with TemporaryDirectory() as tmp:
            golden_path = self._golden_path(tmp)

            def fake_ask(model, question, *, base_url):
                if model == "base":
                    return "non lo so"
                return "è una factory con cinque divisioni"

            report = eval_golden.run_comparison(
                golden_path,
                "base",
                "candidate",
                report_dir=Path(tmp) / "reports",
                ask=fake_ask,
            )
            self.assertEqual(report["status"], "promotable")
            self.assertGreater(
                report["candidateModel"]["average"], report["baseModel"]["average"]
            )
            self.assertTrue(Path(report["reportPath"]).exists())

    def test_candidate_not_better_is_rejected_with_reason(self) -> None:
        with TemporaryDirectory() as tmp:
            golden_path = self._golden_path(tmp)

            def fake_ask(model, question, *, base_url):
                return "non lo so"

            report = eval_golden.run_comparison(
                golden_path,
                "base",
                "candidate",
                report_dir=Path(tmp) / "reports",
                ask=fake_ask,
            )
            self.assertEqual(report["status"], "rejected")
            self.assertTrue(report["reason"])


if __name__ == "__main__":
    unittest.main()
