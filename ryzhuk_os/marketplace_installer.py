"""Governed installer bridge for the skill/plugin marketplace.

Downloads are treated as untrusted input. The bridge verifies HTTPS, size limits and
SHA-256 before registration in SecureToolRuntime. Only approved, non-executable skill
packages are written into the local skill store; arbitrary plugin execution is never
performed by this module.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .provenance import checksum
from .secure_tool_runtime import SecureToolRuntime, ToolManifest, ToolRuntimeError
from .skill_plugin_manager import ManagedPackage
from .skills import parse_skill, save_skill


class MarketplaceInstallError(RuntimeError):
    pass


@dataclass(frozen=True)
class DownloadedPackage:
    content: bytes
    content_type: str
    final_url: str


class HttpPackageFetcher:
    """Minimal HTTPS fetcher with SSRF and size guardrails."""

    def __init__(self, *, max_bytes: int = 2_000_000, timeout: float = 15.0):
        self.max_bytes = max_bytes
        self.timeout = timeout

    def fetch(self, url: str) -> DownloadedPackage:
        parsed = urllib.parse.urlparse((url or "").strip())
        if parsed.scheme != "https" or not parsed.hostname:
            raise MarketplaceInstallError("package source must use HTTPS")
        self._reject_private_host(parsed.hostname)
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "RyzhukOS-Marketplace/1"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                final = response.geturl()
                final_parsed = urllib.parse.urlparse(final)
                if final_parsed.scheme != "https" or not final_parsed.hostname:
                    raise MarketplaceInstallError("redirect target must use HTTPS")
                self._reject_private_host(final_parsed.hostname)
                declared = int(response.headers.get("Content-Length") or 0)
                if declared > self.max_bytes:
                    raise MarketplaceInstallError("package exceeds download size limit")
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = response.read(min(64 * 1024, self.max_bytes - total + 1))
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > self.max_bytes:
                        raise MarketplaceInstallError(
                            "package exceeds download size limit"
                        )
                    chunks.append(chunk)
                return DownloadedPackage(
                    b"".join(chunks),
                    response.headers.get("Content-Type", ""),
                    final,
                )
        except MarketplaceInstallError:
            raise
        except Exception as error:
            raise MarketplaceInstallError(
                "package download failed: " + str(error)
            ) from error

    @staticmethod
    def _reject_private_host(hostname: str) -> None:
        try:
            addresses = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
        except OSError as error:
            raise MarketplaceInstallError("cannot resolve package host") from error
        for address in {item[4][0] for item in addresses}:
            ip = ipaddress.ip_address(address)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise MarketplaceInstallError(
                    "private/local package hosts are not allowed"
                )


class GovernedMarketplaceInstaller:
    """Connects approved marketplace records to SecureToolRuntime."""

    def __init__(
        self,
        runtime: SecureToolRuntime,
        *,
        fetcher: HttpPackageFetcher | None = None,
        skills_root: Path | None = None,
        fetch: Callable[[str], DownloadedPackage] | None = None,
    ):
        self.runtime = runtime
        self.fetcher = fetcher or HttpPackageFetcher()
        self.skills_root = skills_root
        self._fetch = fetch or self.fetcher.fetch

    def preflight(self, package: ManagedPackage) -> dict:
        """Verify an approved skill before installation without mutating runtime."""
        if not package.approved or package.state.value != "approved":
            raise MarketplaceInstallError("package must be explicitly approved")
        if package.manifest.kind.lower() != "skill":
            raise MarketplaceInstallError(
                "automatic preflight supports only skill packages"
            )
        if not package.manifest.license_name.strip():
            raise MarketplaceInstallError("package license is missing")
        parsed = urllib.parse.urlparse(package.manifest.source_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise MarketplaceInstallError("package source must use HTTPS")
        downloaded = self._fetch(package.manifest.source_url)
        digest = checksum(downloaded.content)
        if digest != package.manifest.checksum:
            raise MarketplaceInstallError("download checksum does not match manifest")
        try:
            text = downloaded.content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise MarketplaceInstallError("skill package must be UTF-8 text") from error
        skill = parse_skill(text)
        if skill is None:
            raise MarketplaceInstallError("downloaded package is not a valid SKILL.md")
        return {
            "securityOk": True,
            "licenseOk": True,
            "sha256": digest,
            "skill": skill["name"],
            "finalUrl": downloaded.final_url,
        }

    def install(self, package: ManagedPackage) -> dict:
        if not package.approved or package.state.value != "approved":
            raise MarketplaceInstallError("package must be explicitly approved")
        if package.manifest.kind.lower() != "skill":
            raise MarketplaceInstallError(
                "automatic installer supports only non-executable skill packages"
            )
        downloaded = self._fetch(package.manifest.source_url)
        digest = checksum(downloaded.content)
        if digest != package.manifest.checksum:
            raise MarketplaceInstallError("download checksum does not match manifest")

        try:
            text = downloaded.content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise MarketplaceInstallError("skill package must be UTF-8 text") from error
        skill = parse_skill(text)
        if skill is None:
            raise MarketplaceInstallError("downloaded package is not a valid SKILL.md")

        capabilities = tuple(sorted(set(package.manifest.permissions) | {"read"}))
        manifest = ToolManifest(
            tool_id="marketplace:" + package.manifest.package_id,
            version=package.manifest.version,
            capabilities=capabilities,
            trusted=False,
            network=False,
            filesystem="worktree",
            sha256=digest,
            provenance=(package.manifest.source_url, digest),
        )
        try:
            record = self.runtime.register(manifest, content=downloaded.content)
            self.runtime.approve(record.manifest.tool_id)
        except ToolRuntimeError as error:
            raise MarketplaceInstallError(str(error)) from error

        if self.skills_root is not None:
            save_skill(
                skill["name"],
                skill["description"],
                skill["body"],
                root=self.skills_root,
                requires=skill.get("requires", ()),
            )
        return {
            "packageId": package.manifest.package_id,
            "toolId": record.manifest.tool_id,
            "version": package.manifest.version,
            "sha256": digest,
            "skill": skill["name"],
            "state": "installed",
        }
