import unittest

from ryzhuk_os.lineage import LineageGraph
from ryzhuk_os.vault import EventVault


class TestEventVault(unittest.TestCase):
    def test_append_and_verify(self):
        vault = EventVault()
        vault.append({"event_id": "e1", "text": "primo"})
        vault.append({"event_id": "e2", "text": "secondo"})
        self.assertTrue(vault.verify())
        self.assertEqual(vault.size(), 2)

    def test_duplicate_event_id_is_idempotent(self):
        vault = EventVault()
        vault.append({"event_id": "e1", "text": "primo"})
        vault.append({"event_id": "e1", "text": "primo"})
        self.assertEqual(vault.size(), 1)

    def test_tampering_is_detected(self):
        vault = EventVault()
        vault.append({"event_id": "e1", "text": "primo"})
        vault._events[0]["text"] = "manomesso"
        self.assertFalse(vault.verify())


class TestLineage(unittest.TestCase):
    def setUp(self):
        self.graph = LineageGraph()
        self.graph.link("modello", "adapter", "derived_from")
        self.graph.link("adapter", "dataset", "trained_on")
        self.graph.link("dataset", "record", "built_from")
        self.graph.link("record", "evento", "normalized_from")

    def test_reaches_walks_the_full_chain(self):
        self.assertTrue(self.graph.reaches("modello", "evento"))
        self.assertTrue(self.graph.reaches("modello", "dataset"))

    def test_a_missing_node_does_not_reach(self):
        self.assertFalse(self.graph.reaches("modello", "fantasma"))

    def test_ancestors_lists_all_upstream_nodes(self):
        ancestors = self.graph.ancestors("modello")
        self.assertIn("evento", ancestors)
        self.assertIn("dataset", ancestors)


if __name__ == "__main__":
    unittest.main()
