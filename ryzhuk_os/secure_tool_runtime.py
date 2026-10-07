"""Secure Tool Runtime: registry, manifest, quarantine, lease e provenance.

Coordina i recinti esistenti senza introdurre un secondo policy engine o store.
Un tool non fidato resta quarantined; l'esecuzione richiede manifest valido,
capability lease attivo e, per tool non trusted, sandbox Docker strict.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Any

from . import sandbox
from .provenance import checksum


class ToolRuntimeError(RuntimeError):
    pass


@dataclass(frozen=True)
class ToolManifest:
    tool_id: str
    version: str
    capabilities: tuple[str, ...] = ()
    trusted: bool = False
    network: bool = False
    filesystem: str = "worktree"
    sha256: str = ""
    provenance: tuple[str, ...] = ()

    def validate(self) -> None:
        if not self.tool_id.strip() or not self.version.strip():
            raise ToolRuntimeError("tool_id and version are required")
        if self.filesystem not in {"none", "worktree"}:
            raise ToolRuntimeError("unsupported filesystem scope")
        if self.network and "network" not in self.capabilities:
            raise ToolRuntimeError("network capability must be declared")
        if (
            self.filesystem == "worktree"
            and "read" not in self.capabilities
            and "write" not in self.capabilities
        ):
            raise ToolRuntimeError("worktree access requires read or write capability")


@dataclass(frozen=True)
class ToolLease:
    lease_id: str
    tool_id: str
    agent_id: str
    capabilities: tuple[str, ...]
    expires_at: float

    def active(self, now: float | None = None) -> bool:
        return (now if now is not None else time.time()) < self.expires_at


@dataclass(frozen=True)
class ToolRecord:
    manifest: ToolManifest
    status: str = "quarantined"  # quarantined | approved | disabled


@dataclass(frozen=True)
class ToolExecution:
    tool_id: str
    lease_id: str
    sandbox_required: bool
    sandbox_available: bool
    provenance: tuple[str, ...]


class SecureToolRuntime:
    def __init__(self, *, clock=time.time):
        self._clock = clock
        self._tools: dict[str, ToolRecord] = {}
        self._leases: dict[str, ToolLease] = {}

    def register(
        self, manifest: ToolManifest, *, content: str | bytes | None = None
    ) -> ToolRecord:
        manifest.validate()
        if content is not None:
            digest = checksum(content)
            if manifest.sha256 and digest != manifest.sha256:
                raise ToolRuntimeError("tool provenance checksum mismatch")
            manifest = ToolManifest(**{**manifest.__dict__, "sha256": digest})
        record = ToolRecord(manifest=manifest)
        self._tools[manifest.tool_id] = record
        return record

    def quarantine(self, tool_id: str) -> ToolRecord:
        record = self._require(tool_id)
        updated = ToolRecord(record.manifest, "quarantined")
        self._tools[tool_id] = updated
        return updated

    def approve(self, tool_id: str) -> ToolRecord:
        record = self._require(tool_id)
        if not record.manifest.provenance:
            raise ToolRuntimeError("tool provenance is required before approval")
        updated = ToolRecord(record.manifest, "approved")
        self._tools[tool_id] = updated
        return updated

    def disable(self, tool_id: str) -> ToolRecord:
        record = self._require(tool_id)
        updated = ToolRecord(record.manifest, "disabled")
        self._tools[tool_id] = updated
        return updated

    def issue_lease(
        self,
        tool_id: str,
        agent_id: str,
        capabilities: tuple[str, ...],
        ttl: float = 300.0,
    ) -> ToolLease:
        record = self._require(tool_id)
        if record.status != "approved":
            raise ToolRuntimeError("tool is not approved")
        if ttl <= 0:
            raise ToolRuntimeError("lease ttl must be positive")
        requested = set(capabilities)
        declared = set(record.manifest.capabilities)
        if not requested.issubset(declared):
            raise ToolRuntimeError("lease requests undeclared capabilities")
        lease_id = hashlib.sha256(f"{tool_id}:{agent_id}:{
                self._clock()}".encode()).hexdigest()[:24]
        lease = ToolLease(
            lease_id, tool_id, agent_id, tuple(sorted(requested)), self._clock() + ttl
        )
        self._leases[lease_id] = lease
        return lease

    def prepare_execution(
        self, lease_id: str, *, agent_id: str, worktree: Any
    ) -> ToolExecution:
        lease = self._leases.get(lease_id)
        if lease is None or not lease.active(self._clock()):
            raise ToolRuntimeError("lease missing or expired")
        if lease.agent_id != agent_id:
            raise ToolRuntimeError("lease belongs to another agent")
        record = self._require(lease.tool_id)
        if record.status != "approved":
            raise ToolRuntimeError("tool is not approved")
        if "write" in lease.capabilities and not getattr(worktree, "allow")("write"):
            raise ToolRuntimeError("worktree does not grant write capability")
        if "read" in lease.capabilities and not getattr(worktree, "allow")("read"):
            raise ToolRuntimeError("worktree does not grant read capability")
        if "network" in lease.capabilities and not record.manifest.network:
            raise ToolRuntimeError("network is not declared by manifest")
        required = not record.manifest.trusted
        available = sandbox.available()
        if required and not available:
            raise sandbox.SandboxUnavailable("untrusted tool requires strict sandbox")
        return ToolExecution(
            record.manifest.tool_id,
            lease_id,
            required,
            available,
            record.manifest.provenance,
        )

    def get(self, tool_id: str) -> ToolRecord:
        return self._require(tool_id)

    def leases(self) -> tuple[ToolLease, ...]:
        now = self._clock()
        return tuple(x for x in self._leases.values() if x.active(now))

    def _require(self, tool_id: str) -> ToolRecord:
        try:
            return self._tools[tool_id]
        except KeyError as exc:
            raise ToolRuntimeError("unknown tool: " + tool_id) from exc
