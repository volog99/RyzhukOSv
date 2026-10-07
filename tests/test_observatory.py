import unittest

from ryzhuk_os.observatory import (
    anomaly_only,
    group_by_agent,
    label_event,
    sort_timeline,
)


class TestObservatory(unittest.TestCase):
    def test_an_explicit_valid_label_wins(self):
        self.assertEqual(
            label_event({"kind": "action", "label": "verified"}), "verified"
        )

    def test_a_reasoning_event_is_declared(self):
        self.assertEqual(label_event({"kind": "reasoning"}), "declared")

    def test_an_action_is_observed(self):
        self.assertEqual(label_event({"kind": "action"}), "observed")

    def test_an_unknown_kind_is_unavailable(self):
        self.assertEqual(label_event({"kind": "boh"}), "unavailable")

    def test_lanes_group_events_by_agent(self):
        lanes = group_by_agent(
            [
                {"id": "1", "agent_id": "a", "kind": "action"},
                {"id": "2", "agent_id": "b", "kind": "action"},
                {"id": "3", "agent_id": "a", "kind": "reasoning"},
            ]
        )
        self.assertEqual(len(lanes["a"]), 2)
        self.assertEqual(len(lanes["b"]), 1)

    def test_timeline_is_sorted(self):
        events = [
            {"id": "2", "timestamp": "10:00"},
            {"id": "1", "timestamp": "09:00"},
        ]
        self.assertEqual([e["id"] for e in sort_timeline(events)], ["1", "2"])

    def test_anomaly_filter(self):
        events = [{"id": "1", "anomaly": False}, {"id": "2", "anomaly": True}]
        self.assertEqual([e["id"] for e in anomaly_only(events)], ["2"])


if __name__ == "__main__":
    unittest.main()
