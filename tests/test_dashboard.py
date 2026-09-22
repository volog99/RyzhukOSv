import unittest

from agenthub.dashboard import dashboard_options, model_roster, offices


class TestDashboardOptions(unittest.TestCase):
    def test_options_carry_every_menu(self):
        options = dashboard_options()
        for key in (
            "offices",
            "governorRoles",
            "modelAliases",
            "modelRoster",
            "riskLevels",
            "dataClassifications",
            "freePolicies",
            "autonomyClasses",
            "governorModes",
            "toolClasses",
            "workOrderStatuses",
            "modelLifecycles",
            "trustLevels",
        ):
            self.assertIn(key, options)

    def test_five_offices_with_complete_profiles(self):
        rows = offices()
        self.assertEqual(len(rows), 5)
        for row in rows:
            self.assertTrue(row["lead"])
            self.assertTrue(row["reviewer"])
            self.assertTrue(row["roles"])
            self.assertNotEqual(row["lead"], row["reviewer"])

    def test_model_roster_is_not_empty_and_carries_flags(self):
        roster = model_roster()
        self.assertTrue(roster)
        first = roster[0]
        for key in ("modelId", "provider", "capabilities", "free", "zdr", "costTier", "lifecycle"):
            self.assertIn(key, first)


if __name__ == "__main__":
    unittest.main()
