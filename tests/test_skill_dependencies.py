import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.skills import list_skills, missing_dependencies, parse_skill, save_skill


class TestSkillDependencies(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_a_skill_without_requires_has_no_dependencies(self):
        skill = parse_skill("---\nname: base\ndescription: una base\n---\ncorpo")
        self.assertEqual(skill["requires"], [])

    def test_a_skill_can_require_others(self):
        skill = parse_skill(
            "---\nname: avanzata\ndescription: x\nrequires: base, altra\n---\ncorpo"
        )
        self.assertEqual(skill["requires"], ["base", "altra"])

    def test_missing_dependencies_names_what_is_not_installed(self):
        save_skill("base", "una base", "corpo", self.root)
        skill = {"name": "avanzata", "requires": ["base", "mancante"]}
        self.assertEqual(missing_dependencies(skill, self.root), ["mancante"])

    def test_no_missing_dependencies_means_installable(self):
        save_skill("base", "una base", "corpo", self.root)
        skill = {"name": "avanzata", "requires": ["base"]}
        self.assertEqual(missing_dependencies(skill, self.root), [])

    def test_save_skill_round_trips_its_dependencies(self):
        save_skill("avanzata", "usa la base", "corpo", self.root, requires=["base"])
        saved = next(s for s in list_skills(self.root) if s["name"] == "avanzata")
        self.assertEqual(saved["requires"], ["base"])


if __name__ == "__main__":
    unittest.main()
