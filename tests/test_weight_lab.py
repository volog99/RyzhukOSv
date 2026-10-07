import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_registry import ModelRegistry
from ryzhuk_os.weight_lab import WeightLab, checksum, has_nan


class TestWeightLab(unittest.TestCase):
    def setUp(self):
        self.registry = ModelRegistry()
        self.registry.register(ModelArtifact(id="base", hash="h0"))
        self.registry.register(
            ModelArtifact(id="adapter", hash="h1", kind="lora", base_id="base")
        )
        self.lab = WeightLab(self.registry)

    def test_checksum_is_deterministic_and_varies_with_data(self):
        self.assertEqual(checksum("abc"), checksum("abc"))
        self.assertNotEqual(checksum("abc"), checksum("abd"))

    def test_has_nan_spots_corrupted_tensors(self):
        self.assertTrue(has_nan([1.0, float("nan")]))
        self.assertFalse(has_nan([1.0, 2.0]))

    def test_verify_tensors_rejects_nan(self):
        with self.assertRaises(ContractValidationError):
            self.lab.verify_tensors([1.0, float("nan")])

    def test_merge_requires_the_adapter_to_exist(self):
        with self.assertRaises(ContractValidationError):
            self.lab.merge_adapter("base", "manca", "merged")

    def test_merge_produces_a_merged_artifact_with_lineage(self):
        artifact = self.lab.merge_adapter("base", "adapter", "merged")
        self.assertEqual(artifact.kind, "merged")
        self.assertEqual(self.registry.lineage("merged"), ("merged", "base"))

    def test_convert_produces_a_gguf_artifact(self):
        artifact = self.lab.convert_to_gguf("base", "gguf")
        self.assertEqual(artifact.kind, "gguf")
        self.assertEqual(self.registry.lineage("gguf"), ("gguf", "base"))

    def test_quantize_produces_a_quantized_artifact(self):
        artifact = self.lab.quantize("base", "q4", bits=4)
        self.assertEqual(artifact.kind, "quantized")
        self.assertEqual(self.registry.lineage("q4"), ("q4", "base"))

    def test_producing_from_an_unknown_base_is_refused(self):
        with self.assertRaises(ContractValidationError):
            self.lab.convert_to_gguf("manca", "x")


if __name__ == "__main__":
    unittest.main()
