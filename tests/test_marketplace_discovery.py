import unittest

from ryzhuk_os.marketplace_discovery import MCPRegistryDiscovery, SafeJsonFetcher


class FakeFetcher:
    def __init__(self, payloads):
        self.payloads = payloads

    def get(self, url):
        return self.payloads[url]


class MarketplaceDiscoveryTests(unittest.TestCase):
    def test_discover_maps_registry_metadata_without_installing(self):
        url = "https://registry.modelcontextprotocol.io/v0.1/servers?limit=30&version=latest"
        fetcher = FakeFetcher(
            {
                url: {
                    "servers": [
                        {
                            "name": "io.github.example/demo",
                            "version": "1.2.0",
                            "description": "Demo",
                            "repository": {"url": "https://github.com/example/demo"},
                            "packages": [{"registryType": "npm", "identifier": "demo"}],
                            "status": "active",
                        }
                    ],
                    "metadata": {"count": 1},
                }
            }
        )
        records = MCPRegistryDiscovery(fetcher).discover()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].package_id, "io.github.example/demo")
        self.assertEqual(records[0].version, "1.2.0")
        self.assertFalse(records[0].installable)

    def test_latest_encodes_server_name(self):
        url = (
            "https://registry.modelcontextprotocol.io/v0.1/servers/"
            "io.github.example%2Fdemo/versions/latest"
        )
        fetcher = FakeFetcher(
            {
                url: {
                    "server": {
                        "name": "io.github.example/demo",
                        "version": "2.0.0",
                        "description": "New",
                    }
                }
            }
        )
        record = MCPRegistryDiscovery(fetcher).latest("io.github.example/demo")
        self.assertIsNotNone(record)
        self.assertEqual(record.version, "2.0.0")

    def test_github_discovery_is_metadata_only(self):
        from ryzhuk_os.marketplace_discovery import GitHubRepositoryDiscovery

        url = "https://api.github.com/search/repositories?q=mcp&per_page=20&sort=updated&order=desc"
        fetcher = FakeFetcher(
            {
                url: {
                    "items": [
                        {
                            "full_name": "example/demo",
                            "name": "demo",
                            "html_url": "https://github.com/example/demo",
                            "description": "Demo MCP",
                            "license": {"spdx_id": "MIT"},
                            "stargazers_count": 10,
                            "forks_count": 2,
                            "updated_at": "2026-10-06T00:00:00Z",
                            "default_branch": "main",
                            "topics": ["mcp"],
                        }
                    ]
                }
            }
        )
        records = GitHubRepositoryDiscovery(fetcher).discover(search="mcp")
        self.assertEqual(records[0].package_id, "example/demo")
        self.assertEqual(records[0].license_name, "MIT")
        self.assertFalse(records[0].installable)

    def test_safe_json_fetcher_rejects_non_https(self):
        with self.assertRaises(Exception):
            SafeJsonFetcher().get("http://example.com/data.json")


if __name__ == "__main__":
    unittest.main()
