import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.contracts.graph import KnowledgeEdge, KnowledgeNode
from ryzhuk_os.contracts.research import TrustLevel
from ryzhuk_os.knowledge_graph import KnowledgeGraph
from ryzhuk_os.store import Store


def node(node_id: str, kind: str, label: str) -> KnowledgeNode:
    return KnowledgeNode(
        id=node_id,
        kind=kind,
        label=label,
        provenance="test",
        trust_level=TrustLevel.PRIMARY_SOURCE,
        valid_from="2026-09-22",
    )


class TestKnowledgeGraph(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.graph = KnowledgeGraph(self.store._db, self.store._lock)

    def test_upsert_get_and_list_nodes(self):
        self.graph.upsert_node(node("n1", "model", "claude-sonnet-5"))
        self.graph.upsert_node(node("n2", "tool", "git"))
        self.assertEqual(self.graph.get_node("n1").label, "claude-sonnet-5")
        self.assertEqual([n.id for n in self.graph.nodes("tool")], ["n2"])
        self.assertEqual(len(self.graph.nodes()), 2)

    def test_link_and_neighbors(self):
        self.graph.upsert_node(node("wo", "work-order", "wo-1"))
        self.graph.upsert_node(node("art", "artifact", "art-1"))
        self.graph.link(
            KnowledgeEdge(
                id="e1",
                source="wo",
                target="art",
                relation="produced",
                provenance="test",
            )
        )
        neighbors = self.graph.neighbors("wo")
        self.assertEqual([n.id for n in neighbors], ["art"])
        self.assertEqual(self.graph.edges("wo")[0].relation, "produced")

    def test_the_graph_survives_reopening_the_store(self):
        self.graph.upsert_node(node("n1", "policy", "policy-a"))
        self.store.close()
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        graph2 = KnowledgeGraph(reopened._db, reopened._lock)
        self.assertEqual(graph2.get_node("n1").label, "policy-a")

    def test_upsert_updates_in_place(self):
        self.graph.upsert_node(node("n1", "model", "old"))
        self.graph.upsert_node(node("n1", "model", "new"))
        self.assertEqual(self.graph.get_node("n1").label, "new")
        self.assertEqual(len(self.graph.nodes("model")), 1)


if __name__ == "__main__":
    unittest.main()
