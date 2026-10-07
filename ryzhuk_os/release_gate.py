"""Release Gate: nessun artefatto arriva al rilascio senza prove e review."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ReleaseDecision:
    artifact_id: str
    allowed: bool
    reasons: tuple[str, ...] = ()
    evidence_count: int = 0
    approved: bool = False

    def to_dict(self):
        return {
            "artifactId": self.artifact_id,
            "allowed": self.allowed,
            "reasons": list(self.reasons),
            "evidenceCount": self.evidence_count,
            "approved": self.approved,
        }


class ReleaseGate:
    """Gate finale derivato da stato artifact/review, senza nuovo store."""

    def __init__(self, *, ledger=None):
        self.ledger = ledger

    def evaluate(
        self,
        artifact: Any,
        *,
        review_approved: bool,
        evidence: tuple[str, ...] = (),
        approval_state: str | None = None,
    ) -> ReleaseDecision:
        reasons = []
        if approval_state is None and getattr(artifact, "approval_state", None) is None:
            reasons.append("approval state mancante")
        else:
            raw_state = (
                approval_state
                if approval_state is not None
                else getattr(artifact, "approval_state")
            )
            state = getattr(raw_state, "value", str(raw_state))
            if state.lower() not in {"approved", "reviewed"}:
                reasons.append("artefatto non approvato")
        if not review_approved:
            reasons.append("review indipendente non approvata")
        if not evidence:
            reasons.append("evidenze mancanti")
        allowed = not reasons
        return ReleaseDecision(
            getattr(artifact, "id", ""),
            allowed,
            tuple(reasons),
            len(evidence),
            review_approved,
        )

    def record(
        self, decision: ReleaseDecision, *, actor: str = "system"
    ) -> ReleaseDecision:
        if self.ledger is not None:
            self.ledger.write(
                "release-gate",
                "allowed" if decision.allowed else "blocked",
                actor=actor,
                detail=str(decision.to_dict()),
            )
        return decision
