import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ryzhuk_os.contracts.model_management import ModelArtifact
from ryzhuk_os.model_registry import ModelRegistry
from ryzhuk_os.real_weight_lab import RealWeightLab


class RealWeightLabTests(unittest.TestCase):
    def test_quantization_whitelist(self):
        registry = ModelRegistry()
        registry.register(ModelArtifact(id="base", hash="h", kind="base"))
        lab = RealWeightLab(registry)
        with TemporaryDirectory() as d:
            with (
                patch("ryzhuk_os.real_weight_lab.convert_to_gguf") as convert,
                patch("ryzhuk_os.real_weight_lab.sha256_file", return_value="digest"),
            ):
                artifact = lab.quantize("base", Path(d), "q4", Path(d) / "q4.gguf", 4)
                self.assertEqual(artifact.kind, "gguf")
                self.assertEqual(registry.slot("candidate").artifact_id, "q4")
                convert.assert_called_once()

    def test_unknown_base_rejected(self):
        lab = RealWeightLab(ModelRegistry())
        with self.assertRaises(Exception):
            lab.convert("missing", Path("."), "x", Path("x.gguf"))


if __name__ == "__main__":
    unittest.main()
