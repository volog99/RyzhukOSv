"""Pipeline coordinata per review indipendente di artefatti e work order.

Collega Agent Message Bus, ArtifactPipeline e routing indipendente senza creare
un secondo database, bus o sistema di policy. Il modello reviewer resta esterno.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .agent_message_bus import AgentMessage, AgentMessageBus
from .contracts.artifacts import ApprovalState, Artifact
from .contracts.common import ContractValidationError, utc_now
from .contracts.work_order import WorkOrder, WorkOrderStatus
from .model_routing import RoutingDecision, route_review
from .provenance import ArtifactPipeline


@dataclass(frozen=True)
class ReviewRequest:
    id: str
    artifact_id: str
    work_order_id: str
    project_id: str
    author_role: str
    author_provider: str
    reviewer_role: str = "Independent Verifier"
    criteria: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    correlation_id: str = ""

    def __post_init__(self) -> None:
        for name, value in (
            ("id", self.id),
            ("artifact_id", self.artifact_id),
            ("work_order_id", self.work_order_id),
            ("project_id", self.project_id),
            ("author_role", self.author_role),
            ("author_provider", self.author_provider),
        ):
            if not value.strip():
                raise ContractValidationError(name + " is required")
        if self.author_role == self.reviewer_role:
            raise ContractValidationError("reviewer role must differ from author role")
        if not self.criteria:
            raise ContractValidationError("review criteria are required")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "artifactId": self.artifact_id,
            "workOrderId": self.work_order_id,
            "projectId": self.project_id,
            "authorRole": self.author_role,
            "authorProvider": self.author_provider,
            "reviewerRole": self.reviewer_role,
            "criteria": list(self.criteria),
            "evidenceRefs": list(self.evidence_refs),
            "correlationId": self.correlation_id,
        }


@dataclass(frozen=True)
class ReviewDecision:
    request_id: str
    artifact_id: str
    reviewer_role: str
    approved: bool
    findings: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    score: float | None = None
    note: str = ""

    def __post_init__(self) -> None:
        if not self.request_id.strip() or not self.artifact_id.strip():
            raise ContractValidationError("request_id and artifact_id are required")
        if not self.reviewer_role.strip():
            raise ContractValidationError("reviewer_role is required")
        if self.score is not None and not 0 <= self.score <= 10:
            raise ContractValidationError("score must be between 0 and 10")
        if not self.approved and not self.findings and not self.note.strip():
            raise ContractValidationError("a rejected review needs findings or a note")

    def to_dict(self) -> dict:
        return {
            "requestId": self.request_id,
            "artifactId": self.artifact_id,
            "reviewerRole": self.reviewer_role,
            "approved": self.approved,
            "findings": list(self.findings),
            "evidenceRefs": list(self.evidence_refs),
            "score": self.score,
            "note": self.note,
        }


class ReviewPipeline:
    """Orchestratore deterministico della review; il modello resta esterno."""

    def __init__(
        self,
        bus: AgentMessageBus,
        *,
        artifacts: ArtifactPipeline | None = None,
        reviewer_role: str = "Independent Verifier",
    ) -> None:
        self.bus = bus
        self.artifacts = artifacts or ArtifactPipeline()
        self.reviewer_role = reviewer_role

    def route(self, request: ReviewRequest) -> RoutingDecision:
        return route_review(request.author_provider)

    def submit(
        self, request: ReviewRequest, *, reviewer_agent: str = "independent-reviewer"
    ) -> str:
        message = AgentMessage(
            type="review_request",
            sender=request.author_role,
            recipient=reviewer_agent,
            summary="Review indipendente richiesta per " + request.artifact_id,
            project_id=request.project_id,
            task_id=request.work_order_id,
            artifact_refs=(request.artifact_id,),
            context_refs=request.evidence_refs,
            requested_action="review_artifact",
            priority="high",
            requires_ack=True,
            correlation_id=request.correlation_id or request.id,
        )
        return self.bus.publish(message)

    def validate_decision(
        self, request: ReviewRequest, artifact: Artifact, decision: ReviewDecision
    ) -> None:
        if artifact.id != request.artifact_id:
            raise ContractValidationError("artifact does not match review request")
        if artifact.work_order_id != request.work_order_id:
            raise ContractValidationError("artifact does not match work order")
        if decision.request_id != request.id:
            raise ContractValidationError("decision does not match review request")
        if decision.artifact_id != artifact.id:
            raise ContractValidationError("decision does not match artifact")
        if decision.reviewer_role != request.reviewer_role:
            raise ContractValidationError("unexpected reviewer role")
        if artifact.approval_state is not ApprovalState.DRAFT:
            raise ContractValidationError(
                "only draft artifacts can enter independent review"
            )
        if not (decision.evidence_refs or request.evidence_refs):
            raise ContractValidationError("review decision needs evidence references")

    def apply_artifact(
        self, request: ReviewRequest, artifact: Artifact, decision: ReviewDecision
    ) -> Artifact:
        self.validate_decision(request, artifact, decision)
        return (
            self.artifacts.review(artifact)
            if decision.approved
            else self.artifacts.reject(artifact)
        )

    def apply_work_order(
        self, order: WorkOrder, *, request: ReviewRequest, decision: ReviewDecision
    ) -> WorkOrder:
        if order.id != request.work_order_id:
            raise ContractValidationError("work order does not match review request")
        if decision.request_id != request.id:
            raise ContractValidationError("decision does not match review request")
        if order.status is not WorkOrderStatus.INDEPENDENT_REVIEW:
            raise ContractValidationError("order is not awaiting independent review")
        status = (
            WorkOrderStatus.INTEGRATION_REVIEW
            if decision.approved
            else WorkOrderStatus.REJECTED
        )
        return replace(
            order, status=status, revision=order.revision + 1, updated_at=utc_now()
        )

    def publish_result(
        self,
        request: ReviewRequest,
        decision: ReviewDecision,
        *,
        reviewer_agent: str = "director",
    ) -> str:
        message = AgentMessage(
            type="review_result",
            sender=decision.reviewer_role,
            recipient=reviewer_agent,
            summary=("Review approvata: " if decision.approved else "Review respinta: ")
            + request.artifact_id,
            project_id=request.project_id,
            task_id=request.work_order_id,
            artifact_refs=(request.artifact_id,),
            context_refs=decision.evidence_refs or request.evidence_refs,
            requested_action="apply_review_result",
            priority="high",
            requires_ack=True,
            correlation_id=request.correlation_id or request.id,
            causation_id=request.id,
        )
        return self.bus.publish(message)
