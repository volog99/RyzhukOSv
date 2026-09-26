"""La Transition Awareness: il modello nuovo riconosce la transizione.

Ogni cambio produce un `ModelTransitionEvent` e un `ContinuityBrief`. Il nuovo
modello verifica strumenti e memoria, si confronta con il precedente e comunica
differenze misurate (guadagni, perdite, incertezza). Una transizione incompatibile
(strumenti o memoria non verificati) viene segnalata come non compatibile.
"""

from __future__ import annotations

from dataclasses import dataclass

from ryzhuk_os.contracts.model_management import ModelTransitionEvent
from ryzhuk_os.model_evaluation import compare


@dataclass(frozen=True)
class ContinuityBrief:
    from_artifact_id: str
    to_artifact_id: str
    tools_verified: bool
    memory_verified: bool
    gains: dict
    losses: dict
    uncertainty: dict
    compatible: bool


def build_brief(
    from_artifact_id: str,
    to_artifact_id: str,
    stable: dict,
    candidate: dict,
    tools_verified: bool = True,
    memory_verified: bool = True,
) -> ContinuityBrief:
    result = compare(stable, candidate)
    uncertainty = {k: v for k, v in stable.items() if k not in candidate}
    return ContinuityBrief(
        from_artifact_id=from_artifact_id,
        to_artifact_id=to_artifact_id,
        tools_verified=tools_verified,
        memory_verified=memory_verified,
        gains=result["gains"],
        losses=result["losses"],
        uncertainty=uncertainty,
        compatible=tools_verified and memory_verified,
    )


def summarize(brief: ContinuityBrief) -> str:
    parts = [
        f"transizione {brief.from_artifact_id} -> {brief.to_artifact_id}",
        f"guadagni={brief.gains or 'nessuno'}",
        f"perdite={brief.losses or 'nessuna'}",
        f"incertezza={brief.uncertainty or 'nessuna'}",
        f"compatibile={brief.compatible}",
    ]
    return "; ".join(parts)


def create_transition_event(brief: ContinuityBrief) -> ModelTransitionEvent:
    return ModelTransitionEvent(
        id=f"transition-{brief.from_artifact_id}-{brief.to_artifact_id}",
        from_artifact_id=brief.from_artifact_id,
        to_artifact_id=brief.to_artifact_id,
        continuity_brief=summarize(brief),
    )
