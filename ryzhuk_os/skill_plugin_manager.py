"""Skill/plugin marketplace manager.

Handles discovery metadata, quarantine, license/security approval, versions and removal.
It deliberately does not execute or install arbitrary online code: installation is a
controlled transition that must pass all gates and can be audited.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable


class PackageState(str, Enum):
    DISCOVERED = "discovered"
    QUARANTINED = "quarantined"
    APPROVED = "approved"
    INSTALLED = "installed"
    DISABLED = "disabled"
    REJECTED = "rejected"


class PackageError(RuntimeError):
    pass


@dataclass(frozen=True)
class PackageManifest:
    package_id: str
    name: str
    version: str
    source_url: str
    kind: str
    license_name: str
    checksum: str
    dependencies: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ()
    author: str = ""
    description: str = ""


@dataclass
class ManagedPackage:
    manifest: PackageManifest
    state: PackageState = PackageState.DISCOVERED
    security_ok: bool = False
    license_ok: bool = False
    approved: bool = False
    installed_version: str | None = None
    history: list[dict[str, str]] = field(default_factory=list)


class SkillPluginManager:
    def __init__(self, *, audit: Callable[[dict], None] | None = None) -> None:
        self._packages: dict[str, ManagedPackage] = {}
        self._audit = audit

    def discover(self, manifest: PackageManifest) -> ManagedPackage:
        if not manifest.package_id.strip() or not manifest.checksum.strip():
            raise PackageError("package_id and checksum are required")
        package = ManagedPackage(manifest=manifest, state=PackageState.QUARANTINED)
        self._packages[manifest.package_id] = package
        self._record(package, "discover")
        return package

    def get(self, package_id: str) -> ManagedPackage:
        try:
            return self._packages[package_id]
        except KeyError as exc:
            raise PackageError(f"unknown package: {package_id}") from exc

    def verify(self, package_id: str, *, security_ok: bool, license_ok: bool) -> None:
        package = self.get(package_id)
        package.security_ok = security_ok
        package.license_ok = license_ok
        if not security_ok or not license_ok:
            package.state = PackageState.REJECTED
            self._record(package, "verify-rejected")
            return
        package.state = PackageState.QUARANTINED
        self._record(package, "verify-passed")

    def approve(self, package_id: str) -> None:
        package = self.get(package_id)
        if not package.security_ok or not package.license_ok:
            raise PackageError("security and license verification are required")
        package.approved = True
        package.state = PackageState.APPROVED
        self._record(package, "approve")

    def install(
        self, package_id: str, installer: Callable[[PackageManifest], None]
    ) -> None:
        package = self.get(package_id)
        if package.state is not PackageState.APPROVED or not package.approved:
            raise PackageError(
                "package must be explicitly approved before installation"
            )
        installer(package.manifest)
        package.state = PackageState.INSTALLED
        package.installed_version = package.manifest.version
        self._record(package, "install")

    def disable(self, package_id: str) -> None:
        package = self.get(package_id)
        if package.state is not PackageState.INSTALLED:
            raise PackageError("only installed packages can be disabled")
        package.state = PackageState.DISABLED
        self._record(package, "disable")

    def remove(
        self, package_id: str, remover: Callable[[PackageManifest], None]
    ) -> None:
        package = self.get(package_id)
        if package.state not in {PackageState.INSTALLED, PackageState.DISABLED}:
            raise PackageError("only installed or disabled packages can be removed")
        remover(package.manifest)
        package.state = PackageState.REJECTED
        self._record(package, "remove")

    def update(self, package_id: str, manifest: PackageManifest) -> ManagedPackage:
        package = self.get(package_id)
        package.manifest = manifest
        package.state = PackageState.QUARANTINED
        package.approved = False
        package.security_ok = False
        package.license_ok = False
        package.installed_version = None
        self._record(package, "update-quarantine")
        return package

    def list(self, state: PackageState | None = None) -> tuple[ManagedPackage, ...]:
        values = tuple(self._packages.values())
        return tuple(item for item in values if state is None or item.state is state)

    def snapshot(self) -> list[dict]:
        """Serializable state used by the durable SQLite settings store.

        Only package metadata and audit history are persisted; no downloaded
        content, credentials or executable code is stored here.
        """
        return [
            {
                "manifest": {
                    "packageId": item.manifest.package_id,
                    "name": item.manifest.name,
                    "version": item.manifest.version,
                    "sourceUrl": item.manifest.source_url,
                    "kind": item.manifest.kind,
                    "license": item.manifest.license_name,
                    "checksum": item.manifest.checksum,
                    "dependencies": list(item.manifest.dependencies),
                    "capabilities": list(item.manifest.capabilities),
                    "permissions": list(item.manifest.permissions),
                    "author": item.manifest.author,
                    "description": item.manifest.description,
                },
                "state": item.state.value,
                "securityOk": item.security_ok,
                "licenseOk": item.license_ok,
                "approved": item.approved,
                "installedVersion": item.installed_version,
                "history": list(item.history),
            }
            for item in self._packages.values()
        ]

    def restore(self, snapshot: list[dict]) -> None:
        """Restore persisted state without emitting audit events."""
        self._packages.clear()
        for raw in snapshot if isinstance(snapshot, list) else []:
            if not isinstance(raw, dict):
                continue
            manifest_raw = raw.get("manifest")
            if not isinstance(manifest_raw, dict):
                continue
            try:
                manifest = PackageManifest(
                    package_id=str(manifest_raw.get("packageId") or ""),
                    name=str(manifest_raw.get("name") or ""),
                    version=str(manifest_raw.get("version") or ""),
                    source_url=str(manifest_raw.get("sourceUrl") or ""),
                    kind=str(manifest_raw.get("kind") or "skill"),
                    license_name=str(manifest_raw.get("license") or ""),
                    checksum=str(manifest_raw.get("checksum") or ""),
                    dependencies=tuple(
                        str(x) for x in (manifest_raw.get("dependencies") or [])
                    ),
                    capabilities=tuple(
                        str(x) for x in (manifest_raw.get("capabilities") or [])
                    ),
                    permissions=tuple(
                        str(x) for x in (manifest_raw.get("permissions") or [])
                    ),
                    author=str(manifest_raw.get("author") or ""),
                    description=str(manifest_raw.get("description") or ""),
                )
                if not manifest.package_id.strip() or not manifest.checksum.strip():
                    continue
                state = PackageState(
                    str(raw.get("state") or PackageState.QUARANTINED.value)
                )
                history = raw.get("history") or []
                if not isinstance(history, list):
                    history = []
                self._packages[manifest.package_id] = ManagedPackage(
                    manifest=manifest,
                    state=state,
                    security_ok=bool(raw.get("securityOk")),
                    license_ok=bool(raw.get("licenseOk")),
                    approved=bool(raw.get("approved")),
                    installed_version=(
                        str(raw["installedVersion"])
                        if raw.get("installedVersion")
                        else None
                    ),
                    history=[
                        dict(event) for event in history if isinstance(event, dict)
                    ],
                )
            except (TypeError, ValueError):
                continue

    def _record(self, package: ManagedPackage, action: str) -> None:
        event = {
            "package": package.manifest.package_id,
            "version": package.manifest.version,
            "action": action,
        }
        package.history.append(event)
        if self._audit:
            self._audit(event)
