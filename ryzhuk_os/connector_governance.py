"""Governance for configured MCP connectors.

The existing connectors transport remains responsible for protocol I/O. This
module is the admission layer: a connector can be discovered/configured without
being trusted, then verified, approved, disabled, and persisted. No connector is
started by this manager.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Callable
from urllib.parse import urlparse


class ConnectorGovernanceError(RuntimeError):
    pass


class ConnectorState(str, Enum):
    QUARANTINED = "quarantined"
    APPROVED = "approved"
    DISABLED = "disabled"
    REJECTED = "rejected"


@dataclass(frozen=True)
class ConnectorManifest:
    connector_id: str
    name: str
    kind: str = "mcp"
    endpoint: str = ""
    source_url: str = ""
    license_name: str = ""
    capabilities: tuple[str, ...] = ()
    network: bool = False
    permissions: tuple[str, ...] = ()
    version: str = "1.0.0"
    checksum: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.connector_id.strip() or not self.name.strip():
            raise ConnectorGovernanceError("connector_id and name are required")
        if self.endpoint:
            parsed = urlparse(self.endpoint)
            if parsed.scheme not in {"https", "stdio"}:
                raise ConnectorGovernanceError(
                    "connector endpoint must use HTTPS or stdio"
                )
            if parsed.scheme == "https" and not parsed.netloc:
                raise ConnectorGovernanceError("HTTPS connector endpoint is invalid")
            if parsed.scheme == "stdio" and not parsed.path:
                raise ConnectorGovernanceError("stdio connector endpoint is invalid")
        if self.network and "network" not in self.capabilities:
            raise ConnectorGovernanceError("network capability must be declared")
        if not self.license_name.strip():
            raise ConnectorGovernanceError("connector license is required")


@dataclass
class ManagedConnector:
    manifest: ConnectorManifest
    state: ConnectorState = ConnectorState.QUARANTINED
    security_verified: bool = False
    license_verified: bool = False
    approved_by: str = ""
    history: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class ConnectorAdmission:
    connector_id: str
    admitted: bool
    reason: str = ""


class ConnectorGovernance:
    """Persistent metadata/state; never starts or executes a connector."""

    def __init__(
        self, *, audit: Callable[[dict[str, Any]], None] | None = None
    ) -> None:
        self._items: dict[str, ManagedConnector] = {}
        self._audit = audit

    def discover(self, manifest: ConnectorManifest) -> ManagedConnector:
        manifest.validate()
        item = ManagedConnector(manifest=manifest)
        self._items[manifest.connector_id] = item
        self._record(item, "discover")
        return item

    def get(self, connector_id: str) -> ManagedConnector:
        try:
            return self._items[connector_id]
        except KeyError as exc:
            raise ConnectorGovernanceError(
                "unknown connector: " + connector_id
            ) from exc

    def verify(
        self, connector_id: str, *, security_ok: bool, license_ok: bool
    ) -> ManagedConnector:
        item = self.get(connector_id)
        item.security_verified = bool(security_ok)
        item.license_verified = bool(license_ok)
        item.state = (
            ConnectorState.QUARANTINED
            if security_ok and license_ok
            else ConnectorState.REJECTED
        )
        self._record(item, "verify")
        return item

    def approve(self, connector_id: str, *, actor: str) -> ManagedConnector:
        item = self.get(connector_id)
        if not item.security_verified or not item.license_verified:
            raise ConnectorGovernanceError(
                "connector must pass security and license verification"
            )
        if not actor.strip():
            raise ConnectorGovernanceError("approval actor is required")
        item.state = ConnectorState.APPROVED
        item.approved_by = actor
        self._record(item, "approve")
        return item

    def disable(self, connector_id: str, *, actor: str) -> ManagedConnector:
        item = self.get(connector_id)
        item.state = ConnectorState.DISABLED
        item.approved_by = actor
        self._record(item, "disable")
        return item

    def update(self, manifest: ConnectorManifest) -> ManagedConnector:
        manifest.validate()
        item = ManagedConnector(manifest=manifest)
        self._items[manifest.connector_id] = item
        self._record(item, "update")
        return item

    def admit(
        self,
        connector_id: str,
        *,
        capabilities: tuple[str, ...] = (),
        production: bool = False,
    ) -> ConnectorAdmission:
        item = self.get(connector_id)
        if item.state != ConnectorState.APPROVED:
            return ConnectorAdmission(connector_id, False, f"connector state: {
                    item.state.value}")
        if not set(capabilities).issubset(set(item.manifest.capabilities)):
            return ConnectorAdmission(
                connector_id, False, "requested capability is not declared"
            )
        if production and any(
            x in {"write", "deploy", "delete", "admin"} for x in capabilities
        ):
            return ConnectorAdmission(
                connector_id, False, "production connector admission is read-only"
            )
        return ConnectorAdmission(connector_id, True)

    def list(self) -> tuple[ManagedConnector, ...]:
        return tuple(self._items.values())

    def snapshot(self) -> list[dict[str, Any]]:
        return [
            {
                "manifest": asdict(i.manifest),
                "state": i.state.value,
                "security_verified": i.security_verified,
                "license_verified": i.license_verified,
                "approved_by": i.approved_by,
                "history": list(i.history),
            }
            for i in self._items.values()
        ]

    def restore(self, snapshot: list[dict[str, Any]]) -> None:
        self._items.clear()
        for raw in snapshot or []:
            m = dict(raw.get("manifest") or {})
            m["capabilities"] = tuple(m.get("capabilities") or ())
            m["permissions"] = tuple(m.get("permissions") or ())
            item = ManagedConnector(
                manifest=ConnectorManifest(**m),
                state=ConnectorState(
                    raw.get("state", ConnectorState.QUARANTINED.value)
                ),
                security_verified=bool(raw.get("security_verified")),
                license_verified=bool(raw.get("license_verified")),
                approved_by=str(raw.get("approved_by") or ""),
                history=list(raw.get("history") or []),
            )
            self._items[item.manifest.connector_id] = item

    def _record(self, item: ManagedConnector, action: str) -> None:
        event = {
            "action": action,
            "connector": item.manifest.connector_id,
            "version": item.manifest.version,
            "state": item.state.value,
        }
        item.history.append(event)
        if self._audit:
            self._audit(event)
