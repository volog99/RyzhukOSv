from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


class PolicyOutcome(str, Enum):
    ALLOW = "allow"
    DENY = "deny"


@dataclass(frozen=True)
class CapabilityLease:
    id: str
    subject: str
    project_id: str
    work_order_id: str
    action: str
    resource: str
    environment: str
    use_limit: int
    issued_at: str
    expires_at: str
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "capability-lease"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("subject", self.subject)
        require_text("project_id", self.project_id)
        require_text("work_order_id", self.work_order_id)
        require_text("action", self.action)
        require_text("resource", self.resource)
        require_text("environment", self.environment)
        require_text("issued_at", self.issued_at)
        require_text("expires_at", self.expires_at)
        if self.use_limit <= 0:
            raise ContractValidationError("use_limit must be positive")
        if self.issued_at >= self.expires_at:
            raise ContractValidationError("issued_at must precede expires_at")

    def allows(self, at: str, uses: int) -> bool:
        return 0 <= uses < self.use_limit and self.issued_at <= at < self.expires_at

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "subject": self.subject,
            "projectId": self.project_id,
            "workOrderId": self.work_order_id,
            "action": self.action,
            "resource": self.resource,
            "environment": self.environment,
            "useLimit": self.use_limit,
            "issuedAt": self.issued_at,
            "expiresAt": self.expires_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CapabilityLease":
        return cls(
            id=str(data.get("id", "")),
            subject=str(data.get("subject", "")),
            project_id=str(data.get("projectId", "")),
            work_order_id=str(data.get("workOrderId", "")),
            action=str(data.get("action", "")),
            resource=str(data.get("resource", "")),
            environment=str(data.get("environment", "")),
            use_limit=int(data.get("useLimit", 0)),
            issued_at=str(data.get("issuedAt", "")),
            expires_at=str(data.get("expiresAt", "")),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class PolicyDecision:
    id: str
    subject: str
    action: str
    resource: str
    context: dict
    policy_version: str
    outcome: PolicyOutcome
    reason: str
    obligations: tuple[str, ...]
    correlation_id: str
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "policy-decision"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("subject", self.subject)
        require_text("action", self.action)
        require_text("resource", self.resource)
        require_text("policy_version", self.policy_version)
        require_text("reason", self.reason)
        require_text("correlation_id", self.correlation_id)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "subject": self.subject,
            "action": self.action,
            "resource": self.resource,
            "context": self.context,
            "policyVersion": self.policy_version,
            "outcome": self.outcome.value,
            "reason": self.reason,
            "obligations": list(self.obligations),
            "correlationId": self.correlation_id,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PolicyDecision":
        return cls(
            id=str(data.get("id", "")),
            subject=str(data.get("subject", "")),
            action=str(data.get("action", "")),
            resource=str(data.get("resource", "")),
            context=dict(data.get("context", {})),
            policy_version=str(data.get("policyVersion", "")),
            outcome=PolicyOutcome(str(data.get("outcome", ""))),
            reason=str(data.get("reason", "")),
            obligations=tuple(data.get("obligations", ())),
            correlation_id=str(data.get("correlationId", "")),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class KillSwitchState:
    """Lo stato del kill switch (§11) come contratto: sopravvive ai riavvii.

    Una lista di coppie (scope, target): ``("global", "*")`` spegne tutto, uno
    scope con target ``*`` spegne l'intero scope, altrimenti il singolo
    bersaglio. Fail-closed: se il record manca, non c'e' nulla di spento.
    """

    id: str
    active: tuple[tuple[str, str], ...] = ()
    revision: int = 0
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "kill-switch-state"

    def __post_init__(self) -> None:
        require_text("id", self.id)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")
        for scope, target in self.active:
            require_text("scope", scope)
            require_text("target", target)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "active": [[scope, target] for scope, target in self.active],
            "revision": self.revision,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "KillSwitchState":
        return cls(
            id=str(data.get("id", "")),
            active=tuple(
                (str(pair[0]), str(pair[1]))
                for pair in data.get("active", ())
                if isinstance(pair, (list, tuple)) and len(pair) == 2
            ),
            revision=int(data.get("revision", 0)),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(KillSwitchState.CONTRACT_TYPE, "1.0", KillSwitchState)


register_contract(CapabilityLease.CONTRACT_TYPE, "1.0", CapabilityLease)
register_contract(PolicyDecision.CONTRACT_TYPE, "1.0", PolicyDecision)
