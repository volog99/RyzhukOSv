"""Contratti per la Desktop Agency: azioni tipizzate, target e stato.

Ogni comando o gesto del desktop è un `DesktopAction` con intento, target,
precondizioni, rischio, idempotency key, timeout, prova prima/dopo e
compensazione (spec 01B, "Desktop Agency"). Il contratto non esegue nulla:
validazione e transizioni di stato, che verranno applicate dall'executor
supervisionato (Task 4) passando dal `gate.Gate` esistente.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, utc_now
from .work_order import RiskLevel


class DesktopActionStatus(str, Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    APPROVED = "approved"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    PAUSED = "paused"  # input umano o secure desktop che prende il controllo
    CANCELLED = "cancelled"
    COMPENSATED = "compensated"


class DesktopActionKind(str, Enum):
    CLICK = "click"
    TYPE = "type"
    HOTKEY = "hotkey"
    SCROLL = "scroll"
    WINDOW = "window"
    CLIPBOARD = "clipboard"
    OBSERVE = "observe"
    UPLOAD = "upload"
    DOWNLOAD = "download"
    FILE_SELECT = "file_select"


# Transizioni legali: lo stato da cui si può muovere e gli stati raggiungibili.
_TERMINAL = {
    DesktopActionStatus.SUCCEEDED,
    DesktopActionStatus.FAILED,
    DesktopActionStatus.CANCELLED,
    DesktopActionStatus.COMPENSATED,
}

ALLOWED_TRANSITIONS: dict[DesktopActionStatus, frozenset[DesktopActionStatus]] = {
    DesktopActionStatus.DRAFT: frozenset(
        {DesktopActionStatus.VALIDATED, DesktopActionStatus.CANCELLED}
    ),
    DesktopActionStatus.VALIDATED: frozenset(
        {DesktopActionStatus.APPROVED, DesktopActionStatus.CANCELLED}
    ),
    DesktopActionStatus.APPROVED: frozenset(
        {DesktopActionStatus.RUNNING, DesktopActionStatus.CANCELLED}
    ),
    DesktopActionStatus.RUNNING: frozenset(
        {
            DesktopActionStatus.SUCCEEDED,
            DesktopActionStatus.FAILED,
            DesktopActionStatus.PAUSED,
            DesktopActionStatus.CANCELLED,
        }
    ),
    DesktopActionStatus.PAUSED: frozenset(
        {DesktopActionStatus.RUNNING, DesktopActionStatus.CANCELLED}
    ),
    DesktopActionStatus.SUCCEEDED: frozenset(),
    DesktopActionStatus.FAILED: frozenset(),
    DesktopActionStatus.CANCELLED: frozenset(),
    DesktopActionStatus.COMPENSATED: frozenset(),
}


def can_transition(current: DesktopActionStatus, target: DesktopActionStatus) -> bool:
    return target in ALLOWED_TRANSITIONS[current]


def is_terminal(status: DesktopActionStatus) -> bool:
    return status in _TERMINAL


@dataclass(frozen=True)
class DesktopTarget:
    """Un target identificato con preferenza per i selettori semantici."""

    strategy: str  # api | uia | accessibility | ocr | coordinates
    selector: str = ""
    coordinates: tuple[int, int] | None = None
    window_title: str = ""
    control_name: str = ""

    def __post_init__(self):
        if not self.strategy.strip():
            raise ContractValidationError("target.strategy must not be empty")
        if self.strategy == "coordinates" and self.coordinates is None:
            raise ContractValidationError(
                "target.coordinates are required when strategy='coordinates'"
            )
        if self.strategy not in ("api", "uia", "accessibility", "ocr", "coordinates"):
            raise ContractValidationError(f"unknown target strategy: {
                    self.strategy}")

    def to_dict(self) -> dict:
        return {
            "strategy": self.strategy,
            "selector": self.selector,
            "coordinates": list(self.coordinates) if self.coordinates else None,
            "windowTitle": self.window_title,
            "controlName": self.control_name,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DesktopTarget":
        coord = data.get("coordinates")
        if isinstance(coord, (list, tuple)) and len(coord) == 2:
            coordinates: tuple[int, int] | None = (int(coord[0]), int(coord[1]))
        else:
            coordinates = None
        return cls(
            strategy=str(data.get("strategy", "")),
            selector=str(data.get("selector", "")),
            coordinates=coordinates,
            window_title=str(data.get("windowTitle", "")),
            control_name=str(data.get("controlName", "")),
        )


@dataclass(frozen=True)
class DesktopAction:
    id: str
    intent: str
    kind: DesktopActionKind
    target: DesktopTarget
    owner_id: str
    risk: RiskLevel
    idempotency_key: str
    timeout_seconds: float = 30.0
    preconditions: tuple[str, ...] = ()
    parameters: dict = field(default_factory=dict)
    evidence_before: dict = field(default_factory=dict)
    evidence_after: dict = field(default_factory=dict)
    compensation: tuple[str, ...] = ()
    status: DesktopActionStatus = DesktopActionStatus.DRAFT
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "desktop-action"

    def __post_init__(self):
        if not self.intent.strip():
            raise ContractValidationError("intent must not be empty")
        if not self.owner_id.strip():
            raise ContractValidationError("ownerId must not be empty")
        if not self.idempotency_key.strip():
            raise ContractValidationError("idempotencyKey must not be empty")
        if self.timeout_seconds <= 0:
            raise ContractValidationError("timeoutSeconds must be positive")

    def transition(self, target: DesktopActionStatus) -> "DesktopAction":
        if not can_transition(self.status, target):
            raise ContractValidationError(
                f"forbidden desktop action transition: {self.status.value} -> {target.value}"
            )
        return replace(self, status=target)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "intent": self.intent,
            "kind": self.kind.value,
            "target": self.target.to_dict(),
            "ownerId": self.owner_id,
            "risk": self.risk.value,
            "idempotencyKey": self.idempotency_key,
            "timeoutSeconds": self.timeout_seconds,
            "preconditions": list(self.preconditions),
            "parameters": self.parameters,
            "evidenceBefore": self.evidence_before,
            "evidenceAfter": self.evidence_after,
            "compensation": list(self.compensation),
            "status": self.status.value,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DesktopAction":
        return cls(
            id=str(data.get("id", "")),
            intent=str(data.get("intent", "")),
            kind=DesktopActionKind(str(data.get("kind", ""))),
            target=DesktopTarget.from_dict(data.get("target", {})),
            owner_id=str(data.get("ownerId", "")),
            risk=RiskLevel(str(data.get("risk", RiskLevel.LOW.value))),
            idempotency_key=str(data.get("idempotencyKey", "")),
            timeout_seconds=float(data.get("timeoutSeconds", 30.0)),
            preconditions=tuple(data.get("preconditions", ())),
            parameters=dict(data.get("parameters", {})),
            evidence_before=dict(data.get("evidenceBefore", {})),
            evidence_after=dict(data.get("evidenceAfter", {})),
            compensation=tuple(data.get("compensation", ())),
            status=DesktopActionStatus(
                str(data.get("status", DesktopActionStatus.DRAFT.value))
            ),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(DesktopAction.CONTRACT_TYPE, "1.0", DesktopAction)
