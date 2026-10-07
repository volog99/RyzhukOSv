"""Safe online discovery for the RyzhukOS marketplace.

Discovery is metadata-only: it never installs or executes a discovered package.
The official MCP Registry is consumed through its documented read-only v0.1 API.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any


class MarketplaceDiscoveryError(RuntimeError):
    pass


@dataclass(frozen=True)
class DiscoveryRecord:
    source_id: str
    package_id: str
    name: str
    version: str
    kind: str
    description: str
    source_url: str
    license_name: str
    repository_url: str
    status: str
    installable: bool
    metadata: dict[str, Any]


class SafeJsonFetcher:
    """HTTPS-only JSON reader with SSRF and response-size protections."""

    def __init__(self, *, max_bytes: int = 2_000_000, timeout: float = 15.0):
        self.max_bytes = max_bytes
        self.timeout = timeout

    def get(self, url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise MarketplaceDiscoveryError("discovery source must use HTTPS")
        self._reject_private_host(parsed.hostname)
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": "RyzhukOS-Marketplace/1",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                final = urllib.parse.urlparse(response.geturl())
                if final.scheme != "https" or not final.hostname:
                    raise MarketplaceDiscoveryError("redirect target must use HTTPS")
                self._reject_private_host(final.hostname)
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = response.read(min(64 * 1024, self.max_bytes - total + 1))
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > self.max_bytes:
                        raise MarketplaceDiscoveryError(
                            "discovery response exceeds size limit"
                        )
                    chunks.append(chunk)
                value = json.loads(b"".join(chunks).decode("utf-8"))
                if not isinstance(value, dict):
                    raise MarketplaceDiscoveryError(
                        "discovery response must be an object"
                    )
                return value
        except MarketplaceDiscoveryError:
            raise
        except Exception as error:
            raise MarketplaceDiscoveryError(
                "discovery request failed: " + str(error)
            ) from error

    @staticmethod
    def _reject_private_host(hostname: str) -> None:
        try:
            addresses = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
        except OSError as error:
            raise MarketplaceDiscoveryError("cannot resolve discovery host") from error
        for address in {item[4][0] for item in addresses}:
            ip = ipaddress.ip_address(address)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise MarketplaceDiscoveryError(
                    "private/local discovery hosts are not allowed"
                )


class MCPRegistryDiscovery:
    """Read-only adapter for the official MCP Registry v0.1 API."""

    source_id = "mcp-registry"
    base_url = "https://registry.modelcontextprotocol.io"

    def __init__(self, fetcher: SafeJsonFetcher | None = None):
        self.fetcher = fetcher or SafeJsonFetcher()

    def latest(self, package_id: str) -> DiscoveryRecord | None:
        encoded = urllib.parse.quote(package_id.strip(), safe="")
        payload = self.fetcher.get(
            f"{self.base_url}/v0.1/servers/{encoded}/versions/latest"
        )
        server = (
            payload.get("server")
            if isinstance(payload.get("server"), dict)
            else payload
        )
        if not isinstance(server, dict):
            return None
        name = str(server.get("name") or package_id).strip()
        version = str(server.get("version") or "").strip()
        if not version:
            return None
        repository = server.get("repository") or {}
        if not isinstance(repository, dict):
            repository = {}
        repository_url = str(repository.get("url") or "").strip()
        return DiscoveryRecord(
            source_id=self.source_id,
            package_id=name,
            name=str(server.get("title") or name),
            version=version,
            kind="mcp",
            description=str(server.get("description") or ""),
            source_url=repository_url or str(server.get("websiteUrl") or "").strip(),
            license_name=str(server.get("license") or "").strip(),
            repository_url=repository_url,
            status=str(server.get("status") or "active"),
            installable=False,
            metadata={
                "publishedAt": server.get("publishedAt"),
                "updatedAt": server.get("updatedAt"),
                "packages": server.get("packages") or [],
                "versionDetail": server.get("versionDetail"),
            },
        )

    def discover(
        self, *, search: str = "", limit: int = 30, latest_only: bool = True
    ) -> tuple[DiscoveryRecord, ...]:
        limit = max(1, min(int(limit), 100))
        params = {"limit": str(limit)}
        if search.strip():
            params["search"] = search.strip()
        if latest_only:
            params["version"] = "latest"
        url = self.base_url + "/v0.1/servers?" + urllib.parse.urlencode(params)
        payload = self.fetcher.get(url)
        records: list[DiscoveryRecord] = []
        for server in payload.get("servers") or []:
            if not isinstance(server, dict):
                continue
            name = str(server.get("name") or "").strip()
            version = str(server.get("version") or "").strip()
            if not name or not version:
                continue
            repository = server.get("repository") or {}
            if not isinstance(repository, dict):
                repository = {}
            repository_url = str(repository.get("url") or "").strip()
            packages = server.get("packages") or []
            # Registry metadata is useful for discovery even when no installable
            # SKILL.md exists. Such entries remain metadata-only.
            installable = False
            source_url = repository_url or str(server.get("websiteUrl") or "").strip()
            license_name = str(server.get("license") or "").strip()
            records.append(
                DiscoveryRecord(
                    source_id=self.source_id,
                    package_id=name,
                    name=str(server.get("title") or name),
                    version=version,
                    kind="mcp",
                    description=str(server.get("description") or ""),
                    source_url=source_url,
                    license_name=license_name,
                    repository_url=repository_url,
                    status=str(server.get("status") or "active"),
                    installable=installable,
                    metadata={
                        "publishedAt": server.get("publishedAt"),
                        "updatedAt": server.get("updatedAt"),
                        "packages": packages,
                        "versionDetail": server.get("versionDetail"),
                    },
                )
            )
        return tuple(records)


class GitHubRepositoryDiscovery:
    """Read-only public GitHub repository discovery for MCP/skill candidates."""

    source_id = "github"
    base_url = "https://api.github.com"

    def __init__(self, fetcher: SafeJsonFetcher | None = None):
        self.fetcher = fetcher or SafeJsonFetcher()

    def discover(self, *, search: str, limit: int = 20) -> tuple[DiscoveryRecord, ...]:
        if not search.strip():
            raise MarketplaceDiscoveryError("GitHub discovery requires a search term")
        limit = max(1, min(int(limit), 50))
        query = urllib.parse.quote(search.strip(), safe="")
        payload = self.fetcher.get(
            f"{self.base_url}/search/repositories?q={query}&per_page={limit}&sort=updated&order=desc"
        )
        records: list[DiscoveryRecord] = []
        for repo in payload.get("items") or []:
            if not isinstance(repo, dict):
                continue
            full_name = str(repo.get("full_name") or "").strip()
            if not full_name:
                continue
            license_data = repo.get("license") or {}
            if not isinstance(license_data, dict):
                license_data = {}
            records.append(
                DiscoveryRecord(
                    source_id=self.source_id,
                    package_id=full_name,
                    name=str(repo.get("name") or full_name),
                    version="repository",
                    kind="github-repository",
                    description=str(repo.get("description") or ""),
                    source_url=str(repo.get("html_url") or ""),
                    license_name=str(license_data.get("spdx_id") or "").strip(),
                    repository_url=str(repo.get("html_url") or ""),
                    status="archived" if repo.get("archived") else "active",
                    installable=False,
                    metadata={
                        "stars": repo.get("stargazers_count", 0),
                        "forks": repo.get("forks_count", 0),
                        "updatedAt": repo.get("updated_at"),
                        "defaultBranch": repo.get("default_branch"),
                        "topics": repo.get("topics") or [],
                    },
                )
            )
        return tuple(records)


def records_as_dict(records: tuple[DiscoveryRecord, ...]) -> list[dict[str, Any]]:
    return [asdict(record) for record in records]


def find_update(
    records: tuple[DiscoveryRecord, ...], package_id: str, installed_version: str | None
) -> DiscoveryRecord | None:
    candidates = [
        item
        for item in records
        if item.package_id == package_id and item.status != "deleted"
    ]
    if not candidates or not installed_version:
        return candidates[0] if candidates else None
    latest = candidates[0]
    if latest.version != installed_version:
        return latest
    return None
