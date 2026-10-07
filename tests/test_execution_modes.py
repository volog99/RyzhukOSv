import os
import unittest

from ryzhuk_os.execution_modes import (
    ExecutionMode,
    ExecutionModeError,
    ExecutionProfile,
    resolve_profile,
)


class ExecutionModesTests(unittest.TestCase):
    def test_local_api_is_default_and_can_execute(self):
        old = os.environ.pop("RYZHUKOS_EXECUTION_MODE", None)
        try:
            profile = ExecutionProfile.from_env()
        finally:
            if old is not None:
                os.environ["RYZHUKOS_EXECUTION_MODE"] = old
        self.assertEqual(profile.mode, ExecutionMode.LOCAL_API)
        self.assertTrue(profile.api_agents)
        profile.require_mutation()
        profile.require_execution()

    def test_staging_is_mutable_but_cannot_deploy_implicitly(self):
        profile = resolve_profile("staging")
        self.assertTrue(profile.allow_code_mutation)
        self.assertTrue(profile.allow_code_execution)
        self.assertFalse(profile.allow_production_deploy)
        self.assertEqual(profile.target, "staging")
        with self.assertRaises(ExecutionModeError):
            profile.require_production_deploy()

    def test_production_is_read_only(self):
        profile = resolve_profile(ExecutionMode.PRODUCTION)
        self.assertTrue(profile.production_read_only)
        self.assertFalse(profile.allow_code_mutation)
        self.assertFalse(profile.allow_code_execution)
        with self.assertRaises(ExecutionModeError):
            profile.require_mutation()
        with self.assertRaises(ExecutionModeError):
            profile.require_execution()

    def test_hybrid_keeps_cloud_optional(self):
        profile = resolve_profile("hybrid")
        self.assertTrue(profile.cloud_enabled)
        self.assertTrue(profile.allow_code_mutation)
        self.assertTrue(profile.api_agents)

    def test_invalid_mode_fails_closed(self):
        with self.assertRaises(ExecutionModeError):
            resolve_profile("anything-else")


if __name__ == "__main__":
    unittest.main()
