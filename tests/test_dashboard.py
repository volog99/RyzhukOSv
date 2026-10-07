import unittest

from ryzhuk_os.dashboard import (
    credential_for_provider,
    dashboard_options,
    model_roster,
    office_generation_prompt,
    offices,
    parse_office_draft,
    ready_count,
    staffing,
    validate_office_draft,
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
        for key in (
            "modelId",
            "provider",
            "capabilities",
            "free",
            "zdr",
            "costTier",
            "lifecycle",
        ):
            self.assertIn(key, first)

    def test_model_roster_includes_installed_ollama_models(self):
        installed = [{"name": "qwen3.5:9b", "size": 6 * 1024**3}]
        roster = model_roster(installed=installed, capabilities={}, vram_gb=8)
        local = [row for row in roster if row["provider"] == "Ollama"]
        self.assertEqual(len(local), 1)
        self.assertTrue(local[0]["free"])
        self.assertTrue(local[0]["zdr"])
        self.assertEqual(local[0]["kind"], "local")

    def test_model_roster_has_no_local_entries_when_ollama_is_off(self):
        roster = model_roster(installed=[], capabilities={}, vram_gb=None)
        self.assertFalse([row for row in roster if row["provider"] == "Ollama"])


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
                self.assertFalse(role["ready"])

    def test_an_agent_with_the_role_key_fills_the_slot(self):
        first = offices()[0]
        role = first["roles"][0]
        agent = {
            "id": "a1",
            "role": first["name"] + " · " + role,
            "provider": "OpenAI",
            "model": "gpt-6-astra",
            "credentialId": "k1",
        }
        rows = staffing(
            [agent], [{"id": "k1", "provider": "OpenAI", "label": "mia chiave"}]
        )
        slot = next(r for r in rows[0]["roles"] if r["role"] == role)
        self.assertEqual(slot["agentId"], "a1")
        self.assertEqual(slot["provider"], "OpenAI")
        self.assertEqual(slot["model"], "gpt-6-astra")
        self.assertEqual(slot["credentialLabel"], "mia chiave")

    def test_a_role_without_a_key_is_covered_but_not_ready(self):
        """Senza chiave l'agente non parla: dirlo e' il punto."""
        first = offices()[0]
        role = first["roles"][0]
        agent = {
            "id": "a1",
            "role": first["name"] + " · " + role,
            "provider": "OpenAI",
            "model": "gpt-6-astra",
            "credentialId": "",
        }
        rows = staffing([agent], [])
        slot = next(r for r in rows[0]["roles"] if r["role"] == role)
        self.assertTrue(slot["agentId"])
        self.assertFalse(slot["ready"])
        self.assertEqual(slot["credentialLabel"], "")

    def test_a_local_model_needs_no_key(self):
        first = offices()[0]
        role = first["roles"][0]
        agent = {
            "id": "a1",
            "role": first["name"] + " · " + role,
            "provider": "Ollama",
            "model": "qwen3:8b",
            "credentialId": "",
        }
        rows = staffing([agent], [])
        slot = next(r for r in rows[0]["roles"] if r["role"] == role)
        self.assertTrue(slot["ready"], "Ollama gira su questa macchina")

    def test_ready_count_only_counts_roles_that_can_work(self):
        first = offices()[0]
        role = first["roles"][0]
        senza = {
            "id": "a1",
            "role": first["name"] + " · " + role,
            "provider": "OpenAI",
            "model": "m",
            "credentialId": "",
        }
        con = dict(senza, id="a2", credentialId="k1")
        rows = staffing([senza], [])
        self.assertEqual(ready_count(rows)[first["office"]], 0)
        rows = staffing([con], [{"id": "k1", "provider": "OpenAI", "label": "x"}])
        self.assertEqual(ready_count(rows)[first["office"]], 1)

    def test_keys_available_counts_the_keys_of_that_provider(self):
        first = offices()[0]
        role = first["roles"][0]
        agent = {
            "id": "a1",
            "role": first["name"] + " · " + role,
            "provider": "OpenAI",
            "model": "m",
            "credentialId": "k2",
        }
        chiavi = [
            {"id": "k1", "provider": "OpenAI", "label": "prima"},
            {"id": "k2", "provider": "OpenAI", "label": "seconda"},
            {"id": "k3", "provider": "Anthropic", "label": "altra"},
        ]
        rows = staffing([agent], chiavi)
        slot = next(r for r in rows[0]["roles"] if r["role"] == role)
        self.assertEqual(slot["keysAvailable"], 2)
        self.assertEqual(slot["credentialLabel"], "seconda")


class TestCredentialChoice(unittest.TestCase):
    def test_the_first_key_of_the_provider_is_chosen(self):
        chiavi = [
            {"id": "k3", "provider": "Anthropic", "label": "altra"},
            {"id": "k1", "provider": "OpenAI", "label": "prima"},
            {"id": "k2", "provider": "OpenAI", "label": "seconda"},
        ]
        self.assertEqual(credential_for_provider(chiavi, "OpenAI"), "k1")

    def test_the_match_ignores_the_case(self):
        self.assertEqual(
            credential_for_provider([{"id": "k1", "provider": "OpenAI"}], "openai"),
            "k1",
        )

    def test_no_key_for_that_provider_is_an_empty_id(self):
        self.assertEqual(
            credential_for_provider([{"id": "k1", "provider": "OpenAI"}], "Google"), ""
        )
        self.assertEqual(credential_for_provider([], "OpenAI"), "")
        self.assertEqual(credential_for_provider([], ""), "")


def _valid_draft():
    return {
        "name": "Legale",
        "mission": "Curare contratti e conformita",
        "lead": "Legal Lead",
        "reviewer": "Legal Reviewer",
        "roles": ["Legal Lead", "Legal Reviewer", "Analista Legale"],
        "tools": ["filesystem", "editor"],
        "prompt": "Sei il legale della piattaforma",
        "inputs": ["richieste contrattuali"],
        "outputs": ["pareri"],
        "acceptanceCriteria": ["ogni parere cita la fonte"],
        "evidence": ["pareri firmati"],
    }


class TestValidateOfficeDraft(unittest.TestCase):
    def test_a_complete_draft_has_no_problems(self):
        self.assertEqual(validate_office_draft(_valid_draft()), ())

    def test_a_missing_required_field_is_reported(self):
        draft = _valid_draft()
        draft["mission"] = ""
        self.assertIn("manca mission", validate_office_draft(draft))

    def test_the_lead_must_be_among_the_roles(self):
        draft = _valid_draft()
        draft["lead"] = "Sconosciuto"
        self.assertIn("il lead deve essere fra i ruoli", validate_office_draft(draft))

    def test_the_reviewer_must_be_among_the_roles(self):
        draft = _valid_draft()
        draft["reviewer"] = "Sconosciuto"
        self.assertIn(
            "il reviewer deve essere fra i ruoli", validate_office_draft(draft)
        )

    def test_lead_and_reviewer_must_differ(self):
        draft = _valid_draft()
        draft["reviewer"] = "Legal Lead"
        self.assertIn(
            "lead e reviewer devono essere ruoli diversi", validate_office_draft(draft)
        )

    def test_duplicate_roles_are_reported(self):
        draft = _valid_draft()
        draft["roles"] = ["Legal Lead", "Legal Lead"]
        self.assertIn("i ruoli devono essere unici", validate_office_draft(draft))

    def test_an_empty_list_field_is_reported(self):
        draft = _valid_draft()
        draft["tools"] = []
        self.assertIn("manca tools", validate_office_draft(draft))


if __name__ == "__main__":
    unittest.main()
