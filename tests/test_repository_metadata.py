import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[1]


class TestRepositoryMetadata(unittest.TestCase):
    def test_license_files_and_private_classifier_are_declared(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
            "project"
        ]
        self.assertEqual(project["license"], "LicenseRef-RyzhukOS-Proprietary")
        self.assertEqual(
            project["license-files"],
            ["LICENSE", "THIRD_PARTY_NOTICES.md"],
        )
        self.assertIn("Private :: Do Not Upload", project["classifiers"])
        for name in project["license-files"]:
            self.assertGreater((ROOT / name).stat().st_size, 100)

    def test_creator_and_python_floor_are_stable(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
            "project"
        ]
        self.assertEqual(project["authors"], [{"name": "Volodymyr Ryzhuk"}])
        self.assertEqual(project["requires-python"], ">=3.10")
