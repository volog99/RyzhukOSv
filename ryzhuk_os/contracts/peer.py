from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text
from .work_order import RiskLevel

SUPPORTED_PROTOCOL_VERSION = "1.0"
_FINGERPRINT = re.compile(r"^(?:sha256:)?[0-9a-fA-F]{64}$")


def _timestamp(name: str, value: str) -> str:
    value = require_text(name, value)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ContractValidationError(f"{name} must be an RFC-3339 timestamp") from error
    if parsed.tzinfo is None:
        raise ContractValidationError(f"{name} must include a timezone")
    return value


def _version_list(value: tuple[str, ...]) -> tuple[str, ...]:
    versions = tuple(require_text("protocol_versions", item) for item in value)
    if not versions:
        raise ContractValidationError("protocol_versions must not be empty")
    if any(item != SUPPORTED_PROTOCOL_VERSION for item in versions):
        raise ContractValidationError("unsupported protocol version")
    return versions


@dataclass(frozen=True)
class PeerIdentity:
    peer_id: str
    device_id: str
    office: str
    display_name: str
    platform: str
    protocol_versions: tuple[str, ...]
    public_key_fingerprint: str
    created_at: str
    metadata: dict[str, str] = field(default_factory=dict)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.peer.identity"

    def __post_init__(self) -> None:
        require_text("peer_id", self.peer_id)
        require_text("device_id", self.device_id)
        require_text("office", self.office)
        require_text("display_name", self.display_name)
        require_text("platform", self.platform)
        if self.schema_version != SUPPORTED_PROTOCOL_VERSION:
            raise ContractValidationError("unsupported schema version")
        _version_list(self.protocol_versions)
        fingerprint = require_text("public_key_fingerprint", self.public_key_fingerprint)
        if not _FINGERPRINT.fullmatch(fingerprint):
            raise ContractValidationError(
                "public_key_fingerprint is not a valid SHA-256 fingerprint"
            )
        _timestamp("created_at", self.created_at)
        if any(not isinstance(key, str) or not key.strip() for key in self.metadata):
            raise ContractValidationError("metadata keys must be non-empty strings")
        if any(not isinstance(value, str) for value in self.metadata.values()):
            raise ContractValidationError("metadata values must be strings")

    def to_dict(self) -> dict[str, Any]:
        return {
            "peerId": self.peer_id,
            "deviceId": self.device_id,
            "office": self.office,
            "displayName": self.display_name,
            "platform": self.platform,
            "protocolVersions": list(self.protocol_versions),
            "publicKeyFingerprint": self.public_key_fingerprint,
            "createdAt": self.created_at,
            "metadata": dict(self.metadata),
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PeerIdentity":
        return cls(
            peer_id=str(data.get("peerId", "")),
            device_id=str(data.get("deviceId", "")),
            office=str(data.get("office", "")),
            display_name=str(data.get("displayName", "")),
            platform=str(data.get("platform", "")),
            protocol_versions=tuple(data.get("protocolVersions", ())),
            public_key_fingerprint=str(data.get("publicKeyFingerprint", "")),
            created_at=str(data.get("createdAt", "")),
            metadata=dict(data.get("metadata", {})),
            schema_version=str(data.get("schemaVersion", SUPPORTED_PROTOCOL_VERSION)),
        )


@dataclass(frozen=True)
class PeerCapability:
    name: str
    version: str
    description: str
    risk_level: RiskLevel
    requires_owner_approval: bool
    network: bool
    filesystem: bool
    secret_access: bool
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.peer.capability"

    def __post_init__(self) -> None:
        require_text("name", self.name)
        require_text("version", self.version)
        require_text("description", self.description)
        if self.schema_version != SUPPORTED_PROTOCOL_VERSION:
            raise ContractValidationError("unsupported schema version")
        if self.secret_access and not self.requires_owner_approval:
            raise ContractValidationError("secret_access requires owner approval")
        if not isinstance(self.input_schema, dict) or not isinstance(self.output_schema, dict):
            raise ContractValidationError("capability schemas must be objects")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "riskLevel": self.risk_level.value,
            "requiresOwnerApproval": self.requires_owner_approval,
            "network": self.network,
            "filesystem": self.filesystem,
            "secretAccess": self.secret_access,
            "inputSchema": self.input_schema,
            "outputSchema": self.output_schema,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PeerCapability":
        try:
            risk_level = RiskLevel(str(data.get("riskLevel", "")))
        except ValueError as error:
            raise ContractValidationError("riskLevel is invalid") from error
        return cls(
            name=str(data.get("name", "")),
            version=str(data.get("version", "")),
            description=str(data.get("description", "")),
            risk_level=risk_level,
            requires_owner_approval=bool(data.get("requiresOwnerApproval", False)),
            network=bool(data.get("network", False)),
            filesystem=bool(data.get("filesystem", False)),
            secret_access=bool(data.get("secretAccess", False)),
            input_schema=dict(data.get("inputSchema", {})),
            output_schema=dict(data.get("outputSchema", {})),
            schema_version=str(data.get("schemaVersion", SUPPORTED_PROTOCOL_VERSION)),
        )


@dataclass(frozen=True)
class PeerCard:
    identity: PeerIdentity
    capabilities: tuple[PeerCapability, ...]
    a2a_endpoint: str
    mcp_endpoint: str
    health_endpoint: str
    issued_at: str
    expires_at: str
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.peer.card"

    def __post_init__(self) -> None:
        if self.schema_version != SUPPORTED_PROTOCOL_VERSION:
            raise ContractValidationError("unsupported schema version")
        if not self.capabilities:
            raise ContractValidationError("capabilities must not be empty")
        names = [capability.name for capability in self.capabilities]
        if len(names) != len(set(names)):
            raise ContractValidationError("capabilities must not contain duplicates")
        for name, endpoint in {
            "a2a_endpoint": self.a2a_endpoint,
            "mcp_endpoint": self.mcp_endpoint,
            "health_endpoint": self.health_endpoint,
        }.items():
            require_text(name, endpoint)
        issued = _timestamp("issued_at", self.issued_at)
        expires = _timestamp("expires_at", self.expires_at)
        if datetime.fromisoformat(expires.replace("Z", "+00:00")) <= datetime.fromisoformat(
            issued.replace("Z", "+00:00")
        ):
            raise ContractValidationError("expires_at must be after issued_at")

    def to_dict(self) -> dict[str, Any]:
        return {
            "identity": self.identity.to_dict(),
            "capabilities": [capability.to_dict() for capability in self.capabilities],
            "a2aEndpoint": self.a2a_endpoint,
            "mcpEndpoint": self.mcp_endpoint,
            "healthEndpoint": self.health_endpoint,
            "issuedAt": self.issued_at,
            "expiresAt": self.expires_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PeerCard":
        return cls(
            identity=PeerIdentity.from_dict(dict(data.get("identity", {}))),
            capabilities=tuple(
                PeerCapability.from_dict(dict(item)) for item in data.get("capabilities", ())
            ),
            a2a_endpoint=str(data.get("a2aEndpoint", "")),
            mcp_endpoint=str(data.get("mcpEndpoint", "")),
            health_endpoint=str(data.get("healthEndpoint", "")),
            issued_at=str(data.get("issuedAt", "")),
            expires_at=str(data.get("expiresAt", "")),
            schema_version=str(data.get("schemaVersion", SUPPORTED_PROTOCOL_VERSION)),
        )


register_contract(PeerIdentity.CONTRACT_TYPE, SUPPORTED_PROTOCOL_VERSION, PeerIdentity)
register_contract(PeerCapability.CONTRACT_TYPE, SUPPORTED_PROTOCOL_VERSION, PeerCapability)
register_contract(PeerCard.CONTRACT_TYPE, SUPPORTED_PROTOCOL_VERSION, PeerCard)
