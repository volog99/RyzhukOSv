import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import feature_flags
from ryzhuk_os.store import Store


def _temp_store() -> Store:
    root = Path(tempfile.mkdtemp())
    return Store(root / "hub.sqlite3")


class TestFeatureFlags(unittest.TestCase):
    def setUp(self):
        self.store = _temp_store()

    def tearDown(self):
        self.store.close()

    def test_known_flags_start_off(self):
        self.assertFalse(feature_flags.enabled(self.store, "prompt_studio"))

    def test_a_flag_can_be_turned_on_and_read_back(self):
        self.assertTrue(feature_flags.set_flag(self.store, "prompt_studio", True))
        self.assertTrue(feature_flags.enabled(self.store, "prompt_studio"))

    def test_a_flag_can_be_turned_off_again(self):
        feature_flags.set_flag(self.store, "prompt_studio", True)
        feature_flags.set_flag(self.store, "prompt_studio", False)
        self.assertFalse(feature_flags.enabled(self.store, "prompt_studio"))

    def test_reset_returns_to_the_default(self):
        feature_flags.set_flag(self.store, "prompt_studio", True)
        self.assertFalse(feature_flags.reset(self.store, "prompt_studio"))
        self.assertFalse(feature_flags.enabled(self.store, "prompt_studio"))

    def test_an_unknown_flag_is_off_not_an_error(self):
        self.assertFalse(feature_flags.enabled(self.store, "non_esiste"))

    def test_an_unknown_flag_cannot_be_set_or_reset(self):
        with self.assertRaises(KeyError):
            feature_flags.set_flag(self.store, "non_esiste", True)
        with self.assertRaises(KeyError):
            feature_flags.reset(self.store, "non_esiste")

    def test_all_flags_reports_enabled_default_and_override(self):
        feature_flags.set_flag(self.store, "prompt_studio", True)
        report = feature_flags.all_flags(self.store)
        self.assertTrue(report["prompt_studio"]["enabled"])
        self.assertTrue(report["prompt_studio"]["overridden"])
        self.assertFalse(report["prompt_studio"]["default"])
        self.assertFalse(report["skill_studio"]["enabled"])
        self.assertFalse(report["skill_studio"]["overridden"])

    def test_the_override_is_persisted(self):
        feature_flags.set_flag(self.store, "prompt_studio", True)
        path = self.store.path
        self.store.close()
        store = Store(path)
        try:
            self.assertTrue(feature_flags.enabled(store, "prompt_studio"))
        finally:
            store.close()
