import unittest

from ryzhuk_os.capability_registry import CapabilityRegistry, ToolClass, ToolManifest
from ryzhuk_os.contracts.common import ContractValidationError


def manifest(name="fs-read", **overrides):
    base = {
        "name": name,
        "version": "1.0.0",
        "author": "office-web",
        "signature": "sha256:abc123",
        "inputs": ("path",),
        "outputs": ("content",),
        "required_capabilities": ("coding-strong",),
    }
    base.update(overrides)
    return ToolManifest(**base)


class TestManifest(unittest.TestCase):
    def test_a_minimal_manifest_is_valid_and_starts_quarantined(self):
        tool = manifest()
        self.assertEqual(tool.tool_class, ToolClass.QUARANTINE)
        self.assertFalse(tool.network)
        self.assertFalse(tool.needs_secrets)

    def test_required_fields_are_checked(self):
        for field in ("name", "version", "author", "signature"):
            with self.subTest(field=field):
                with self.assertRaises(ContractValidationError):
                    manifest(**{field: " "})

    def test_inputs_and_outputs_are_required(self):
        with self.assertRaises(ContractValidationError):
            manifest(inputs=())
        with self.assertRaises(ContractValidationError):
            manifest(outputs=())

    def test_unknown_capabilities_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            manifest(required_capabilities=("volo-ipersonico",))

    def test_a_non_positive_timeout_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            manifest(timeout_seconds=0)


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = CapabilityRegistry()

    def test_a_fresh_tool_is_not_available_until_promoted(self):
        self.registry.register(manifest("fs-read"))
        self.assertEqual(self.registry.available(), ())
        self.assertEqual(self.registry.class_of("fs-read"), ToolClass.QUARANTINE)

    def test_promotion_makes_the_tool_available(self):
        self.registry.register(manifest("fs-read"))
        self.registry.promote("fs-read", ToolClass.CORE_TRUSTED)
        self.assertEqual(self.registry.available(), ("fs-read",))

    def test_an_update_goes_back_to_quarantine(self):
        self.registry.register(manifest("fs-read", tool_class=ToolClass.CORE_TRUSTED))
        self.registry.update(manifest("fs-read", version="2.0.0"))
        self.assertEqual(self.registry.class_of("fs-read"), ToolClass.QUARANTINE)

    def test_quarantine_needs_a_reason(self):
        self.registry.register(manifest("fs-read"))
        with self.assertRaises(ContractValidationError):
            self.registry.quarantine("fs-read", "   ")

    def test_promotion_to_quarantine_is_rejected(self):
        self.registry.register(manifest("fs-read"))
        with self.assertRaises(ContractValidationError):
            self.registry.promote("fs-read", ToolClass.QUARANTINE)

    def test_an_unknown_tool_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            self.registry.get("nonesiste")


class TestConsentAndLease(unittest.TestCase):
    def setUp(self):
        self.registry = CapabilityRegistry()
        self.registry.register(manifest("fs-read", tool_class=ToolClass.CORE_TRUSTED))

    def test_network_side_effects_and_secrets_need_consent(self):
        self.assertFalse(self.registry.requires_consent("fs-read"))
        self.registry.register(
            manifest("http-get", network=True, tool_class=ToolClass.CORE_TRUSTED)
        )
        self.assertTrue(self.registry.requires_consent("http-get"))
        self.registry.register(
            manifest(
                "deploy", side_effects=("publish",), tool_class=ToolClass.CORE_TRUSTED
            )
        )
        self.assertTrue(self.registry.requires_consent("deploy"))
        self.registry.register(
            manifest("key-vault", needs_secrets=True, tool_class=ToolClass.CORE_TRUSTED)
        )
        self.assertTrue(self.registry.requires_consent("key-vault"))

    def test_dry_run_reports_missing_inputs_without_running(self):
        self.assertEqual(self.registry.dry_run("fs-read", {}), ("path",))
        self.assertEqual(self.registry.dry_run("fs-read", {"path": "/tmp/x"}), ())

    def test_a_quarantined_tool_cannot_be_leased(self):
        self.registry.register(manifest("fs-write"))
        with self.assertRaises(ContractValidationError):
            self.registry.lease_for(
                "fs-write",
                lease_id="lease-1",
                subject="agent:1",
                project_id="p",
                work_order_id="wo",
                environment="sandbox",
                use_limit=1,
                expires_at="2030-01-01T00:00:00Z",
            )

    def test_a_trusted_tool_gets_a_capability_lease(self):
        lease = self.registry.lease_for(
            "fs-read",
            lease_id="lease-1",
            subject="agent:1",
            project_id="p",
            work_order_id="wo",
            environment="sandbox",
            use_limit=2,
            expires_at="2030-01-01T00:00:00Z",
        )
        self.assertEqual(lease.action, "tool.fs-read")
        self.assertEqual(lease.resource, "fs-read")
        self.assertTrue(lease.allows("2029-01-01T00:00:00Z", 1))
        self.assertFalse(lease.allows("2029-01-01T00:00:00Z", 2))

    def test_the_audit_log_holds_only_metadata(self):
        self.registry.quarantine("fs-read", "firma non verificata")
        audit = self.registry.audit()
        self.assertTrue(any(record["action"] == "quarantine" for record in audit))
        for record in audit:
            self.assertNotIn("signature", record)


if __name__ == "__main__":
    unittest.main()
