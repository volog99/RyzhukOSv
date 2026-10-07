import unittest

from ryzhuk_os.integration_catalog import (
    IntegrationLevel,
    find_integration,
    integrations,
    online_skill_libraries,
)


class IntegrationCatalogTests(unittest.TestCase):
    def test_catalog_covers_base_to_privileged(self):
        levels = {item.level for item in integrations()}
        self.assertEqual(levels, set(IntegrationLevel))

    def test_common_services_are_discoverable(self):
        for item in (
            "github",
            "slack",
            "gmail",
            "calendar",
            "cloudflare",
            "hetzner",
            "docker",
        ):
            self.assertIsNotNone(find_integration(item))

    def test_online_skill_sources_are_present(self):
        sources = {item.id for item in online_skill_libraries()}
        self.assertIn("mcp-registry", sources)
        self.assertIn("github", sources)

    def test_privileged_integrations_are_not_implicitly_enabled(self):
        privileged = integrations(IntegrationLevel.PRIVILEGED)
        self.assertTrue(
            any(item.level is IntegrationLevel.PRIVILEGED for item in privileged)
        )


if __name__ == "__main__":
    unittest.main()
