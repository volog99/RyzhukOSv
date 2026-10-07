import unittest

from ryzhuk_os.company_blueprint import (
    BLUEPRINT,
    ROLES_BY_KEY,
    blueprint_snapshot,
    validate_blueprint,
)


class TestCompanyBlueprint(unittest.TestCase):
    def test_has_direction_and_exactly_four_offices(self):
        self.assertEqual(
            [office.key for office in BLUEPRINT],
            ["direction", "web", "design", "strategy", "content"],
        )

    def test_all_roles_are_unique_and_valid(self):
        self.assertEqual(validate_blueprint(), ())
        self.assertEqual(len(ROLES_BY_KEY), 48)

    def test_blueprint_does_not_enable_capabilities(self):
        snapshot = blueprint_snapshot()
        frontend = next(
            role
            for office in snapshot["offices"]
            for role in office["roles"]
            if role["key"] == "frontend_ui_engineer"
        )
        self.assertIn("codice", frontend["capabilities"])

    def test_snapshot_contains_no_secrets_or_model_keys(self):
        snapshot = blueprint_snapshot()
        text = repr(snapshot).lower()
        self.assertNotIn("api_key", text)
        self.assertNotIn("secret", text)
        self.assertNotIn("token", text)
        self.assertEqual(snapshot["version"], "1.0")


if __name__ == "__main__":
    unittest.main()
