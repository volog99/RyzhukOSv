import unittest

from ryzhuk_os.skill_plugin_manager import (
    PackageError,
    PackageManifest,
    PackageState,
    SkillPluginManager,
)


def manifest(version="1.0.0"):
    return PackageManifest(
        package_id="example.skill",
        name="Example",
        version=version,
        source_url="https://example.invalid/skill",
        kind="skill",
        license_name="MIT",
        checksum="abc123",
    )


class SkillPluginManagerTests(unittest.TestCase):
    def test_discovery_starts_in_quarantine(self):
        manager = SkillPluginManager()
        item = manager.discover(manifest())
        self.assertEqual(item.state, PackageState.QUARANTINED)

    def test_install_requires_security_license_and_approval(self):
        manager = SkillPluginManager()
        manager.discover(manifest())
        with self.assertRaises(PackageError):
            manager.install("example.skill", lambda _: None)
        manager.verify("example.skill", security_ok=True, license_ok=True)
        manager.approve("example.skill")
        called = []
        manager.install("example.skill", lambda value: called.append(value.version))
        self.assertEqual(called, ["1.0.0"])
        self.assertEqual(manager.get("example.skill").state, PackageState.INSTALLED)

    def test_failed_verification_rejects(self):
        manager = SkillPluginManager()
        manager.discover(manifest())
        manager.verify("example.skill", security_ok=False, license_ok=True)
        self.assertEqual(manager.get("example.skill").state, PackageState.REJECTED)

    def test_update_returns_to_quarantine(self):
        manager = SkillPluginManager()
        manager.discover(manifest())
        manager.verify("example.skill", security_ok=True, license_ok=True)
        manager.approve("example.skill")
        manager.install("example.skill", lambda _: None)
        manager.update("example.skill", manifest("2.0.0"))
        self.assertEqual(manager.get("example.skill").state, PackageState.QUARANTINED)

    def test_snapshot_and_restore_survive_restart(self):
        manager = SkillPluginManager()
        manager.discover(manifest())
        manager.verify("example.skill", security_ok=True, license_ok=True)
        manager.approve("example.skill")
        manager.install("example.skill", lambda _: None)
        snapshot = manager.snapshot()

        restored = SkillPluginManager()
        restored.restore(snapshot)
        item = restored.get("example.skill")
        self.assertEqual(item.state, PackageState.INSTALLED)
        self.assertEqual(item.installed_version, "1.0.0")
        self.assertEqual(item.manifest.checksum, "abc123")
        self.assertGreaterEqual(len(item.history), 4)

    def test_disable_and_remove(self):
        manager = SkillPluginManager()
        manager.discover(manifest())
        manager.verify("example.skill", security_ok=True, license_ok=True)
        manager.approve("example.skill")
        manager.install("example.skill", lambda _: None)
        manager.disable("example.skill")
        manager.remove("example.skill", lambda _: None)
        self.assertEqual(manager.get("example.skill").state, PackageState.REJECTED)


if __name__ == "__main__":
    unittest.main()
