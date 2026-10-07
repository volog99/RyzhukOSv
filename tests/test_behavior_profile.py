"""T-011a criterio 3 (profilo del proprietario): loader e validazione schema."""

import json
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.behavior_profile import (
    ProfileValidationError,
    load_owner_profile,
    validate_profile,
)

VALID_PROFILE = {
    "profile_id": "owner-default",
    "name": "Proprietario",
    "scope": "global",
    "research_depth": "normal",
    "code_reuse_aggressiveness": "normal",
    "local_first": True,
    "paid_api_policy": "budget_limited",
    "confirmation_mode": "risky_only",
    "risk_tolerance": "normal",
    "speed_vs_quality": "balanced",
    "documentation_level": "normal",
    "testing_level": "normal",
    "search_sources": "allowlist",
    "sandbox_required": True,
    "reuse_requires_owner_confirmation": True,
    "max_sources_per_task": 5,
    "max_estimated_cost": 0.5,
    "stop_when_uncertain": True,
}


class TestValidateProfile(unittest.TestCase):
    def test_valid_profile_has_no_errors(self):
        self.assertEqual(validate_profile(VALID_PROFILE), [])

    def test_missing_required_field_is_reported(self):
        broken = dict(VALID_PROFILE)
        del broken["risk_tolerance"]
        errors = validate_profile(broken)
        self.assertTrue(any("risk_tolerance" in e for e in errors))

    def test_bad_enum_value_is_reported(self):
        broken = dict(VALID_PROFILE, research_depth="infinito")
        errors = validate_profile(broken)
        self.assertTrue(any("research_depth" in e for e in errors))


class TestLoadOwnerProfile(unittest.TestCase):
    def test_missing_source_raises_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "does_not_exist.json"
            dest = Path(tmp) / "data" / "behavior" / "owner_default.json"
            with self.assertRaises(ProfileValidationError):
                load_owner_profile(source_path=source, dest_path=dest)

    def test_valid_source_is_copied_and_returned(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "owner_default.json"
            source.write_text(json.dumps(VALID_PROFILE), encoding="utf-8")
            dest = Path(tmp) / "data" / "behavior" / "owner_default.json"
            profile = load_owner_profile(source_path=source, dest_path=dest)
            self.assertEqual(profile["profile_id"], "owner-default")
            self.assertTrue(dest.exists())

    def test_second_call_reads_the_copy_without_the_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "owner_default.json"
            source.write_text(json.dumps(VALID_PROFILE), encoding="utf-8")
            dest = Path(tmp) / "data" / "behavior" / "owner_default.json"
            load_owner_profile(source_path=source, dest_path=dest)
            source.unlink()
            profile = load_owner_profile(source_path=source, dest_path=dest)
            self.assertEqual(profile["profile_id"], "owner-default")

    def test_invalid_profile_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "owner_default.json"
            broken = dict(VALID_PROFILE, confirmation_mode="mai")
            source.write_text(json.dumps(broken), encoding="utf-8")
            dest = Path(tmp) / "data" / "behavior" / "owner_default.json"
            with self.assertRaises(ProfileValidationError):
                load_owner_profile(source_path=source, dest_path=dest)


if __name__ == "__main__":
    unittest.main()
