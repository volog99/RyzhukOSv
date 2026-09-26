import unittest

from ryzhuk_os.collector import Collector, RedactionGateway


class TestCollector(unittest.TestCase):
    def test_a_clean_collector_stores_scrubbed_content(self):
        gateway = RedactionGateway()
        collector = Collector("chat", gateway)
        result = collector.collect("il server ascolta sulla 8801")
        self.assertFalse(result["metadata_only"])
        self.assertIn("8801", result["content"])

    def test_a_secret_makes_the_event_metadata_only(self):
        gateway = RedactionGateway(secrets={"api_key": "sk-super-segreto-123"})
        collector = Collector("chat", gateway)
        result = collector.collect("ecco la chiave sk-super-segreto-123")
        self.assertTrue(result["metadata_only"])
        self.assertEqual(result["content"], "")

    def test_blocked_content_is_metadata_only(self):
        collector = Collector("chat", RedactionGateway())
        result = collector.collect("password: hunter2 in chiaro")
        self.assertTrue(result["metadata_only"])

    def test_raw_audio_is_off_by_default(self):
        collector = Collector("voice", RedactionGateway())
        result = collector.collect("trascrizione audio")
        self.assertTrue(result["metadata_only"])

    def test_an_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            Collector("fantasma", RedactionGateway())


if __name__ == "__main__":
    unittest.main()
