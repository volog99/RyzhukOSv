import hashlib
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.marketplace_installer import (
    DownloadedPackage,
    GovernedMarketplaceInstaller,
    MarketplaceInstallError,
)
from ryzhuk_os.provenance import checksum
from ryzhuk_os.secure_tool_runtime import SecureToolRuntime, ToolRuntimeError
from ryzhuk_os.skill_plugin_manager import PackageManifest, SkillPluginManager


class MarketplaceInstallerTests(unittest.TestCase):
    def manifest(self, content: bytes) -> PackageManifest:
        return PackageManifest(
            package_id="demo.skill",
            name="Demo Skill",
            version="1.0.0",
            source_url="https://example.com/demo/SKILL.md",
            kind="skill",
            license_name="MIT",
            checksum=checksum(content),
            permissions=(),
        )

    def test_approved_skill_is_verified_and_installed(self):
        content = b"---\nname: demo\ndescription: Demo\n---\n\nDo the work.\n"
        manager = SkillPluginManager()
        manifest = self.manifest(content)
        manager.discover(manifest)
        manager.verify(manifest.package_id, security_ok=True, license_ok=True)
        manager.approve(manifest.package_id)

        with tempfile.TemporaryDirectory() as directory:
            runtime = SecureToolRuntime()
            installer = GovernedMarketplaceInstaller(
                runtime,
                skills_root=Path(directory),
                fetch=lambda _url: DownloadedPackage(
                    content, "text/markdown", manifest.source_url
                ),
            )
            result = installer.install(manager.get(manifest.package_id))
            self.assertEqual(result["state"], "installed")
            self.assertTrue((Path(directory) / "demo" / "SKILL.md").is_file())
            self.assertEqual(runtime.get("marketplace:demo.skill").status, "approved")

    def test_preflight_validates_approved_skill(self):
        content = b"---\nname: demo\ndescription: Demo\n---\n\nDo the work.\n"
        manager = SkillPluginManager()
        manifest = self.manifest(content)
        manager.discover(manifest)
        manager.verify(manifest.package_id, security_ok=True, license_ok=True)
        manager.approve(manifest.package_id)
        installer = GovernedMarketplaceInstaller(
            SecureToolRuntime(),
            fetch=lambda _url: DownloadedPackage(
                content, "text/markdown", manifest.source_url
            ),
        )
        report = installer.preflight(manager.get(manifest.package_id))
        self.assertTrue(report["securityOk"])
        self.assertTrue(report["licenseOk"])
        self.assertEqual(report["sha256"], manifest.checksum)

    def test_checksum_mismatch_fails_before_install(self):
        content = b"---\nname: demo\ndescription: Demo\n---\n"
        manager = SkillPluginManager()
        manifest = self.manifest(content)
        manager.discover(manifest)
        manager.verify(manifest.package_id, security_ok=True, license_ok=True)
        manager.approve(manifest.package_id)

        installer = GovernedMarketplaceInstaller(
            SecureToolRuntime(),
            fetch=lambda _url: DownloadedPackage(
                b"tampered", "text/plain", manifest.source_url
            ),
        )
        with self.assertRaises(MarketplaceInstallError):
            installer.install(manager.get(manifest.package_id))

    def test_non_skill_package_is_fail_closed(self):
        content = b"binary"
        manifest = PackageManifest(
            package_id="demo.plugin",
            name="Plugin",
            version="1.0.0",
            source_url="https://example.com/plugin.zip",
            kind="plugin",
            license_name="MIT",
            checksum=checksum(content),
        )
        manager = SkillPluginManager()
        manager.discover(manifest)
        manager.verify(manifest.package_id, security_ok=True, license_ok=True)
        manager.approve(manifest.package_id)
        with self.assertRaises(MarketplaceInstallError):
            GovernedMarketplaceInstaller(
                SecureToolRuntime(),
                fetch=lambda _url: DownloadedPackage(
                    content, "application/zip", manifest.source_url
                ),
            ).install(manager.get(manifest.package_id))


if __name__ == "__main__":
    unittest.main()
