from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

from .codec import register_contract
from .common import ContractValidationError, canonical_json, require_text, utc_now
from .peer import _timestamp


MESSAGE_TYPES = frozenset(
    {"peer.card", "work-order.submit", "work-order.event", "approval.request", "approval.decision"}
)
PAIRING_TRANSPORTS = frozenset({"qr-code", "temporary-code"})
PAIRING_STATES = frozenset({"pending", "confirmed", "revoked"})
FINGERPRINT = re.compile(r"^(?:sha256:)?[0-9a-fA-F]{64}$")


def _fingerprint(value: str) -> str:
    value = require_text("remote_public_key_fingerprint", value)
    if not FINGERPRINT.fullmatch(value):
        raise ContractValidationError("remote_public_key_fingerprint is invalid")
    return value


@dataclass(frozen=True)
class PeerEnvelope:
    message_id: str
    correlation_id: str
    sender_peer_id: str
    recipient_peer_id: str
    message_type: str
    protocol_version: str
    issued_at: str
    expires_at: str
    nonce: str
    payload: dict[str, Any]
    payload_sha256: str
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.peer.envelope"

    def __post_init__(self) -> None:
        for name, value in (
            ("message_id", self.message_id),
            ("correlation_id", self.correlation_id),
            ("sender_peer_id", self.sender_peer_id),
            ("recipient_peer_id", self.recipient_peer_id),
            ("nonce", self.nonce),
        ):
            require_text(name, value)
        if self.message_type not in MESSAGE_TYPES:
            raise ContractValidationError("unknown message_type: " + self.message_type)
        if self.protocol_version != "1.0" or self.schema_version != "1.0":
            raise ContractValidationError("unsupported protocol version")
        issued = _timestamp("issued_at", self.issued_at)
        expires = _timestamp("expires_at", self.expires_at)
        if datetime.fromisoformat(expires.replace("Z", "+00:00")) <= datetime.fromisoformat(
            issued.replace("Z", "+00:00")
        ):
            raise ContractValidationError("expires_at must be after issued_at")
        if not isinstance(self.payload, dict):
            raise ContractValidationError("payload must be an object")
        expected = hashlib.sha256(canonical_json(self.payload).encode("utf-8")).hexdigest()
        if self.payload_sha256 != expected:
            raise ContractValidationError("payload_sha256 does not match payload")

    def accept(self, recipient_peer_id: str, at: str, seen_nonces: set[str]) -> None:
        require_text("recipient_peer_id", recipient_peer_id)
        _timestamp("at", at)
        current = datetime.fromisoformat(at.replace("Z", "+00:00"))
        issued = datetime.fromisoformat(self.issued_at.replace("Z", "+00:00"))
        expires = datetime.fromisoformat(self.expires_at.replace("Z", "+00:00"))
        if self.recipient_peer_id != recipient_peer_id:
            raise ContractValidationError("envelope recipient does not match peer")
        if current < issued or current >= expires:
            raise ContractValidationError("envelope is expired or not yet valid")
        if self.nonce in seen_nonces:
            raise ContractValidationError("envelope nonce was already used")
        seen_nonces.add(self.nonce)

    def to_dict(self) -> dict[str, Any]:
        return {
            "messageId": self.message_id,
            "correlationId": self.correlation_id,
            "senderPeerId": self.sender_peer_id,
            "recipientPeerId": self.recipient_peer_id,
            "messageType": self.message_type,
            "protocolVersion": self.protocol_version,
            "issuedAt": self.issued_at,
            "expiresAt": self.expires_at,
            "nonce": self.nonce,
            "payload": self.payload,
            "payloadSha256": self.payload_sha256,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PeerEnvelope":
        return cls(
            message_id=str(data.get("messageId", "")),
            correlation_id=str(data.get("correlationId", "")),
            sender_peer_id=str(data.get("senderPeerId", "")),
            recipient_peer_id=str(data.get("recipientPeerId", "")),
            message_type=str(data.get("messageType", "")),
            protocol_version=str(data.get("protocolVersion", "")),
            issued_at=str(data.get("issuedAt", "")),
            expires_at=str(data.get("expiresAt", "")),
            nonce=str(data.get("nonce", "")),
            payload=dict(data.get("payload", {})),
            payload_sha256=str(data.get("payloadSha256", "")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class PairingRecord:
    pairing_id: str
    local_peer_id: str
    remote_peer_id: str
    remote_public_key_fingerprint: str
    transport: str
    state: str
    created_at: str = field(default_factory=utc_now)
    confirmed_at: str | None = None
    revoked_at: str | None = None
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.peer.pairing"

    def __post_init__(self) -> None:
        for name, value in (
            ("pairing_id", self.pairing_id),
            ("local_peer_id", self.local_peer_id),
            ("remote_peer_id", self.remote_peer_id),
        ):
            require_text(name, value)
        if self.transport not in PAIRING_TRANSPORTS:
            raise ContractValidationError("unknown pairing transport")
        if self.state not in PAIRING_STATES:
            raise ContractValidationError("unknown pairing state")
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")
        _fingerprint(self.remote_public_key_fingerprint)
        _timestamp("created_at", self.created_at)
        if self.confirmed_at:
            _timestamp("confirmed_at", self.confirmed_at)
        if self.revoked_at:
            _timestamp("revoked_at", self.revoked_at)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pairingId": self.pairing_id,
            "localPeerId": self.local_peer_id,
            "remotePeerId": self.remote_peer_id,
            "remotePublicKeyFingerprint": self.remote_public_key_fingerprint,
            "transport": self.transport,
            "state": self.state,
            "createdAt": self.created_at,
            "confirmedAt": self.confirmed_at,
            "revokedAt": self.revoked_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PairingRecord":
        return cls(
            pairing_id=str(data.get("pairingId", "")),
            local_peer_id=str(data.get("localPeerId", "")),
            remote_peer_id=str(data.get("remotePeerId", "")),
            remote_public_key_fingerprint=str(data.get("remotePublicKeyFingerprint", "")),
            transport=str(data.get("transport", "")),
            state=str(data.get("state", "")),
            created_at=str(data.get("createdAt", utc_now())),
            confirmed_at=data.get("confirmedAt"),
            revoked_at=data.get("revokedAt"),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(PeerEnvelope.CONTRACT_TYPE, "1.0", PeerEnvelope)
register_contract(PairingRecord.CONTRACT_TYPE, "1.0", PairingRecord)
