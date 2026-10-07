"""Risk-aware acceptance gate for agent results."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class GateDecision(str, Enum):
    ACCEPT = "accept"
    VERIFY = "verify"
    ESCALATE = "escalate"
    REJECT = "reject"


@dataclass(frozen=True)
class QualityEvidence:
    verified: bool = False
    evidence_count: int = 0
    contradictions: int = 0
    authorized: bool = True
    schema_valid: bool = True


@dataclass(frozen=True)
class QualityGateResult:
    decision: GateDecision
    reason: str


def evaluate(
    *,
    score: float | None,
    risk_level: str = "low",
    evidence: QualityEvidence | None = None,
    quality_threshold: float = 0.80,
) -> QualityGateResult:
    evidence = evidence or QualityEvidence()
    if not evidence.authorized:
        return QualityGateResult(GateDecision.REJECT, "authorization failure")
    if not evidence.schema_valid:
        return QualityGateResult(
            GateDecision.REJECT, "structured output schema validation failed"
        )
    if evidence.contradictions > 0:
        return QualityGateResult(GateDecision.ESCALATE, "contradictory evidence")
    if (
        risk_level.lower()
        in {"high", "critical", "destructive", "monetary", "security"}
        and not evidence.verified
    ):
        return QualityGateResult(
            GateDecision.ESCALATE, "high-risk result requires independent verification"
        )
    if score is None or score < quality_threshold:
        return QualityGateResult(GateDecision.ESCALATE, "quality threshold not met")
    if not evidence.verified and evidence.evidence_count == 0:
        return QualityGateResult(
            GateDecision.VERIFY, "result lacks independent evidence"
        )
    return QualityGateResult(
        GateDecision.ACCEPT, "quality and evidence requirements met"
    )
