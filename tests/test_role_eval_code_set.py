"""T-043d: il set di prova del ruolo `code` porta il sorgente nel prompt.

Ogni voce ha una sola risposta verificabile; i frammenti sono estratti dal repository
(salvo le righe mutate dichiarate) e le risposte dei tipi `output`/`tipo` sono state
ottenute eseguendo davvero il codice (`derivedBy`)."""

from __future__ import annotations

import shlex
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ryzhuk_os import role_eval  # noqa: E402
from ryzhuk_os.model_lab.eval_golden import score_answer  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("output", "bug", "completa", "tipo")


def _source(row: dict) -> str:
    return (ROOT / row["source"]).read_text(encoding="utf-8").replace("\r\n", "\n")


class CodeSetCase(unittest.TestCase):
    rows: list[dict]

    @classmethod
    def setUpClass(cls):
        cls.rows = role_eval.load_set("code")

    def test_size_kinds_and_schema(self):
        self.assertGreaterEqual(len(self.rows), 24)
        self.assertEqual(role_eval.validate_rows("code", self.rows), [])
        counts = Counter(r["kind"] for r in self.rows)
        self.assertEqual(set(counts), set(KINDS))
        for kind in KINDS:
            self.assertGreaterEqual(counts[kind], 5, kind)

    def test_prompt_has_code_and_instruction(self):
        for row in self.rows:
            question = row["question"]
            self.assertIn("```python", question, row["id"])
            self.assertIn(row["fragment"], question, row["id"])
            if row["kind"] != "bug":
                self.assertIn("Rispondi solo con", question, row["id"])
            self.assertIn("senza spiegazioni", question, row["id"])
            for field in ("groundTruth", "derivedBy", "wrongExample", "kind"):
                self.assertTrue(
                    str(row.get(field) or "").strip(), f"{row['id']}: {field}"
                )

    def test_bug_questions_ask_for_the_wrong_line(self):
        bugs = [r for r in self.rows if r["kind"] == "bug"]
        self.assertTrue(bugs)
        for row in bugs:
            self.assertIn("SBAGLIATA", row["question"], row["id"])
            self.assertIn("senza correggerla", row["question"], row["id"])

    def test_scoring_ground_truth_empty_and_wrong(self):
        for row in self.rows:
            groups = row["must_include_any_of_each"]
            self.assertEqual(score_answer(row["groundTruth"], groups), 1.0, row["id"])
            self.assertEqual(score_answer("", groups), 0.0, row["id"])
            self.assertLess(score_answer(row["wrongExample"], groups), 1.0, row["id"])

    def test_fragments_match_repository_source(self):
        for row in self.rows:
            fragment, source = row["fragment"], _source(row)
            self.assertIn(row["symbol"], source, row["id"])
            if row["kind"] == "bug":
                mutation = row["mutation"]
                lines = fragment.split("\n")
                self.assertEqual(
                    lines[mutation["line"] - 1], mutation["mutated"], row["id"]
                )
                self.assertNotEqual(
                    mutation["original"], mutation["mutated"], row["id"]
                )
                self.assertEqual(
                    row["groundTruth"], mutation["mutated"].strip(), row["id"]
                )
                lines[mutation["line"] - 1] = mutation["original"]
                fragment = "\n".join(lines)  # ripristina l'unica riga mutata
            elif row["kind"] == "completa":
                self.assertEqual(fragment.count("____"), 1, row["id"])
                fragment = fragment.replace("____", row["groundTruth"])
            else:
                self.assertNotIn("mutation", row, row["id"])
            self.assertIn(fragment, source, row["id"])

    def test_no_alternative_shorter_than_three_chars(self):
        for row in self.rows:
            for group in row["must_include_any_of_each"]:
                for alt in group.split("|"):
                    self.assertGreaterEqual(
                        len(alt.strip()), 3, f"{row['id']}: {alt!r}"
                    )

    def test_bug_key_points_only_at_mutated_line(self):
        for row in self.rows:
            if row["kind"] != "bug":
                continue
            key = row["must_include_any_of_each"][0].lower()
            lines = row["fragment"].split("\n")
            self.assertEqual(
                [i for i, ln in enumerate(lines) if key in ln.lower()],
                [row["mutation"]["line"] - 1],
                row["id"],
            )
            self.assertNotIn(key, row["mutation"]["original"].lower(), row["id"])

    def test_derived_answers_are_reproducible(self):
        derived = [r for r in self.rows if r["kind"] in ("output", "tipo")]
        self.assertGreaterEqual(len(derived), 10)
        for row in derived:
            argv = shlex.split(row["derivedBy"])
            self.assertEqual(argv[:2], ["python", "-c"], row["id"])
            argv[0] = sys.executable
            done = subprocess.run(
                argv, cwd=ROOT, capture_output=True, text=True, timeout=60
            )
            self.assertEqual(done.returncode, 0, f"{row['id']}: {done.stderr}")
            self.assertEqual(done.stdout.strip(), row["groundTruth"], row["id"])
            # il codice eseguito e' quello mostrato nel prompt
            self.assertIn(row["call"], row["question"], row["id"])
            self.assertIn(row["call"], row["derivedBy"], row["id"])

    def test_eval_set_id_follows_content(self):
        self.assertRegex(role_eval.eval_set_id("code"), r"^roles/code@[0-9a-f]{12}$")
        # impronta del vecchio set (e96839b, 15 voci): il set nuovo deve avere
        # un'altra
        self.assertNotEqual(role_eval.eval_set_id("code"), "roles/code@227603ac7a6c")


if __name__ == "__main__":
    unittest.main()
