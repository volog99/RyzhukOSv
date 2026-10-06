"""Deterministic quality/risk gate for AI outputs."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class GateDecision(str, Enum):
    """Conservative disposition for an untrusted AI result."""

    ACCEPT = "accept"
    VERIFY = "verify"
    ESCALATE = "escalate"
    REJECT = "reject"


@dataclass(frozen=True)
class QualityEvidence:
    """Evidence available to the gate."""

    schema_valid: bool = True
    evidence_present: bool = False
    evidence_fresh: bool = True
    source_quality: float = 0.0
    factual_checks_passed: bool = False
    contradictions: bool = False
    authorization_ok: bool = True
    deterministic_validation_passed: bool = False
    independent_verification_passed: bool = False


@dataclass(frozen=True)
class QualityGateRequest:
    """Policy inputs for one quality decision."""

    risk: str = "low"
    quality_target: float = 0.80
    evidence: QualityEvidence = QualityEvidence()
    destructive: bool = False
    monetary: bool = False
    security_sensitive: bool = False


@dataclass(frozen=True)
class QualityGateResult:
    """Decision plus machine-readable evidence for the decision."""

    decision: GateDecision
    score: float
    reasons: tuple[str, ...]
    verification_required: bool


def evaluate(request: QualityGateRequest) -> QualityGateResult:
    """Evaluate an AI result without trusting model confidence as truth."""
    evidence = request.evidence
    reasons: list[str] = []
    score = 0.0
    score += 0.20 if evidence.schema_valid else 0.0
    score += 0.15 if evidence.authorization_ok else 0.0
    score += 0.15 if evidence.evidence_present else 0.0
    score += 0.10 if evidence.evidence_fresh else 0.0
    score += 0.15 * max(0.0, min(1.0, evidence.source_quality))
    score += (
        0.15
        if (
            evidence.factual_checks_passed
            or evidence.deterministic_validation_passed
        )
        else 0.0
    )
    score += 0.10 if evidence.independent_verification_passed else 0.0
    score = round(score, 4)

    if not evidence.authorization_ok:
        return QualityGateResult(
            GateDecision.REJECT,
            score,
            ("authorization failed",),
            True,
        )

    if evidence.contradictions:
        reasons.append("contradictory evidence")
    if not evidence.schema_valid:
        reasons.append("structured output schema invalid")

    high_risk = request.security_sensitive or request.destructive or request.monetary
    if high_risk and not evidence.independent_verification_passed:
        reasons.append("high-risk action requires independent verification")
        return QualityGateResult(GateDecision.VERIFY, score, tuple(reasons), True)

    if request.risk == "critical" and not evidence.independent_verification_passed:
        reasons.append("critical risk requires independent verification")
        return QualityGateResult(GateDecision.ESCALATE, score, tuple(reasons), True)

    if not evidence.schema_valid:
        return QualityGateResult(GateDecision.REJECT, score, tuple(reasons), True)

    if not evidence.evidence_present and request.risk in {"medium", "high", "critical"}:
        reasons.append("insufficient evidence")
        return QualityGateResult(GateDecision.VERIFY, score, tuple(reasons), True)

    if evidence.contradictions:
        return QualityGateResult(GateDecision.ESCALATE, score, tuple(reasons), True)

    if score < request.quality_target:
        reasons.append(
            f"quality score {score:.4f} below target {request.quality_target:.4f}"
        )
        return QualityGateResult(GateDecision.ESCALATE, score, tuple(reasons), True)

    return QualityGateResult(GateDecision.ACCEPT, score, tuple(reasons), False)
