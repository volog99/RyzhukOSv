"""T-043a, passi a-b: set di prova per ruolo e valutazione deterministica.

Nessuna chiamata di rete: `ask` ed embedder sono finti e iniettati."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ryzhuk_os import local_model_profile as lmp  # noqa: E402
from ryzhuk_os import local_team, role_eval  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _answer_for(row: dict, groups: int | None = None) -> str:
    """Una risposta che soddisfa i primi `groups` gruppi (tutti se None)."""
    picked = row["must_include_any_of_each"][:groups]
    return " ".join(g.split("|")[0].strip() for g in picked)


def _make_profile(tmp: Path, **overrides) -> dict:
    data = {
        "id": "qwen2-5-coder-7b",
        "ollama_tag": "qwen2.5-coder:7b",
        "enabled": True,
        "roles": {"assigned": ["code", "router", "embedding", "vision"]},
        "generation": {},
        "limits": {},
    }
    data.update(overrides)
    return lmp.save_profile(data, dest_dir=tmp / "profiles")


class SetsCase(unittest.TestCase):
    """Criterio 1: ogni set carica, ha almeno 12 voci, ogni voce e' valida."""

    def test_code_set(self):
        rows = role_eval.load_set("code")
        self.assertGreaterEqual(len(rows), 12)
        self.assertEqual(role_eval.validate_rows("code", rows), [])
        for row in rows:  # niente file o simboli inventati
            text = (ROOT / row["source"]).read_text(encoding="utf-8")
            self.assertIn(row["symbol"], text, row["id"])

    def test_eval_set_id_ignores_line_endings(self):
        raw = role_eval.set_path("code").read_bytes().replace(b"\r\n", b"\n")
        with tempfile.TemporaryDirectory() as tmp:
            lf, crlf, other = (Path(tmp) / n for n in ("lf", "crlf", "other"))
            for directory, data in (
                (lf, raw),
                (crlf, raw.replace(b"\n", b"\r\n")),
                (other, raw + b'{"id": "extra"}\n'),
            ):
                directory.mkdir()
                (directory / "code.jsonl").write_bytes(data)
            self.assertEqual(
                role_eval.eval_set_id("code", lf), role_eval.eval_set_id("code", crlf)
            )
            self.assertEqual(
                role_eval.eval_set_id("code", lf), role_eval.eval_set_id("code")
            )
            self.assertNotEqual(
                role_eval.eval_set_id("code", lf), role_eval.eval_set_id("code", other)
            )

    def test_router_set_matches_local_team(self):
        rows = role_eval.load_set("router")
        self.assertGreaterEqual(len(rows), 12)
        self.assertEqual(role_eval.validate_rows("router", rows), [])
        team_roles = {r for entry in local_team.INITIAL_TEAM for r in entry["roles"]}
        for row in rows:
            truth = row["truth"]
            self.assertEqual(
                row["must_include_any_of_each"], [truth["value"]], row["id"]
            )
            if truth["kind"] == "alias":
                self.assertEqual(
                    local_team.ROLE_FALLBACK_ALIAS[truth["role"]], truth["value"]
                )
            else:
                valid = (
                    team_roles | set(local_team.ROLE_FALLBACK_ALIAS) | {"local_setter"}
                )
                self.assertIn(truth["value"], valid)

    def test_embedding_set_uses_real_doc_sentences(self):
        rows = role_eval.load_set("embedding")
        docs, queries = role_eval._embedding_parts(rows)
        self.assertGreaterEqual(len(queries), 12)
        self.assertEqual(role_eval.validate_rows("embedding", rows), [])
        for doc in docs:
            source = ROOT / doc["source"]
            self.assertTrue(source.is_file(), doc["source"])
            self.assertIn(
                doc["text"], _norm(source.read_text(encoding="utf-8")), doc["id"]
            )

    def test_vision_is_schema_only_and_declared_blocked(self):
        jsonschema.Draft202012Validator.check_schema(role_eval.vision_schema())
        self.assertEqual(role_eval.load_set("vision"), [])
        self.assertEqual(role_eval.eval_set_id("vision"), "roles/vision@none")
        with tempfile.TemporaryDirectory() as tmp:
            _make_profile(Path(tmp))
            report = role_eval.run_role_eval(
                "qwen2-5-coder-7b",
                "vision",
                dest_dir=Path(tmp) / "profiles",
                reports_dir=Path(tmp) / "reports",
                ask=lambda *a, **k: self.fail(
                    "vision bloccata: nessuna chiamata a ask"
                ),
            )
        self.assertEqual(report["status"], "blocked_need_context")
        self.assertIsNone(report["average"])
        self.assertIn("non", report["reason"])

    def test_invalid_rows_are_reported(self):
        bad = [
            {"id": "a", "question": "", "must_include_any_of_each": []},
            {"id": "a", "question": "x", "must_include_any_of_each": ["ok"]},
        ]
        errors = role_eval.validate_rows("code", bad)
        self.assertTrue(any("'question' vuota" in e for e in errors))
        self.assertTrue(any("id ripetuto" in e for e in errors))

    def test_unknown_role_rejected(self):
        with self.assertRaises(role_eval.RoleEvalError):
            role_eval.load_set("general")


class ScoringCase(unittest.TestCase):
    """Criterio 2 (parole chiave) e 3 (richiamo@k)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        _make_profile(self.tmp)

    def _run(self, role: str, **kwargs) -> dict:
        return role_eval.run_role_eval(
            "qwen2-5-coder-7b",
            role,
            dest_dir=self.tmp / "profiles",
            reports_dir=self.tmp / "reports",
            **kwargs,
        )

    def _ask_map(self, role: str, groups: int | None = None):
        by_question = {r["question"]: r for r in role_eval.load_set(role)}
        return lambda model, question, **_kw: _answer_for(by_question[question], groups)

    def test_perfect_ask_scores_one(self):
        for role in ("code", "router"):
            report = self._run(role, ask=self._ask_map(role))
            self.assertEqual(report["average"], 1.0, role)
            self.assertEqual(report["status"], "completed")

    def test_empty_ask_scores_zero(self):
        for role in ("code", "router"):
            self.assertEqual(
                self._run(role, ask=lambda *a, **k: "")["average"], 0.0, role
            )

    def test_partial_ask_scores_expected_fraction(self):
        rows = role_eval.load_set("code")
        expected = sum(1 / len(r["must_include_any_of_each"]) for r in rows) / len(rows)
        report = self._run("code", ask=self._ask_map("code", groups=1))
        self.assertAlmostEqual(report["average"], round(expected, 4), places=4)
        self.assertLess(report["average"], 1.0)
        self.assertGreater(report["average"], 0.0)

    def test_report_content_and_file(self):
        report = self._run("router", ask=self._ask_map("router"))
        self.assertEqual(role_eval.validate_report(report), [])
        self.assertEqual(report["model"], "qwen2.5-coder:7b")
        self.assertEqual(report["role"], "router")
        self.assertEqual(report["profileRevision"], 1)
        self.assertEqual(report["evalSetId"], role_eval.eval_set_id("router"))
        self.assertEqual(len(report["details"]), len(role_eval.load_set("router")))
        self.assertIn("generatedAt", report)
        self.assertGreaterEqual(report["durationSeconds"], 0)
        path = Path(report["reportPath"])
        self.assertTrue(path.is_file())
        self.assertEqual(
            role_eval.latest_report_path(
                "qwen2-5-coder-7b", "router", self.tmp / "reports"
            ),
            path,
        )
        self.assertEqual(role_eval.read_report(path)["average"], 1.0)

    def test_unknown_profile(self):
        with self.assertRaises(role_eval.RoleEvalError):
            role_eval.run_role_eval(
                "nope", "code", dest_dir=self.tmp / "profiles", ask=lambda *a, **k: ""
            )

    # -- embedding: embedder finto deterministico
    @staticmethod
    def _oracle_embedder():
        """Un vettore one-hot per documento; la query e' la somma dei rilevanti."""
        rows = role_eval.load_set("embedding")
        docs, queries = role_eval._embedding_parts(rows)
        index = {d["id"]: n for n, d in enumerate(docs)}
        table: dict[str, list[float]] = {}
        for doc in docs:
            vec = [0.0] * len(docs)
            vec[index[doc["id"]]] = 1.0
            table[doc["text"]] = vec
        for query in queries:
            vec = [0.0] * len(docs)
            for rel in query["relevant"]:
                vec[index[rel]] = 1.0
            table[query["query"]] = vec
        return table, queries

    def test_recall_perfect_embedder(self):
        table, _queries = self._oracle_embedder()
        report = self._run("embedding", embedder=lambda text: table[text])
        self.assertEqual(report["average"], 1.0)
        self.assertEqual(report["metric"], "recall_at_k")
        self.assertEqual(report["k"], role_eval.DEFAULT_K)

    def test_recall_dead_embedder_scores_zero(self):
        table, queries = self._oracle_embedder()
        dead = {q["query"] for q in queries}
        report = self._run(
            "embedding", embedder=lambda t: None if t in dead else table[t]
        )
        self.assertEqual(report["average"], 0.0)

    def test_recall_partial_and_k_matters(self):
        table, queries = self._oracle_embedder()
        # meta delle query senza vettore
        half = {q["query"] for q in queries[::2]}
        report = self._run(
            "embedding", embedder=lambda t: None if t in half else table[t]
        )
        found = sum(1 for q in queries if q["query"] not in half)
        # q18 ha 2 rilevanti, entrambi nei primi k con l'oracolo: frazione pura
        # = trovate/tot
        self.assertAlmostEqual(
            report["average"], round(found / len(queries), 4), places=4
        )

    def test_recall_at_k_uses_k(self):
        rows = [
            {"type": "doc", "id": "a", "source": "x", "text": "aaa"},
            {"type": "doc", "id": "b", "source": "x", "text": "bbb"},
            {"type": "query", "id": "q", "query": "qqq", "relevant": ["b"], "k": 1},
        ]
        vec = {"aaa": [1.0, 0.0], "bbb": [0.6, 0.8], "qqq": [1.0, 0.1]}
        result = role_eval.evaluate_embedding("m", rows, lambda t: vec[t])
        self.assertEqual(result["average"], 0.0)  # a e' piu' vicino, k=1
        rows[2]["k"] = 2
        self.assertEqual(
            role_eval.evaluate_embedding("m", rows, lambda t: vec[t])["average"], 1.0
        )

    def test_default_embedder_is_deterministic_and_offline(self):
        from ryzhuk_os import embeddings

        rows = role_eval.load_set("embedding")
        first = role_eval.evaluate_embedding("m", rows, embeddings._hashed)
        second = role_eval.evaluate_embedding("m", rows, embeddings._hashed)
        self.assertEqual(first, second)

    # -- vision con set e immagine finti (struttura e punteggio per kind)
    def test_vision_scores_by_kind(self):
        sets = self.tmp / "sets"
        sets.mkdir()
        images = self.tmp / "img"
        images.mkdir()
        (images / "t.png").write_bytes(b"x")
        (images / "p.png").write_bytes(b"x")
        rows = [
            {
                "id": "v1",
                "role": "vision",
                "kind": "tavola",
                "image": "img/t.png",
                "question": "cosa vedi?",
                "must_include_any_of_each": ["barra"],
            },
            {
                "id": "v2",
                "role": "vision",
                "kind": "pagina",
                "image": "img/p.png",
                "question": "cosa vedi?",
                "must_include_any_of_each": ["testata", "menu"],
            },
        ]
        (sets / "vision.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows), encoding="utf-8"
        )
        for row in rows:
            jsonschema.validate(row, role_eval.vision_schema())

        def ask(model, question, *, base_url, images):
            return "una barra" if images[0].endswith("t.png") else "il menu"

        report = self._run("vision", ask=ask, sets_dir=sets, repo_root=self.tmp)
        self.assertEqual(report["byKind"], {"tavola": 1.0, "pagina": 0.5})
        self.assertEqual(report["average"], 0.75)
        self.assertEqual(role_eval.validate_report(report), [])
        (images / "p.png").unlink()
        with self.assertRaises(role_eval.RoleEvalError):
            self._run("vision", ask=ask, sets_dir=sets, repo_root=self.tmp)


if __name__ == "__main__":
    unittest.main()
