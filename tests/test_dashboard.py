import unittest

from agenthub.dashboard import (
    dashboard_options,
    model_roster,
    office_generation_prompt,
    offices,
    parse_office_draft,
    staffing,
)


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


class TestOfficeGeneration(unittest.TestCase):
    def test_the_prompt_asks_for_all_fields_and_the_template(self):
        prompt = office_generation_prompt("un ufficio legale", {"name": "Base"})
        for field in (
            "name",
            "mission",
            "lead",
            "reviewer",
            "roles",
            "tools",
            "prompt",
            "evidence",
        ):
            self.assertIn('"' + field + '"', prompt)
        self.assertIn("Base", prompt)

    def test_a_json_draft_is_parsed(self):
        text = '```json\n{"name": "Legale", "roles": ["Lead", "Reviewer"], "lead": "Lead", "reviewer": "Reviewer"}\n```'
        draft = parse_office_draft(text)
        self.assertEqual(draft["name"], "Legale")
        self.assertEqual(draft["lead"], "Lead")

    def test_a_plain_json_with_surrounding_text_is_parsed(self):
        text = 'Ecco il progetto: {"name": "X", "roles": ["A"]} spero vada bene'
        draft = parse_office_draft(text)
        self.assertEqual(draft["name"], "X")

    def test_garbage_is_not_a_draft(self):
        self.assertIsNone(parse_office_draft("non e' json per niente"))


class TestStaffing(unittest.TestCase):
    def test_every_office_role_is_listed_and_starts_unassigned(self):
        rows = staffing([])
        self.assertEqual(len(rows), 5)
        for row in rows:
            self.assertTrue(row["roles"])
            for role in row["roles"]:
                self.assertEqual(role["agentId"], "")

    def test_an_agent_with_the_role_key_fills_the_slot(self):
        first = offices()[0]
        role = first["roles"][0]
        agent = {
            "id": "a1",
            "role": first["name"] + " · " + role,
            "provider": "OpenAI",
            "model": "gpt-6-astra",
        }
        rows = staffing([agent])
        slot = next(r for r in rows[0]["roles"] if r["role"] == role)
        self.assertEqual(slot["agentId"], "a1")
        self.assertEqual(slot["provider"], "OpenAI")
        self.assertEqual(slot["model"], "gpt-6-astra")


if __name__ == "__main__":
    unittest.main()
