import os
import unittest
from unittest.mock import patch

from ryzhuk_os.openrouter_sync import (
    KEY_ENV,
    MissingApiKey,
    fetch_models,
    is_configured,
    sync_from_openrouter,
)


class TestOpenRouterSync(unittest.TestCase):
    def test_without_a_key_nothing_is_fetched(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(is_configured())
            self.assertEqual(sync_from_openrouter(), ())

    def test_the_key_is_detected_from_the_environment(self):
        with patch.dict(os.environ, {KEY_ENV: "sk-test"}, clear=True):
            self.assertTrue(is_configured())

    def test_a_fake_fetch_maps_records_into_entries(self):
        def fake_fetch(key: str, url: str) -> dict:
            return {
                "data": [
                    {"slug": "a/b", "pricing": {"prompt": "0", "completion": "0"}},
                    {"slug": "c/d", "pricing": {"prompt": "1", "completion": "1"}},
                ]
            }

        entries = sync_from_openrouter(
            api_key="k",
            fetch=fake_fetch,
            capabilities_by_slug={"a/b": ("economy-fast",)},
        )
        self.assertEqual([entry.model_id for entry in entries], ["a/b", "c/d"])
        self.assertTrue(entries[0].free)
        self.assertFalse(entries[1].free)

    def test_fetch_models_requires_a_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingApiKey):
                fetch_models()


if __name__ == "__main__":
    unittest.main()
