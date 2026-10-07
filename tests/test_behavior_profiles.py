"""T-008 (RFC-005): registro dei Behavior Profile, ereditarieta' ed effetti.

Distinto da `test_behavior_profile.py` (T-011a), che copre solo il loader
dell'`owner_default.json` in sola lettura.
"""

import json
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import behavior_profiles as bp

BASE = {
    "profile_id": "base",
    "name": "Base",
    "scope": "global",
    "research_depth": "normal",
    "code_reuse_aggressiveness": "normal",
    "local_first": False,
    "paid_api_policy": "budget_limited",
    "confirmation_mode": "risky_only",
    "risk_tolerance": "normal",
    "speed_vs_quality": "balanced",
    "documentation_level": "normal",
    "testing_level": "normal",
    "search_sources": "allowlist",
    "sandbox_required": False,
    "reuse_requires_owner_confirmation": False,
    "max_sources_per_task": 10,
    "max_estimated_cost": 1.0,
    "stop_when_uncertain": False,
}

PREDEFINED_SAMPLE = [
    dict(BASE, profile_id="conservative", name="Conservative", scope="task"),
    dict(BASE, profile_id="builder", name="Builder", scope="task"),
    dict(
        BASE,
        profile_id="zero_budget",
        name="Zero Budget",
        scope="task",
        paid_api_policy="forbidden",
    ),
]


def _profile(**overrides) -> dict:
    return dict(BASE, **overrides)


class TestSeedAndRegistry(unittest.TestCase):
    def test_predefined_profiles_are_copied_and_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "profiles.json"
            source.write_text(json.dumps(PREDEFINED_SAMPLE), encoding="utf-8")
            dest = Path(tmp) / "profiles"
            written = bp.seed_predefined_profiles(source, dest)
            self.assertEqual(len(written), 3)
            for profile_id in ("conservative", "builder", "zero_budget"):
                self.assertIsNotNone(bp.get_profile(profile_id, dest))

    def test_a_profile_already_present_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "profiles.json"
            source.write_text(json.dumps(PREDEFINED_SAMPLE), encoding="utf-8")
            dest = Path(tmp) / "profiles"
            bp.seed_predefined_profiles(source, dest)
            bp.save_profile(_profile(profile_id="builder", name="Builder mio"), dest)
            bp.seed_predefined_profiles(source, dest)
            self.assertEqual(bp.get_profile("builder", dest)["name"], "Builder mio")

    def test_missing_source_raises_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(bp.ProfileRegistryError):
                bp.seed_predefined_profiles(
                    Path(tmp) / "does_not_exist.json", Path(tmp) / "profiles"
                )

    def test_an_invalid_profile_in_the_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "profiles.json"
            broken = dict(PREDEFINED_SAMPLE[0], confirmation_mode="mai")
            source.write_text(json.dumps([broken]), encoding="utf-8")
            with self.assertRaises(bp.ProfileRegistryError):
                bp.seed_predefined_profiles(source, Path(tmp) / "profiles")

    def test_list_profiles_is_empty_before_seeding(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(bp.list_profiles(Path(tmp) / "profiles"), [])


class TestSeedIfEmpty(unittest.TestCase):
    """T-008b, punto 2: nessuna invocazione manuale, ma solo se il registro e'
    davvero vuoto — un profilo gia' scritto (anche solo uno) non si tocca."""

    def test_a_missing_registry_directory_gets_seeded(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "profiles.json"
            source.write_text(json.dumps(PREDEFINED_SAMPLE), encoding="utf-8")
            dest = Path(tmp) / "profiles"
            written = bp.seed_if_empty(source, dest)
            self.assertEqual(len(written), 3)
            self.assertIsNotNone(bp.get_profile("builder", dest))

    def test_an_empty_existing_directory_gets_seeded(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "profiles.json"
            source.write_text(json.dumps(PREDEFINED_SAMPLE), encoding="utf-8")
            dest = Path(tmp) / "profiles"
            dest.mkdir()
            written = bp.seed_if_empty(source, dest)
            self.assertEqual(len(written), 3)

    def test_a_registry_with_even_one_profile_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "profiles.json"
            source.write_text(json.dumps(PREDEFINED_SAMPLE), encoding="utf-8")
            dest = Path(tmp) / "profiles"
            dest.mkdir()
            bp.save_profile(_profile(profile_id="only_mine", name="Solo mio"), dest)
            written = bp.seed_if_empty(source, dest)
            self.assertEqual(written, [])
            self.assertIsNone(bp.get_profile("builder", dest))

    def test_the_default_source_lists_all_seven_predefined_ids(self):
        data = json.loads(bp.DEFAULT_SOURCE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(
            {entry["profile_id"] for entry in data}, set(bp.PREDEFINED_PROFILE_IDS)
        )


class TestSaveProfileSemVer(unittest.TestCase):
    def test_new_profile_starts_at_the_given_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "profiles"
            saved = bp.save_profile(_profile(profile_id="mio", version="1.0.0"), dest)
            self.assertEqual(saved["version"], "1.0.0")

    def test_saving_again_without_a_higher_version_bumps_the_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "profiles"
            bp.save_profile(_profile(profile_id="mio", version="1.0.0"), dest)
            saved = bp.save_profile(
                _profile(profile_id="mio", version="1.0.0", risk_tolerance="high"), dest
            )
            self.assertEqual(saved["version"], "1.0.1")

    def test_an_invalid_profile_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(bp.ProfileRegistryError):
                bp.save_profile(
                    dict(_profile(profile_id="mio"), research_depth="infinito"),
                    Path(tmp) / "profiles",
                )


class TestResolveProfilePrecedence(unittest.TestCase):
    """Criterio 'precedenza e limiti': un livello basso piu' permissivo non
    supera mai quello alto — un caso per ogni politica del profilo."""

    def test_global_alone_resolves_to_itself(self):
        resolved = bp.resolve_profile({"global": BASE})
        self.assertEqual(resolved.parameters["paid_api_policy"], "budget_limited")
        self.assertEqual(resolved.origins["paid_api_policy"], "global")

    def test_missing_global_profile_is_a_clear_error(self):
        with self.assertRaises(bp.ProfileRegistryError):
            bp.resolve_profile({"task": BASE})

    def test_every_field_is_clamped_when_the_task_tries_to_be_more_permissive(self):
        cases = [
            ("paid_api_policy", "ask", "allowed", "ask"),
            ("confirmation_mode", "always", "autonomous", "always"),
            ("max_estimated_cost", 1.0, 5.0, 1.0),
            ("max_sources_per_task", 5, 50, 5),
            ("local_first", True, False, True),
            ("sandbox_required", True, False, True),
            ("reuse_requires_owner_confirmation", True, False, True),
            ("stop_when_uncertain", True, False, True),
            ("testing_level", "strict", "smoke", "strict"),
            ("documentation_level", "detailed", "minimal", "detailed"),
            ("speed_vs_quality", "quality", "speed", "quality"),
            ("research_depth", "light", "exhaustive", "light"),
            ("code_reuse_aggressiveness", "low", "maximum", "low"),
            ("risk_tolerance", "low", "high", "low"),
            ("search_sources", "local_only", "web_general", "local_only"),
        ]
        for field, global_value, task_value, expected in cases:
            with self.subTest(field=field):
                global_profile = _profile(**{field: global_value})
                task_profile = _profile(
                    profile_id="task", scope="task", **{field: task_value}
                )
                resolved = bp.resolve_profile(
                    {"global": global_profile, "task": task_profile}
                )
                self.assertEqual(resolved.parameters[field], expected)
                self.assertEqual(resolved.origins[field], "global")

    def test_a_task_that_is_more_restrictive_than_global_wins_and_is_attributed_to_it(
        self,
    ):
        cases = [
            ("paid_api_policy", "allowed", "forbidden"),
            ("max_estimated_cost", 5.0, 0.1),
            ("testing_level", "normal", "exhaustive"),
            ("documentation_level", "normal", "contract_first"),
            ("research_depth", "exhaustive", "light"),
        ]
        for field, global_value, task_value in cases:
            with self.subTest(field=field):
                global_profile = _profile(**{field: global_value})
                task_profile = _profile(
                    profile_id="task", scope="task", **{field: task_value}
                )
                resolved = bp.resolve_profile(
                    {"global": global_profile, "task": task_profile}
                )
                self.assertEqual(resolved.parameters[field], task_value)
                self.assertEqual(resolved.origins[field], "task")

    def test_intermediate_levels_are_applied_in_order(self):
        global_profile = _profile(max_estimated_cost=5.0)
        assistant_profile = _profile(
            profile_id="assistant", scope="assistant", max_estimated_cost=2.0
        )
        task_profile = _profile(profile_id="task", scope="task", max_estimated_cost=3.0)
        resolved = bp.resolve_profile(
            {
                "global": global_profile,
                "assistant": assistant_profile,
                "task": task_profile,
            }
        )
        # il task (3.0) e' piu' permissivo dell'assistente (2.0): vince
        # l'assistente.
        self.assertEqual(resolved.parameters["max_estimated_cost"], 2.0)
        self.assertEqual(resolved.origins["max_estimated_cost"], "assistant")


class TestActiveProfileLabel(unittest.TestCase):
    def test_the_most_specific_level_present_is_reported(self):
        context = {
            "global": _profile(profile_id="owner_default"),
            "task": _profile(profile_id="bug_hunter", scope="task"),
        }
        self.assertEqual(bp.active_profile_label(context), "task:bug_hunter")

    def test_falls_back_to_global_when_nothing_else_is_set(self):
        context = {"global": _profile(profile_id="owner_default")}
        self.assertEqual(bp.active_profile_label(context), "global:owner_default")


class TestGovernorEffect(unittest.TestCase):
    """Criterio 'effetti su... Governor': paid_api_policy/max_estimated_cost/
    confirmation_mode diventano un vincolo in piu' prima della stima reale."""

    def test_forbidden_denies_a_paid_call_outright(self):
        resolved = bp.resolve_profile({"global": _profile(paid_api_policy="forbidden")})
        decision, reason = bp.check_governor_override(
            resolved, is_paid=True, estimated_cost=0.01
        )
        self.assertEqual(decision, "deny")
        self.assertIn("forbidden", reason)

    def test_budget_limited_denies_above_the_cap(self):
        resolved = bp.resolve_profile(
            {
                "global": _profile(
                    paid_api_policy="budget_limited", max_estimated_cost=0.10
                )
            }
        )
        decision, _ = bp.check_governor_override(
            resolved, is_paid=True, estimated_cost=1.0
        )
        self.assertEqual(decision, "deny")

    def test_budget_limited_allows_under_the_cap(self):
        resolved = bp.resolve_profile(
            {
                "global": _profile(
                    paid_api_policy="budget_limited", max_estimated_cost=1.0
                )
            }
        )
        decision, _ = bp.check_governor_override(
            resolved, is_paid=True, estimated_cost=0.10
        )
        self.assertEqual(decision, "")

    def test_ask_policy_asks_even_within_budget(self):
        resolved = bp.resolve_profile({"global": _profile(paid_api_policy="ask")})
        decision, _ = bp.check_governor_override(
            resolved, is_paid=True, estimated_cost=0.001
        )
        self.assertEqual(decision, "ask")

    def test_confirmation_mode_always_asks_even_when_the_policy_allows(self):
        resolved = bp.resolve_profile(
            {"global": _profile(paid_api_policy="allowed", confirmation_mode="always")}
        )
        decision, _ = bp.check_governor_override(
            resolved, is_paid=True, estimated_cost=0.001
        )
        self.assertEqual(decision, "ask")

    def test_a_free_model_is_never_constrained_by_the_profile(self):
        resolved = bp.resolve_profile({"global": _profile(paid_api_policy="forbidden")})
        decision, reason = bp.check_governor_override(
            resolved, is_paid=False, estimated_cost=0.0
        )
        self.assertEqual((decision, reason), ("", ""))


class TestRouterEffect(unittest.TestCase):
    """Criterio 'effetti su... router': local_first -> modalita' costi del routing."""

    def test_local_first_prefers_local_models(self):
        resolved = bp.resolve_profile({"global": _profile(local_first=True)})
        self.assertEqual(bp.cost_mode_for(resolved), "budget_protetto")

    def test_local_first_false_has_no_local_preference(self):
        resolved = bp.resolve_profile({"global": _profile(local_first=False)})
        self.assertEqual(bp.cost_mode_for(resolved), "premium")


class TestOtherEffects(unittest.TestCase):
    def test_prompt_instructions_reflect_testing_and_documentation(self):
        resolved = bp.resolve_profile(
            {
                "global": _profile(
                    testing_level="exhaustive", documentation_level="contract_first"
                )
            }
        )
        text = bp.prompt_instructions(resolved)
        self.assertIn("esaustivi", text)
        self.assertIn("contratto", text)

    def test_normal_levels_add_no_extra_instructions(self):
        resolved = bp.resolve_profile({"global": BASE})
        self.assertEqual(bp.prompt_instructions(resolved), "")

    def test_tool_search_limits_reflect_the_profile(self):
        resolved = bp.resolve_profile(
            {
                "global": _profile(
                    max_sources_per_task=7,
                    search_sources="web_general",
                    research_depth="deep",
                )
            }
        )
        limits = bp.tool_search_limits(resolved)
        self.assertEqual(
            limits, {"maxSources": 7, "sources": "web_general", "depth": "deep"}
        )

    def test_sandbox_required_effective_reads_the_resolved_value(self):
        resolved = bp.resolve_profile({"global": _profile(sandbox_required=True)})
        self.assertTrue(bp.sandbox_required_effective(resolved))


if __name__ == "__main__":
    unittest.main()
