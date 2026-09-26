import unittest

from ryzhuk_os.catalog_sync import entry_from_models_api, sync_catalog
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_gateway import ModelLifecycle


class TestCatalogSync(unittest.TestCase):
    def test_a_free_model_maps_to_the_free_tier(self):
        entry = entry_from_models_api(
            {
                "slug": "mistralai/mistral-small",
                "name": "Mistral Small",
                "pricing": {"prompt": "0", "completion": "0"},
                "status": "stable",
                "context_length": 128000,
            },
            capabilities=("economy-fast",),
        )
        self.assertEqual(entry.model_id, "mistralai/mistral-small")
        self.assertTrue(entry.free)
        self.assertEqual(entry.cost_tier, "free")
        self.assertEqual(entry.lifecycle, ModelLifecycle.STABLE)

    def test_a_paid_model_maps_to_a_paid_tier(self):
        entry = entry_from_models_api(
            {
                "slug": "author/model",
                "name": "Model",
                "pricing": {"prompt": "2", "completion": "6"},
                "status": "preview",
            }
        )
        self.assertFalse(entry.free)
        self.assertEqual(entry.cost_tier, "premium")
        self.assertEqual(entry.lifecycle, ModelLifecycle.PREVIEW)

    def test_a_record_without_a_slug_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            entry_from_models_api({"name": "No slug"})

    def test_unknown_capabilities_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            entry_from_models_api({"slug": "a/b"}, capabilities=("not-a-capability",))

    def test_sync_maps_a_list(self):
        entries = sync_catalog(
            [
                {"slug": "a/b", "pricing": {"prompt": "0", "completion": "0"}},
                {"slug": "c/d", "pricing": {"prompt": "1", "completion": "1"}},
            ],
            capabilities_by_slug={"a/b": ("economy-fast",)},
        )
        self.assertEqual([entry.model_id for entry in entries], ["a/b", "c/d"])
        self.assertTrue(entries[0].free)
        self.assertFalse(entries[1].free)


if __name__ == "__main__":
    unittest.main()
