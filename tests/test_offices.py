import unittest
from dataclasses import replace

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import Office, RiskLevel, WorkOrder
from ryzhuk_os.intake import intake_from_request
from ryzhuk_os.offices import (
    CONTENT,
    DESIGN,
    DIRECTION,
    GOVERNOR_ROLES,
    OFFICE_PROFILES,
    STRATEGY,
    WEB,
    OfficeProfile,
    profile_for,
    specialists_for,
)


def make_order(office=Office.WEB, risk="medium", responsible="Frontend/UI Engineer"):
    intake = intake_from_request(
        {"id": "wo-1", "objective": "Publish the checkout page", "riskLevel": risk},
        project_id="project-1",
    )
    return replace(
        intake.work_order, owning_office=office, responsible_role=responsible
    )


def make_profile(**overrides):
    base = {
        "office": Office.WEB,
        "name": "Prova",
        "mission": "Una missione.",
        "lead": "Web Office Lead",
        "reviewer": "Independent Code Reviewer",
        "roles": ("Web Office Lead", "Independent Code Reviewer"),
        "responsibilities": ("una responsabilita",),
        "prompt": "Un prompt.",
        "tools": ("filesystem",),
        "inputs": ("Work Order",),
        "outputs": ("codice",),
        "acceptance_criteria": ("build verde",),
        "evidence": ("report dei test",),
    }
    base.update(overrides)
    return OfficeProfile(**base)


class TestOfficeProfileContract(unittest.TestCase):
    def test_a_minimal_profile_is_valid(self):
        self.assertEqual(make_profile().lead, "Web Office Lead")

    def test_the_lead_must_be_a_role_of_the_office(self):
        with self.assertRaises(ContractValidationError):
            make_profile(lead="Ghost Lead")

    def test_the_reviewer_must_be_a_role_of_the_office(self):
        with self.assertRaises(ContractValidationError):
            make_profile(reviewer="Ghost Reviewer")

    def test_lead_and_reviewer_must_differ(self):
        with self.assertRaises(ContractValidationError):
            make_profile(
                lead="Web Office Lead",
                reviewer="Web Office Lead",
                roles=("Web Office Lead",),
            )

    def test_roles_must_be_unique(self):
        with self.assertRaises(ContractValidationError):
            make_profile(roles=("Web Office Lead", "Web Office Lead"))

    def test_every_required_part_is_checked(self):
        tuple_fields = (
            "roles",
            "responsibilities",
            "tools",
            "inputs",
            "outputs",
            "acceptance_criteria",
            "evidence",
        )
        for field in ("name", "mission", "prompt", *tuple_fields):
            with self.subTest(field=field):
                with self.assertRaises(ContractValidationError):
                    make_profile(**{field: () if field in tuple_fields else ""})


class TestOfficeCatalog(unittest.TestCase):
    def test_every_office_has_a_profile(self):
        for office in Office:
            with self.subTest(office=office):
                self.assertIs(profile_for(office).office, office)

    def test_the_catalog_lists_the_four_offices_and_the_direction(self):
        self.assertEqual(
            set(OFFICE_PROFILES),
            {
                Office.DIRECTION,
                Office.WEB,
                Office.DESIGN,
                Office.STRATEGY,
                Office.CONTENT,
            },
        )

    def test_every_profile_declares_its_own_prompt_tools_and_criteria(self):
        for office, profile in OFFICE_PROFILES.items():
            with self.subTest(office=office):
                self.assertTrue(profile.mission.strip())
                self.assertTrue(profile.prompt.strip())
                self.assertGreaterEqual(len(profile.roles), 2)
                self.assertTrue(profile.tools)
                self.assertTrue(profile.inputs)
                self.assertTrue(profile.outputs)
                self.assertGreaterEqual(len(profile.acceptance_criteria), 3)
                self.assertTrue(profile.evidence)

    def test_roles_come_from_the_specification(self):
        self.assertIn("Web Office Lead", WEB.roles)
        self.assertIn("Independent Code Reviewer", WEB.reviewer)
        self.assertIn("AppSec Engineer", WEB.roles)
        self.assertIn("Performance/Core Web Vitals Specialist", WEB.roles)
        self.assertIn("Creative/Design Director", DESIGN.roles)
        self.assertIn("Independent Visual QA Reviewer", DESIGN.reviewer)
        self.assertIn("Technical SEO Specialist", STRATEGY.roles)
        self.assertIn("Privacy/Consent Analyst", STRATEGY.roles)
        self.assertIn("Independent Strategy Reviewer", STRATEGY.reviewer)
        self.assertIn("Fact Checker", CONTENT.roles)
        self.assertIn("Independent Editorial Reviewer", CONTENT.reviewer)
        self.assertIn("Release Authority", DIRECTION.roles)
        self.assertIn("Risk Officer", DIRECTION.roles)

    def test_prompts_never_ask_for_secrets_or_invented_data(self):
        for office, profile in OFFICE_PROFILES.items():
            with self.subTest(office=office):
                self.assertNotIn("api key", profile.prompt.lower())
                self.assertNotIn("token=", profile.prompt.lower())

    def test_the_governor_roles_are_not_an_office(self):
        office_roles = {
            role for profile in OFFICE_PROFILES.values() for role in profile.roles
        }
        for role in GOVERNOR_ROLES:
            with self.subTest(role=role):
                self.assertNotIn(role, office_roles)
        self.assertEqual(len(GOVERNOR_ROLES), 8)
        self.assertIn("Improvement Architect", GOVERNOR_ROLES)
        self.assertIn("Independent Verifier", GOVERNOR_ROLES)


class TestSpecialists(unittest.TestCase):
    def test_the_lead_always_answers_for_the_delivery(self):
        roles = specialists_for(
            make_order(risk="low", responsible="Backend & Systems Engineer")
        )
        self.assertEqual(roles[0], "Web Office Lead")
        self.assertIn("Backend & Systems Engineer", roles)

    def test_specialists_are_instantiated_only_when_the_plan_asks(self):
        order = make_order(risk="low", responsible="Web Office Lead")
        self.assertEqual(specialists_for(order), ("Web Office Lead",))
        self.assertEqual(
            specialists_for(order, requested=("SDET/QA Engineer", "AppSec Engineer")),
            ("Web Office Lead", "SDET/QA Engineer", "AppSec Engineer"),
        )

    def test_the_same_role_is_never_listed_twice(self):
        order = make_order(risk="low", responsible="Web Office Lead")
        self.assertEqual(
            specialists_for(order, requested=("Web Office Lead",)), ("Web Office Lead",)
        )

    def test_medium_risk_pulls_the_independent_reviewer(self):
        roles = specialists_for(
            make_order(risk="medium", responsible="Frontend/UI Engineer")
        )
        self.assertEqual(
            roles,
            ("Web Office Lead", "Frontend/UI Engineer", "Independent Code Reviewer"),
        )

    def test_low_risk_stays_without_an_independent_reviewer(self):
        roles = specialists_for(
            make_order(risk="low", responsible="Frontend/UI Engineer")
        )
        self.assertNotIn("Independent Code Reviewer", roles)

    def test_high_and_critical_risk_always_include_the_reviewer(self):
        for risk in ("high", "critical"):
            with self.subTest(risk=risk):
                roles = specialists_for(
                    make_order(risk=risk, responsible="Web Office Lead")
                )
                self.assertEqual(
                    roles, ("Web Office Lead", "Independent Code Reviewer")
                )

    def test_an_unknown_role_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            specialists_for(make_order(risk="low"), requested=("Ghost Engineer",))

    def test_the_reviewer_cannot_be_the_author(self):
        with self.assertRaises(ContractValidationError):
            specialists_for(
                make_order(risk="medium", responsible="Independent Code Reviewer")
            )

    def test_each_office_pulls_its_own_reviewer(self):
        for office, profile in OFFICE_PROFILES.items():
            with self.subTest(office=office):
                roles = specialists_for(
                    make_order(office=office, risk="high", responsible=profile.lead)
                )
                self.assertIn(profile.reviewer, roles)
                self.assertNotEqual(roles[0], profile.reviewer)
                self.assertTrue(set(roles) <= set(profile.roles))


if __name__ == "__main__":
    unittest.main()
