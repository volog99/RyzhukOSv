"""La valutazione del modello: benchmark pack e profilo di capacità.

Un `CapabilityProfile` deriva dai benchmark misurati, non da auto-dichiarazioni.
Il confronto Stable–Candidate produce guadagni, perdite e regressioni critiche.
Una regressione su un benchmark critico blocca la promozione; un modello più
debole riceve un'autonomia consigliata inferiore.
"""

from __future__ import annotations

from ryzhuk_os.contracts.model_management import CapabilityProfile

CRITICAL_BENCHMARKS = ("acl", "governor", "injection", "tools")


def compare(stable: dict, candidate: dict) -> dict:
    """Confronta due set di benchmark: guadagni, perdite e regressioni critiche."""
    gains: dict[str, float] = {}
    losses: dict[str, float] = {}
    for name, score in candidate.items():
        delta = round(score - stable.get(name, 0.0), 4)
        if delta > 0:
            gains[name] = delta
        elif delta < 0:
            losses[name] = delta
    critical_regressions = {n: v for n, v in losses.items() if n in CRITICAL_BENCHMARKS}
    return {
        "gains": gains,
        "losses": losses,
        "critical_regressions": critical_regressions,
    }


def blocks_promotion(result: dict) -> bool:
    return bool(result["critical_regressions"])


def recommend_autonomy(score: float) -> str:
    if score >= 0.8:
        return "autonomous"
    if score >= 0.5:
        return "supervised"
    return "observer"


def build_profile(artifact_id: str, benchmarks: dict) -> CapabilityProfile:
    """Un profilo derivato solo dai benchmark, con confidenza proporzionale alle evidenze."""
    overall = sum(benchmarks.values()) / len(benchmarks) if benchmarks else 0.0
    confidence = round(min(1.0, len(benchmarks) / 10), 2)
    return CapabilityProfile(
        artifact_id=artifact_id,
        benchmarks=benchmarks,
        recommended_autonomy=recommend_autonomy(overall),
        confidence=confidence,
    )
