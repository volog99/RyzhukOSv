"""T-006 criterio 3 e 6: il registro costi (`cost_ledger`), un solo punto di
scrittura, append-only, e il report per gruppo."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.store import Store


def _store() -> Store:
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


class TestOneRowPerCall(unittest.TestCase):
    def test_a_priced_reply_writes_exactly_one_ledger_row(self):
        store = _store()
        store.add_message(
            "agent:1",
            "agent",
            "Dora",
            "ciao",
            agent_id="a1",
            tokens_in=100,
            tokens_out=50,
            cost_usd=0.01,
            cost_source="listino",
            provider="anthropic",
            model="claude-sonnet-5",
        )
        rows = store._rows("SELECT * FROM cost_ledger")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["provider"], "anthropic")
        self.assertEqual(rows[0]["actual_cost"], "0.01")

    def test_a_local_call_is_logged_with_zero_amount(self):
        store = _store()
        store.add_message(
            "agent:1",
            "agent",
            "Qwen",
            "ciao",
            agent_id="a1",
            tokens_in=100,
            tokens_out=50,
            cost_usd=0.0,
            cost_source="sconosciuto",
            provider="ollama",
            model="qwen3.5:9b",
        )
        rows = store._rows("SELECT * FROM cost_ledger")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actual_cost"], "0.0")

    def test_a_message_that_is_not_a_priced_ai_reply_writes_no_row(self):
        store = _store()
        store.add_message("agent:1", "user", "Tu", "ciao", agent_id="")
        store.add_message("agent:1", "tool", "Dora", "esito", agent_id="a1")
        rows = store._rows("SELECT * FROM cost_ledger")
        self.assertEqual(rows, [])

    def test_two_replies_write_two_rows(self):
        store = _store()
        for _ in range(2):
            store.add_message(
                "agent:1",
                "agent",
                "Dora",
                "ciao",
                agent_id="a1",
                cost_usd=0.01,
                cost_source="listino",
                provider="anthropic",
                model="claude-sonnet-5",
            )
        rows = store._rows("SELECT * FROM cost_ledger")
        self.assertEqual(len(rows), 2)


class TestAppendOnly(unittest.TestCase):
    def test_update_is_rejected(self):
        store = _store()
        store.add_message(
            "agent:1",
            "agent",
            "Dora",
            "ciao",
            agent_id="a1",
            cost_usd=0.01,
            cost_source="listino",
            provider="anthropic",
            model="claude-sonnet-5",
        )
        row_id = store._rows("SELECT id FROM cost_ledger")[0]["id"]
        with self.assertRaises(sqlite3.IntegrityError):
            store._db.execute(
                "UPDATE cost_ledger SET actual_cost = '99' WHERE id = ?", (row_id,)
            )

    def test_delete_is_rejected(self):
        store = _store()
        store.add_message(
            "agent:1",
            "agent",
            "Dora",
            "ciao",
            agent_id="a1",
            cost_usd=0.01,
            cost_source="listino",
            provider="anthropic",
            model="claude-sonnet-5",
        )
        row_id = store._rows("SELECT id FROM cost_ledger")[0]["id"]
        with self.assertRaises(sqlite3.IntegrityError):
            store._db.execute("DELETE FROM cost_ledger WHERE id = ?", (row_id,))


class TestCostsReport(unittest.TestCase):
    def test_groups_by_provider_and_totals_the_cost(self):
        store = _store()
        store.add_message(
            "agent:1",
            "agent",
            "Dora",
            "ciao",
            agent_id="a1",
            cost_usd=0.02,
            cost_source="listino",
            provider="anthropic",
            model="claude-sonnet-5",
        )
        store.add_message(
            "agent:1",
            "agent",
            "Qwen",
            "ciao",
            agent_id="a2",
            cost_usd=0.0,
            cost_source="sconosciuto",
            provider="ollama",
            model="qwen3.5:9b",
        )
        report = store.costs_report("provider")
        self.assertEqual(report["totalCalls"], 2)
        self.assertEqual(report["freeCalls"], 1)
        self.assertAlmostEqual(report["totalCostUsd"], 0.02, places=6)
        by_provider = {g["group"]: g for g in report["groups"]}
        self.assertIn("anthropic", by_provider)
        self.assertIn("ollama", by_provider)

    def test_an_unknown_group_falls_back_to_provider(self):
        store = _store()
        report = store.costs_report("not-a-real-group")
        self.assertEqual(report["group"], "not-a-real-group")
        self.assertEqual(report["groups"], [])


if __name__ == "__main__":
    unittest.main()
