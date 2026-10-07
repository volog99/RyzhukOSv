"""T-018a1: `ryzhuk_os.context_builder` (RFC-009 §3.3) — funzione pura, senza
sqlite ne' indici veri: le 4 fonti sono iniettate come stub deterministici.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ryzhuk_os.context_builder import ContextSources, build_context  # noqa: E402

FILES = [
    {
        "path": "a.py",
        "line": 1,
        "kind": "def",
        "name": "foo",
        "snippet": "def foo(): pass",
    },
    {
        "path": "b.py",
        "line": 2,
        "kind": "def",
        "name": "bar",
        "snippet": "def bar(): pass",
    },
]
MEMORIES = [
    {"id": "m1", "level": "project", "scopeId": "p1", "text": "decisione presa"},
    {"id": "m2", "level": "project", "scopeId": "p1", "text": "vincolo noto"},
]
TOOLS = ["skill-uno", "skill-due"]


def _sources(knowledge_text: str = "CONOSCENZA: nota rilevante") -> ContextSources:
    return ContextSources(
        search_files=lambda q, k: list(FILES[:k]),
        search_knowledge=lambda q, k: knowledge_text,
        recall_memories=lambda level, scope, k: list(MEMORIES[:k]),
        list_tools=lambda: list(TOOLS),
    )


class TestBuildContext(unittest.TestCase):
    def test_output_has_all_the_required_fields(self):
        result = build_context(
            "come funziona il routing?", _sources(), memory_scopes=[("project", "p1")]
        )
        for field in (
            "system_context",
            "task_context",
            "relevant_files",
            "relevant_memories",
            "tool_set",
            "constraints",
            "excluded_context",
            "token_budget",
        ):
            self.assertIn(field, result)
        self.assertIn("max", result["token_budget"])
        self.assertIn("used_estimate", result["token_budget"])

    def test_used_estimate_never_exceeds_max(self):
        for budget in (0, 1, 5, 20, 4000):
            result = build_context(
                "domanda",
                _sources(),
                memory_scopes=[("project", "p1")],
                token_budget_max=budget,
            )
            self.assertLessEqual(result["token_budget"]["used_estimate"], budget)

    def test_small_budget_excludes_and_explains(self):
        result = build_context(
            "domanda",
            _sources(),
            memory_scopes=[("project", "p1")],
            token_budget_max=10,
        )
        self.assertGreater(len(result["excluded_context"]), 0)
        for item in result["excluded_context"]:
            self.assertIn("item", item)
            self.assertIn("reason", item)
            self.assertTrue(item["reason"])

    def test_two_identical_calls_are_deterministic(self):
        first = build_context("domanda", _sources(), memory_scopes=[("project", "p1")])
        second = build_context("domanda", _sources(), memory_scopes=[("project", "p1")])
        self.assertEqual(first["relevant_files"], second["relevant_files"])
        self.assertEqual(first["relevant_memories"], second["relevant_memories"])
        self.assertEqual(first, second)

    def test_relevant_memories_are_scoped_to_the_input_pairs_only(self):
        calls: list[tuple[str, str]] = []

        def _recall(level, scope, k):
            calls.append((level, scope))
            return MEMORIES if (level, scope) == ("project", "p1") else []

        sources = ContextSources(
            search_files=lambda q, k: [],
            search_knowledge=lambda q, k: "",
            recall_memories=_recall,
            list_tools=lambda: [],
        )
        result = build_context(
            "domanda", sources, memory_scopes=[("project", "p1"), ("personal", "u9")]
        )
        self.assertEqual(set(calls), {("project", "p1"), ("personal", "u9")})
        self.assertEqual(len(result["relevant_memories"]), len(MEMORIES))

    def test_no_query_skips_files_and_knowledge_but_keeps_the_rest(self):
        result = build_context("   ", _sources(), memory_scopes=[("project", "p1")])
        self.assertEqual(result["relevant_files"], [])
        self.assertNotIn("CONOSCENZA", result["task_context"])
        self.assertEqual(result["tool_set"], TOOLS)


if __name__ == "__main__":
    unittest.main()
