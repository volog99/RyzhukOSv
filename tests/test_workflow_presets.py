import unittest

from ryzhuk_os.workflows import InvalidGraph, list_presets, validate


def _graph(**overrides):
    graph = {"nodes": [{"id": "a", "type": "agent", "agentId": "agente"}], "edges": []}
    graph.update(overrides)
    return graph


class TestWorkflowPresets(unittest.TestCase):
    def test_the_library_offers_four_presets(self):
        presets = list_presets()
        self.assertEqual(len(presets), 4)
        ids = {p["id"] for p in presets}
        self.assertIn("programmazione", ids)
        self.assertIn("ricerca", ids)
        self.assertIn("grafica", ids)
        self.assertIn("gestione-uffici", ids)
        self.assertTrue(all(p["name"] and p["description"] for p in presets))


class TestTypedNodeValidation(unittest.TestCase):
    def test_a_node_with_retry_and_timeout_is_valid(self):
        graph = _graph(
            nodes=[{"id": "a", "type": "agent", "agentId": "x", "retry": 1, "timeout": 30.0}]
        )
        validate(graph)

    def test_a_negative_retry_is_refused(self):
        with self.assertRaises(InvalidGraph):
            validate(_graph(nodes=[{"id": "a", "type": "agent", "agentId": "x", "retry": -1}]))

    def test_a_non_integer_retry_is_refused(self):
        with self.assertRaises(InvalidGraph):
            validate(_graph(nodes=[{"id": "a", "type": "agent", "agentId": "x", "retry": "due"}]))

    def test_a_negative_timeout_is_refused(self):
        with self.assertRaises(InvalidGraph):
            validate(_graph(nodes=[{"id": "a", "type": "agent", "agentId": "x", "timeout": -5}]))

    def test_a_negative_budget_is_refused(self):
        with self.assertRaises(InvalidGraph):
            validate(_graph(budget=-1))

    def test_a_positive_budget_is_valid(self):
        validate(_graph(budget=10.0))


if __name__ == "__main__":
    unittest.main()
