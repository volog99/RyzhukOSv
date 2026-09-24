from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


SHA256 = re.compile(r"^[0-9a-f]{64}$")
STATUSES = frozenset(
    {"accepted", "running", "verifying", "awaiting_approval", "succeeded", "failed", "cancelled"}
)
EVIDENCE_KINDS = frozenset({"diff", "test-log", "review", "command", "model-decision"})


def _sha256(value: str) -> str:
    if not SHA256.fullmatch(value or ""):
        raise ContractValidationError("sha256 must be lowercase 64-character hex")
    return value


def _relative_path(value: str) -> str:
    value = require_text("changed_files", value)
    if value.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:[\\/]", value):
        raise ContractValidationError("changed_files must be relative")
    if ".." in re.split(r"[\\/]", value):
        raise ContractValidationError("changed_files must not contain parent traversal")
    return value


@dataclass(frozen=True)
class EvidenceRef:
    evidence_id: str
    work_order_id: str
    run_id: str
    kind: str
    uri: str
    sha256: str
    created_at: str = field(default_factory=utc_now)
    redacted: bool = False
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.development.evidence"

    def __post_init__(self) -> None:
        for name, value in (
            ("evidence_id", self.evidence_id),
            ("work_order_id", self.work_order_id),
            ("run_id", self.run_id),
            ("uri", self.uri),
            ("created_at", self.created_at),
        ):
            require_text(name, value)
        if self.kind not in EVIDENCE_KINDS:
            raise ContractValidationError("unknown evidence kind: " + self.kind)
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")
        _sha256(self.sha256)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidenceId": self.evidence_id,
            "workOrderId": self.work_order_id,
            "runId": self.run_id,
            "kind": self.kind,
            "uri": self.uri,
            "sha256": self.sha256,
            "createdAt": self.created_at,
            "redacted": self.redacted,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EvidenceRef":
        return cls(
            evidence_id=str(data.get("evidenceId", "")),
            work_order_id=str(data.get("workOrderId", "")),
            run_id=str(data.get("runId", "")),
            kind=str(data.get("kind", "")),
            uri=str(data.get("uri", "")),
            sha256=str(data.get("sha256", "")),
            created_at=str(data.get("createdAt", utc_now())),
            redacted=bool(data.get("redacted", False)),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class StructuredFailure:
    code: str
    stage: str
    message: str
    retryable: bool
    requires_owner: bool
    details: dict[str, str] = field(default_factory=dict)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.development.failure"

    def __post_init__(self) -> None:
        for name, value in (("code", self.code), ("stage", self.stage), ("message", self.message)):
            require_text(name, value)
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")
        if any(not isinstance(key, str) or not key.strip() for key in self.details):
            raise ContractValidationError("failure details keys must be non-empty strings")
        if any(not isinstance(value, str) for value in self.details.values()):
            raise ContractValidationError("failure details values must be strings")

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "stage": self.stage,
            "message": self.message,
            "retryable": self.retryable,
            "requiresOwner": self.requires_owner,
            "details": dict(self.details),
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StructuredFailure":
        return cls(
            code=str(data.get("code", "")),
            stage=str(data.get("stage", "")),
            message=str(data.get("message", "")),
            retryable=bool(data.get("retryable", False)),
            requires_owner=bool(data.get("requiresOwner", False)),
            details={str(key): str(value) for key, value in dict(data.get("details", {})).items()},
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class DevelopmentResult:
    work_order_id: str
    run_id: str
    status: str
    workspace_id: str
    branch: str
    changed_files: tuple[str, ...] = ()
    evidence: tuple[EvidenceRef, ...] = ()
    failure: StructuredFailure | None = None
    approval_request_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    finished_at: str | None = None
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.development.result"

    def __post_init__(self) -> None:
        for name, value in (
            ("work_order_id", self.work_order_id),
            ("run_id", self.run_id),
            ("workspace_id", self.workspace_id),
            ("branch", self.branch),
            ("created_at", self.created_at),
        ):
            require_text(name, value)
        if self.status not in STATUSES:
            raise ContractValidationError("unknown development status: " + self.status)
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")
        for path in self.changed_files:
            _relative_path(path)
        if self.status == "succeeded" and not self.evidence:
            raise ContractValidationError("succeeded result requires evidence")
        if self.status == "awaiting_approval" and not self.approval_request_id:
            raise ContractValidationError("awaiting approval requires approval request")
        if self.status == "failed" and self.failure is None:
            raise ContractValidationError("failed result requires failure")

    def to_dict(self) -> dict[str, Any]:
        return {
            "workOrderId": self.work_order_id,
            "runId": self.run_id,
            "status": self.status,
            "workspaceId": self.workspace_id,
            "branch": self.branch,
            "changedFiles": list(self.changed_files),
            "evidence": [item.to_dict() for item in self.evidence],
            "failure": self.failure.to_dict() if self.failure else None,
            "approvalRequestId": self.approval_request_id,
            "createdAt": self.created_at,
            "finishedAt": self.finished_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DevelopmentResult":
        failure = data.get("failure")
        return cls(
            work_order_id=str(data.get("workOrderId", "")),
            run_id=str(data.get("runId", "")),
            status=str(data.get("status", "")),
            workspace_id=str(data.get("workspaceId", "")),
            branch=str(data.get("branch", "")),
            changed_files=tuple(data.get("changedFiles", ())),
            evidence=tuple(EvidenceRef.from_dict(dict(item)) for item in data.get("evidence", ())),
            failure=StructuredFailure.from_dict(dict(failure)) if failure else None,
            approval_request_id=data.get("approvalRequestId"),
            created_at=str(data.get("createdAt", utc_now())),
            finished_at=data.get("finishedAt"),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(EvidenceRef.CONTRACT_TYPE, "1.0", EvidenceRef)
register_contract(StructuredFailure.CONTRACT_TYPE, "1.0", StructuredFailure)
register_contract(DevelopmentResult.CONTRACT_TYPE, "1.0", DevelopmentResult)
