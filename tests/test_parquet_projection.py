import unittest

from ryzhuk_os.parquet_projection import from_parquet, parquet_available, to_parquet


@unittest.skipUnless(parquet_available(), "pyarrow non installato")
class TestParquetProjection(unittest.TestCase):
    def test_events_round_trip_through_parquet(self):
        events = [
            {"event_id": "e1", "kind": "tool_call", "text": "primo"},
            {"event_id": "e2", "kind": "action", "text": "secondo"},
        ]
        restored = from_parquet(to_parquet(events))
        self.assertEqual(restored, events)


if __name__ == "__main__":
    unittest.main()
