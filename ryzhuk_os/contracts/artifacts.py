from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

_SHA256 = re.compile("[0-9a-fA-F]{64}")


def _require_sha256(value: str) -> str:
    if not _SHA256.fullmatch(value or ""):
        raise ContractValidationError("sha256 must be 64 hex characters")
    return value


class EvidenceKind(str, Enum):
    TEST_RESULT = "test_result"
    STATIC_ANALYSIS = "static_analysis"
    SCREENSHOT = "screenshot"
    VISUAL_DIFF = "visual_diff"
    PERFORMANCE_TRACE = "performance_trace"
    ACCESSIBILITY_REPORT = "accessibility_report"
    SOURCE_CITATION = "source_citation"
    SECURITY_FINDING = "security_finding"
    REVIEW_DECISION = "review_decision"
    DEPLOYMENT_VERIFICATION = "deployment_verification"


class ApprovalState(str, Enum):
    DRAFT = "draft"
    REVIEWED = "reviewed"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


@dataclass(frozen=True)
class Artifact:
    id: str
    project_id: str
    work_order_id: str
    kind: str
    uri: str
    sha256: str
    version: str
    author_role: str
    model_provider: str = ""
    model_name: str = ""
    model_id: str = ""
    model_snapshot: str = ""
    prompt_version: str = ""
    inputs: tuple[str, ...] = ()
    tool_calls: tuple[str, ...] = ()
    environment: dict = field(default_factory=dict)
    tests: tuple[str, ...] = ()
    license: str = ""
    provenance: tuple[str, ...] = ()
    approval_state: ApprovalState = ApprovalState.DRAFT
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "artifact"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("project_id", self.project_id)
        require_text("work_order_id", self.work_order_id)
        require_text("kind", self.kind)
        require_text("uri", self.uri)
        require_text("version", self.version)
        require_text("author_role", self.author_role)
        _require_sha256(self.sha256)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "projectId": self.project_id,
            "workOrderId": self.work_order_id,
            "kind": self.kind,
            "uri": self.uri,
            "sha256": self.sha256,
            "version": self.version,
            "authorRole": self.author_role,
            "modelProvider": self.model_provider,
            "modelName": self.model_name,
            "modelId": self.model_id,
            "modelSnapshot": self.model_snapshot,
            "promptVersion": self.prompt_version,
            "inputs": list(self.inputs),
            "toolCalls": list(self.tool_calls),
            "environment": self.environment,
            "tests": list(self.tests),
            "license": self.license,
            "provenance": list(self.provenance),
            "approvalState": self.approval_state.value,
            "revision": self.revision,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Artifact":
        return cls(
            id=str(data.get("id", "")),
            project_id=str(data.get("projectId", "")),
            work_order_id=str(data.get("workOrderId", "")),
            kind=str(data.get("kind", "")),
            uri=str(data.get("uri", "")),
            sha256=str(data.get("sha256", "")),
            version=str(data.get("version", "")),
            author_role=str(data.get("authorRole", "")),
            model_provider=str(data.get("modelProvider", "")),
            model_name=str(data.get("modelName", "")),
            model_id=str(data.get("modelId", "")),
            model_snapshot=str(data.get("modelSnapshot", "")),
            prompt_version=str(data.get("promptVersion", "")),
            inputs=tuple(data.get("inputs", ())),
            tool_calls=tuple(data.get("toolCalls", ())),
            environment=dict(data.get("environment", {})),
            tests=tuple(data.get("tests", ())),
            license=str(data.get("license", "")),
            provenance=tuple(data.get("provenance", ())),
            approval_state=ApprovalState(
                str(data.get("approvalState", ApprovalState.DRAFT.value))
            ),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class Evidence:
    id: str
    work_order_id: str
    kind: EvidenceKind
    uri: str
    sha256: str
    produced_by: str
    summary: str
    artifact_id: str = ""
    data: dict = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "evidence"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("work_order_id", self.work_order_id)
        require_text("uri", self.uri)
        require_text("produced_by", self.produced_by)
        require_text("summary", self.summary)
        _require_sha256(self.sha256)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workOrderId": self.work_order_id,
            "kind": self.kind.value,
            "uri": self.uri,
            "sha256": self.sha256,
            "producedBy": self.produced_by,
            "summary": self.summary,
            "artifactId": self.artifact_id,
            "data": self.data,
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Evidence":
        return cls(
            id=str(data.get("id", "")),
            work_order_id=str(data.get("workOrderId", "")),
            kind=EvidenceKind(str(data.get("kind", ""))),
            uri=str(data.get("uri", "")),
            sha256=str(data.get("sha256", "")),
            produced_by=str(data.get("producedBy", "")),
            summary=str(data.get("summary", "")),
            artifact_id=str(data.get("artifactId", "")),
            data=dict(data.get("data", {})),
            created_at=str(data.get("createdAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(Artifact.CONTRACT_TYPE, "1.0", Artifact)
register_contract(Evidence.CONTRACT_TYPE, "1.0", Evidence)
