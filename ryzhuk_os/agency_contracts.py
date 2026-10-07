"""Contratti condivisi della Remote/Browser Agency, tutti fail-closed."""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256

from ryzhuk_os.contracts.common import (
    ContractValidationError,
    canonical_json,
    require_text,
    utc_now,
)

LABELS = (
    "public",
    "project",
    "private",
    "sensitive",
    "credential",
    "local_only",
    "never_export",
)


@dataclass(frozen=True)
class DataLabel:
    value: str

    def __post_init__(self) -> None:
        if self.value not in LABELS:
            raise ContractValidationError("unknown data label: " + self.value)

    def can_flow_to_api(self) -> bool:
        return self.value not in {"credential", "local_only", "never_export"}


@dataclass(frozen=True)
class TaintedValue:
    value: str
    labels: frozenset[DataLabel] = field(default_factory=frozenset)

    def derive(self, value: str, extra: tuple[DataLabel, ...] = ()) -> "TaintedValue":
        return TaintedValue(value, self.labels | frozenset(extra))

    def api_safe(self) -> bool:
        return all(label.can_flow_to_api() for label in self.labels)


@dataclass(frozen=True)
class CapabilityLease:
    id: str
    subject: str
    operations: tuple[str, ...]
    expires_at: str

    def __post_init__(self) -> None:
        require_text("lease id", self.id)
        require_text("lease subject", self.subject)
        require_text("lease expiry", self.expires_at)
        if not self.operations:
            raise ContractValidationError("a capability lease needs operations")


@dataclass(frozen=True)
class ActionIntent:
    id: str
    kind: str
    target: str
    lease_id: str
    expected_delta: str
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        for name, value in (
            ("intent id", self.id),
            ("intent kind", self.kind),
            ("target", self.target),
            ("lease", self.lease_id),
            ("expected delta", self.expected_delta),
        ):
            require_text(name, value)

    def fingerprint(self) -> str:
        return sha256(canonical_json(self.__dict__).encode()).hexdigest()


@dataclass(frozen=True)
class VerifiedActionResult:
    intent_id: str
    outcome: str
    observed_delta: str
    evidence: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_text("result intent", self.intent_id)
        if self.outcome not in {"succeeded", "failed", "needs_human"}:
            raise ContractValidationError("unknown action outcome")
        if self.outcome == "succeeded" and not self.observed_delta:
            raise ContractValidationError("success requires observed state delta")
