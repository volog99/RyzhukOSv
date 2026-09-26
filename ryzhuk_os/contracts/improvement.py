from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now


class AutonomyClass(str, Enum):
    OBSERVATION = "g0"
    SAFE_OPTIMIZATION = "g1"
    REVERSIBLE_EXPERIMENT = "g2"
    CONTROLLED_CHANGE = "g3"
    CRITICAL_ACTION = "g4"


@dataclass(frozen=True)
class ImprovementProposal:
    id: str
    project_id: str
    trigger: str
    diagnosis: str
    baseline: str
    objective: str
    proposed_solution: str
    autonomy_class: AutonomyClass
    alternatives: tuple[str, ...] = ()
    affected_components: tuple[str, ...] = ()
    cost_estimate: str = ""
    risk: str = ""
    experiments: tuple[str, ...] = ()
    success_thresholds: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    approvals: tuple[str, ...] = ()
    canary_plan: str = ""
    rollback_plan: str = ""
    status: str = "draft"
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "improvement-proposal"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("project_id", self.project_id)
        require_text("trigger", self.trigger)
        require_text("diagnosis", self.diagnosis)
        require_text("baseline", self.baseline)
        require_text("objective", self.objective)
        require_text("proposed_solution", self.proposed_solution)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "projectId": self.project_id,
            "trigger": self.trigger,
            "diagnosis": self.diagnosis,
            "baseline": self.baseline,
            "objective": self.objective,
            "proposedSolution": self.proposed_solution,
            "autonomyClass": self.autonomy_class.value,
            "alternatives": list(self.alternatives),
            "affectedComponents": list(self.affected_components),
            "costEstimate": self.cost_estimate,
            "risk": self.risk,
            "experiments": list(self.experiments),
            "successThresholds": list(self.success_thresholds),
            "evidence": list(self.evidence),
            "approvals": list(self.approvals),
            "canaryPlan": self.canary_plan,
            "rollbackPlan": self.rollback_plan,
            "status": self.status,
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ImprovementProposal":
        return cls(
            id=str(data.get("id", "")),
            project_id=str(data.get("projectId", "")),
            trigger=str(data.get("trigger", "")),
            diagnosis=str(data.get("diagnosis", "")),
            baseline=str(data.get("baseline", "")),
            objective=str(data.get("objective", "")),
            proposed_solution=str(data.get("proposedSolution", "")),
            autonomy_class=AutonomyClass(str(data.get("autonomyClass", ""))),
            alternatives=tuple(data.get("alternatives", ())),
            affected_components=tuple(data.get("affectedComponents", ())),
            cost_estimate=str(data.get("costEstimate", "")),
            risk=str(data.get("risk", "")),
            experiments=tuple(data.get("experiments", ())),
            success_thresholds=tuple(data.get("successThresholds", ())),
            evidence=tuple(data.get("evidence", ())),
            approvals=tuple(data.get("approvals", ())),
            canary_plan=str(data.get("canaryPlan", "")),
            rollback_plan=str(data.get("rollbackPlan", "")),
            status=str(data.get("status", "draft")),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


@dataclass(frozen=True)
class ExperimentRecord:
    id: str
    project_id: str
    proposal_id: str
    baseline: str
    variant: str
    environment: str
    decision: str
    dataset: str = ""
    models: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    budget: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)
    results: dict = field(default_factory=dict)
    verifier: str = ""
    anomalies: tuple[str, ...] = ()
    revision: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    schema_version: str = "1.0"

    CONTRACT_TYPE: ClassVar[str] = "experiment-record"

    def __post_init__(self):
        require_text("id", self.id)
        require_text("project_id", self.project_id)
        require_text("proposal_id", self.proposal_id)
        require_text("baseline", self.baseline)
        require_text("variant", self.variant)
        require_text("environment", self.environment)
        require_text("decision", self.decision)
        if self.revision < 0:
            raise ContractValidationError("revision must be non-negative")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "projectId": self.project_id,
            "proposalId": self.proposal_id,
            "baseline": self.baseline,
            "variant": self.variant,
            "environment": self.environment,
            "decision": self.decision,
            "dataset": self.dataset,
            "models": list(self.models),
            "tools": list(self.tools),
            "budget": self.budget,
            "metrics": self.metrics,
            "results": self.results,
            "verifier": self.verifier,
            "anomalies": list(self.anomalies),
            "revision": self.revision,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ExperimentRecord":
        return cls(
            id=str(data.get("id", "")),
            project_id=str(data.get("projectId", "")),
            proposal_id=str(data.get("proposalId", "")),
            baseline=str(data.get("baseline", "")),
            variant=str(data.get("variant", "")),
            environment=str(data.get("environment", "")),
            decision=str(data.get("decision", "")),
            dataset=str(data.get("dataset", "")),
            models=tuple(data.get("models", ())),
            tools=tuple(data.get("tools", ())),
            budget=dict(data.get("budget", {})),
            metrics=dict(data.get("metrics", {})),
            results=dict(data.get("results", {})),
            verifier=str(data.get("verifier", "")),
            anomalies=tuple(data.get("anomalies", ())),
            revision=int(data.get("revision", 0)),
            created_at=str(data.get("createdAt", utc_now())),
            updated_at=str(data.get("updatedAt", utc_now())),
            schema_version=str(data.get("schemaVersion", "1.0")),
        )


register_contract(ImprovementProposal.CONTRACT_TYPE, "1.0", ImprovementProposal)
register_contract(ExperimentRecord.CONTRACT_TYPE, "1.0", ExperimentRecord)
