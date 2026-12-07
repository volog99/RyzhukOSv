"""Canonical control-plane contracts for autonomous Ryzhuk agent work.

These contracts deliberately carry references and permissions, never secret
values or model chain-of-thought. They are the shared vocabulary between the
Task Manager, Agent Runtime, Observer, Verifiers, Integrator and Resource
Manager.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


class AgentRole(str, Enum):
    DIRECTOR = "director"
    TASK_MANAGER = "task_manager"
    WORKER = "worker"
    TASK_VERIFIER = "task_verifier"
    INTEGRATOR = "integrator"
    PROJECT_VERIFIER = "project_verifier"
    OBSERVER = "observer"


class AgentState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_TOOL = "waiting_tool"
    WAITING_RESOURCE = "waiting_resource"
    WAITING_AGENT = "waiting_agent"
    WAITING_HUMAN = "waiting_human"
    PAUSED = "paused"
    RECOVERING = "recovering"
    RETRYING = "retrying"
    VERIFYING = "verifying"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class EventType(str, Enum):
    TASK_CREATED = "task.created"
    TASK_ASSIGNED = "task.assigned"
    TASK_STARTED = "task.started"
    TASK_CHECKPOINTED = "task.checkpointed"
    TASK_COMPLETED = "task.completed"
    TASK_BLOCKED = "task.blocked"
    TOOL_STARTED = "tool.started"
    TOOL_FINISHED = "tool.finished"
    COMMAND_FAILED = "command.failed"
    TEST_STARTED = "test.started"
    TEST_FAILED = "test.failed"
    TEST_PASSED = "test.passed"
    STRATEGY_CHANGED = "strategy.changed"
    AGENT_HEALTH_CHANGED = "agent.health_changed"
    AGENT_CRASHED = "agent.crashed"
    RESOURCE_REQUESTED = "resource.requested"
    RESOURCE_GRANTED = "resource.granted"
    RESOURCE_DENIED = "resource.denied"
    REVIEW_REJECTED = "review.rejected"
    CORRECTION_REQUESTED = "correction.requested"
    PROJECT_VERIFIED = "project.verified"


class CapabilityAction(str, Enum):
    USE = "use"
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    DEPLOY = "deploy"
    ADMIN = "admin"


class VerificationState(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    INCONCLUSIVE = "inconclusive"


class CorrectionKind(str, Enum):
    BUG = "bug"
    MISSING_REQUIREMENT = "missing_requirement"
    REGRESSION = "regression"
    INTEGRATION_CONFLICT = "integration_conflict"
    VERIFICATION_FAILURE = "verification_failure"
    SECURITY = "security"


@dataclass(frozen=True)
class AgentIdentity:
    agent_id: str
    role: AgentRole
    runtime_id: str = ""
    project_id: str = ""
    task_id: str = ""
    model_provider: str = ""
    model_name: str = ""
    container_id: str = ""
    state: AgentState = AgentState.QUEUED
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.agent.identity"

    def __post_init__(self) -> None:
        require_text("agent_id", self.agent_id)
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")

    def to_dict(self) -> dict[str, Any]:
        return {
            "agentId": self.agent_id,
            "role": self.role.value,
            "runtimeId": self.runtime_id,
            "projectId": self.project_id,
            "taskId": self.task_id,
            "modelProvider": self.model_provider,
            "modelName": self.model_name,
            "containerId": self.container_id,
            "state": self.state.value,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentIdentity:
        return cls(
            agent_id=data["agentId"],
            role=AgentRole(data["role"]),
            runtime_id=data.get("runtimeId", ""),
            project_id=data.get("projectId", ""),
            task_id=data.get("taskId", ""),
            model_provider=data.get("modelProvider", ""),
            model_name=data.get("modelName", ""),
            container_id=data.get("containerId", ""),
            state=AgentState(data.get("state", AgentState.QUEUED)),
            schema_version=data.get("schemaVersion", "1.0"),
        )


@dataclass(frozen=True)
class CapabilityRequest:
    request_id: str
    agent_id: str
    project_id: str
    task_id: str
    capability: str
    action: CapabilityAction
    resource_id: str = ""
    reason: str = ""
    duration_seconds: int = 0
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.capability.request"

    def __post_init__(self) -> None:
        for name, value in (
            ("request_id", self.request_id),
            ("agent_id", self.agent_id),
            ("project_id", self.project_id),
            ("task_id", self.task_id),
            ("capability", self.capability),
        ):
            require_text(name, value)
        if self.duration_seconds < 0:
            raise ContractValidationError("duration_seconds must be non-negative")
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")

    def to_dict(self) -> dict[str, Any]:
        return {
            "requestId": self.request_id,
            "agentId": self.agent_id,
            "projectId": self.project_id,
            "taskId": self.task_id,
            "capability": self.capability,
            "action": self.action.value,
            "resourceId": self.resource_id,
            "reason": self.reason,
            "durationSeconds": self.duration_seconds,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CapabilityRequest:
        return cls(
            request_id=data["requestId"],
            agent_id=data["agentId"],
            project_id=data["projectId"],
            task_id=data["taskId"],
            capability=data["capability"],
            action=CapabilityAction(data["action"]),
            resource_id=data.get("resourceId", ""),
            reason=data.get("reason", ""),
            duration_seconds=data.get("durationSeconds", 0),
            schema_version=data.get("schemaVersion", "1.0"),
        )


@dataclass(frozen=True)
class AccessGrant:
    grant_id: str
    request_id: str
    agent_id: str
    resource_id: str
    capability: str
    action: CapabilityAction
    expires_at: str
    secretless: bool = True
    constraints: tuple[str, ...] = ()
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.access.grant"

    def __post_init__(self) -> None:
        for name, value in (
            ("grant_id", self.grant_id),
            ("request_id", self.request_id),
            ("agent_id", self.agent_id),
            ("resource_id", self.resource_id),
            ("capability", self.capability),
            ("expires_at", self.expires_at),
        ):
            require_text(name, value)
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")
        if not self.secretless:
            raise ContractValidationError(
                "agent grants must remain secretless; use the Secret Broker"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "grantId": self.grant_id,
            "requestId": self.request_id,
            "agentId": self.agent_id,
            "resourceId": self.resource_id,
            "capability": self.capability,
            "action": self.action.value,
            "expiresAt": self.expires_at,
            "secretless": self.secretless,
            "constraints": list(self.constraints),
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AccessGrant:
        return cls(
            grant_id=data["grantId"],
            request_id=data["requestId"],
            agent_id=data["agentId"],
            resource_id=data["resourceId"],
            capability=data["capability"],
            action=CapabilityAction(data["action"]),
            expires_at=data["expiresAt"],
            secretless=data.get("secretless", True),
            constraints=tuple(data.get("constraints", ())),
            schema_version=data.get("schemaVersion", "1.0"),
        )


@dataclass(frozen=True)
class AgentEvent:
    event_id: str
    event_type: EventType
    agent_id: str
    project_id: str
    task_id: str
    correlation_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    occurred_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.agent.event"

    def __post_init__(self) -> None:
        for name, value in (
            ("event_id", self.event_id),
            ("agent_id", self.agent_id),
            ("project_id", self.project_id),
            ("task_id", self.task_id),
            ("correlation_id", self.correlation_id),
            ("occurred_at", self.occurred_at),
        ):
            require_text(name, value)
        if not isinstance(self.payload, dict):
            raise ContractValidationError("payload must be an object")
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")

    def to_dict(self) -> dict[str, Any]:
        return {
            "eventId": self.event_id,
            "eventType": self.event_type.value,
            "agentId": self.agent_id,
            "projectId": self.project_id,
            "taskId": self.task_id,
            "correlationId": self.correlation_id,
            "payload": self.payload,
            "occurredAt": self.occurred_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentEvent:
        return cls(
            event_id=data["eventId"],
            event_type=EventType(data["eventType"]),
            agent_id=data["agentId"],
            project_id=data["projectId"],
            task_id=data["taskId"],
            correlation_id=data["correlationId"],
            payload=data.get("payload", {}),
            occurred_at=data.get("occurredAt", utc_now()),
            schema_version=data.get("schemaVersion", "1.0"),
        )


@dataclass(frozen=True)
class VerificationOutcome:
    verification_id: str
    target_id: str
    project_id: str
    verifier_agent_id: str
    stage: str
    state: VerificationState
    evidence_ids: tuple[str, ...] = ()
    findings: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.verification.outcome"

    def __post_init__(self) -> None:
        for name, value in (
            ("verification_id", self.verification_id),
            ("target_id", self.target_id),
            ("project_id", self.project_id),
            ("verifier_agent_id", self.verifier_agent_id),
            ("stage", self.stage),
            ("created_at", self.created_at),
        ):
            require_text(name, value)
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")
        if self.state == VerificationState.PASSED and self.findings:
            raise ContractValidationError("passed verification cannot contain findings")

    def to_dict(self) -> dict[str, Any]:
        return {
            "verificationId": self.verification_id,
            "targetId": self.target_id,
            "projectId": self.project_id,
            "verifierAgentId": self.verifier_agent_id,
            "stage": self.stage,
            "state": self.state.value,
            "evidenceIds": list(self.evidence_ids),
            "findings": list(self.findings),
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VerificationOutcome:
        return cls(
            verification_id=data["verificationId"],
            target_id=data["targetId"],
            project_id=data["projectId"],
            verifier_agent_id=data["verifierAgentId"],
            stage=data["stage"],
            state=VerificationState(data["state"]),
            evidence_ids=tuple(data.get("evidenceIds", ())),
            findings=tuple(data.get("findings", ())),
            created_at=data.get("createdAt", utc_now()),
            schema_version=data.get("schemaVersion", "1.0"),
        )


@dataclass(frozen=True)
class CorrectionRequest:
    correction_id: str
    source_id: str
    project_id: str
    requested_by: str
    kind: CorrectionKind
    summary: str
    evidence_ids: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    created_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "ryzhuk.correction.request"

    def __post_init__(self) -> None:
        for name, value in (
            ("correction_id", self.correction_id),
            ("source_id", self.source_id),
            ("project_id", self.project_id),
            ("requested_by", self.requested_by),
            ("summary", self.summary),
            ("created_at", self.created_at),
        ):
            require_text(name, value)
        if self.schema_version != "1.0":
            raise ContractValidationError("unsupported schema version")

    def to_dict(self) -> dict[str, Any]:
        return {
            "correctionId": self.correction_id,
            "sourceId": self.source_id,
            "projectId": self.project_id,
            "requestedBy": self.requested_by,
            "kind": self.kind.value,
            "summary": self.summary,
            "evidenceIds": list(self.evidence_ids),
            "constraints": list(self.constraints),
            "createdAt": self.created_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CorrectionRequest:
        return cls(
            correction_id=data["correctionId"],
            source_id=data["sourceId"],
            project_id=data["projectId"],
            requested_by=data["requestedBy"],
            kind=CorrectionKind(data["kind"]),
            summary=data["summary"],
            evidence_ids=tuple(data.get("evidenceIds", ())),
            constraints=tuple(data.get("constraints", ())),
            created_at=data.get("createdAt", utc_now()),
            schema_version=data.get("schemaVersion", "1.0"),
        )


for _contract in (
    AgentIdentity,
    CapabilityRequest,
    AccessGrant,
    AgentEvent,
    VerificationOutcome,
    CorrectionRequest,
):
    register_contract(_contract.CONTRACT_TYPE, "1.0", _contract)
