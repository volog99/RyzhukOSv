import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.graph import KnowledgeEdge, KnowledgeNode
from ryzhuk_os.contracts.research import TrustLevel


class TestKnowledgeNode(unittest.TestCase):
    def test_requires_kind_label_and_provenance(self):
        with self.assertRaises(ContractValidationError):
            KnowledgeNode(
                id="n1",
                kind="",
                label="x",
                provenance="p",
                trust_level=TrustLevel.PRIMARY_SOURCE,
                valid_from="now",
            )

    def test_round_trip_preserves_payload_and_trust(self):
        node = KnowledgeNode(
            id="n1",
            kind="model",
            label="claude-sonnet-5",
            provenance="registry@1",
            trust_level=TrustLevel.INDEPENDENT_CONFIRMATION,
            valid_from="2026-09-22",
            payload={"provider": "Anthropic"},
        )
        restored = KnowledgeNode.from_dict(node.to_dict())
        self.assertEqual(restored, node)
        self.assertEqual(restored.payload["provider"], "Anthropic")


class TestKnowledgeEdge(unittest.TestCase):
    def test_requires_source_target_and_relation(self):
        with self.assertRaises(ContractValidationError):
            KnowledgeEdge(
                id="e1", source="n1", target="", relation="uses", provenance="p"
            )

    def test_round_trip(self):
        edge = KnowledgeEdge(
            id="e1",
            source="n1",
            target="n2",
            relation="depends_on",
            provenance="graph@1",
        )
        self.assertEqual(KnowledgeEdge.from_dict(edge.to_dict()), edge)


if __name__ == "__main__":
    unittest.main()
