"""Evaluation -> evidence -> proposal -> approval -> policy version loop."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class EvaluationEvidence:
    cycle_id: str
    score: float
    outcome: str
    failures: tuple[str, ...] = ()
    strengths: tuple[str, ...] = ()
    metrics: dict[str, float] | None = None

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class ImprovementProposal:
    proposal_id: str
    evidence_id: str
    change: str
    rationale: str
    risk_level: str = "medium"
    status: str = "proposed"

    def to_dict(self):
        return asdict(self)


class ImprovementLoop:
    def __init__(
        self,
        *,
        approve: Callable[[ImprovementProposal], bool] | None = None,
        policy_store: Callable[[dict[str, Any]], None] | None = None,
        audit: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.approve = approve or (lambda _: False)
        self.policy_store = policy_store
        self.audit = audit
        self.evidence: dict[str, EvaluationEvidence] = {}
        self.proposals: dict[str, ImprovementProposal] = {}

    def record(self, e: EvaluationEvidence) -> EvaluationEvidence:
        if not 0 <= e.score <= 1:
            raise ValueError("score must be 0..1")
        self.evidence[e.cycle_id] = e
        self._emit("evidence", e.to_dict())
        return e

    def propose(
        self, evidence_id: str, change: str, rationale: str, risk_level: str = "medium"
    ) -> ImprovementProposal:
        if evidence_id not in self.evidence:
            raise ValueError("unknown evidence")
        p = ImprovementProposal(
            "imp_" + uuid.uuid4().hex, evidence_id, change, rationale, risk_level
        )
        self.proposals[p.proposal_id] = p
        self._emit("proposal", p.to_dict())
        return p

    def approve_and_apply(self, proposal_id: str) -> ImprovementProposal:
        p = self.proposals[proposal_id]
        if not self.approve(p):
            rejected = ImprovementProposal(**{**asdict(p), "status": "rejected"})
            self.proposals[proposal_id] = rejected
            return rejected
        applied = ImprovementProposal(**{**asdict(p), "status": "approved"})
        self.proposals[proposal_id] = applied
        if self.policy_store:
            self.policy_store(
                {
                    "proposal": applied.to_dict(),
                    "evidence": self.evidence[applied.evidence_id].to_dict(),
                }
            )
        self._emit("applied", applied.to_dict())
        return applied

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self.audit:
            self.audit({"event": "improvement." + event, "data": data})
