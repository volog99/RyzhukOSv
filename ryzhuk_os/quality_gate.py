"""Deterministic quality/risk gate for AI outputs.

The gate never treats model confidence as truth. It combines structural validity,
evidence, freshness, risk and verification state and returns a conservative
decision. It has no provider/model dependency.
"""
from __future__ import annotations
from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable

class GateDecision(StrEnum):
    ACCEPT = "accept"
    VERIFY = "verify"
    ESCALATE = "escalate"
    REJECT = "reject"

@dataclass(frozen=True)
class QualityEvidence:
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
    risk: str = "low"
    quality_target: float = 0.80
    evidence: QualityEvidence = QualityEvidence()
    confidence: float | None = None
    destructive: bool = False
    monetary: bool = False
    security_sensitive: bool = False

@dataclass(frozen=True)
class QualityGateResult:
    decision: GateDecision
    score: float
    reasons: tuple[str, ...]
    verification_required: bool

def evaluate(request: QualityGateRequest) -> QualityGateResult:
    e = request.evidence
    reasons: list[str] = []
    score = 0.0
    score += 0.20 if e.schema_valid else 0.0
    score += 0.15 if e.authorization_ok else 0.0
    score += 0.15 if e.evidence_present else 0.0
    score += 0.10 if e.evidence_fresh else 0.0
    score += 0.15 * max(0.0, min(1.0, e.source_quality))
    score += 0.15 if (e.factual_checks_passed or e.deterministic_validation_passed) else 0.0
    score += 0.10 if e.independent_verification_passed else 0.0
    score = round(score, 4)

    if not e.authorization_ok:
        return QualityGateResult(GateDecision.REJECT, score, ("authorization failed",), True)
    if e.contradictions:
        reasons.append("contradictory evidence")
    if not e.schema_valid:
        reasons.append("structured output schema invalid")
    if request.security_sensitive or request.destructive or request.monetary:
        if not e.independent_verification_passed:
            reasons.append("high-risk action requires independent verification")
            return QualityGateResult(GateDecision.VERIFY, score, tuple(reasons), True)
    if request.risk == "critical" and not e.independent_verification_passed:
        reasons.append("critical risk requires independent verification")
        return QualityGateResult(GateDecision.ESCALATE, score, tuple(reasons), True)
    if not e.schema_valid:
        return QualityGateResult(GateDecision.REJECT, score, tuple(reasons), True)
    if not e.evidence_present and request.risk in {"medium", "high", "critical"}:
        reasons.append("insufficient evidence")
        return QualityGateResult(GateDecision.VERIFY, score, tuple(reasons), True)
    if e.contradictions:
        return QualityGateResult(GateDecision.ESCALATE, score, tuple(reasons), True)
    if score < request.quality_target:
        reasons.append(f"quality score {score:.4f} below target {request.quality_target:.4f}")
        return QualityGateResult(GateDecision.ESCALATE, score, tuple(reasons), True)
    return QualityGateResult(GateDecision.ACCEPT, score, tuple(reasons), False)
