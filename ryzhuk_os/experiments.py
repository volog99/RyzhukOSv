"""Il registro degli esperimenti di automiglioramento.

Un esperimento nasce in sandbox, viene misurato contro la baseline e resta lì
finché il proprietario non lo promuove: nessuna promozione globale automatica.
Chi promuove è registrato, e una promozione si può annullare (rollback).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum

from ryzhuk_os.contracts.common import ContractValidationError, require_text


class ExperimentStatus(str, Enum):
    SANDBOX = "sandbox"
    MEASURED = "measured"
    PROMOTED = "promoted"
    ROLLED_BACK = "rolled_back"


@dataclass(frozen=True)
class Experiment:
    id: str
    hypothesis: str
    status: ExperimentStatus = ExperimentStatus.SANDBOX
    baseline_metrics: dict = field(default_factory=dict)
    variant_metrics: dict = field(default_factory=dict)
    author: str = ""
    promoter: str = ""

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("hypothesis", self.hypothesis)


def new_experiment(experiment_id: str, hypothesis: str, author: str = "") -> Experiment:
    """Un esperimento nasce in sandbox, mai promosso."""
    return Experiment(id=experiment_id, hypothesis=hypothesis, author=author)


def measure(experiment: Experiment, baseline: dict, variant: dict) -> Experiment:
    """Registra le metriche baseline/variante dopo il benchmark."""
    if experiment.status is not ExperimentStatus.SANDBOX:
        raise ContractValidationError("only a sandbox experiment can be measured")
    return replace(
        experiment,
        status=ExperimentStatus.MEASURED,
        baseline_metrics=dict(baseline),
        variant_metrics=dict(variant),
    )


def promote(experiment: Experiment, actor: str, is_owner: bool) -> Experiment:
    """Solo il proprietario promuove un esperimento misurato."""
    if experiment.status is not ExperimentStatus.MEASURED:
        raise ContractValidationError("only a measured experiment can be promoted")
    if not is_owner:
        raise ContractValidationError("only the owner can promote an experiment")
    if not (actor or "").strip():
        raise ContractValidationError("a promotion needs a promoter")
    return replace(experiment, status=ExperimentStatus.PROMOTED, promoter=actor)


def rollback(experiment: Experiment) -> Experiment:
    """Annulla una promozione: l'esperimento torna in uno stato chiuso."""
    if experiment.status is not ExperimentStatus.PROMOTED:
        raise ContractValidationError("only a promoted experiment can be rolled back")
    return replace(experiment, status=ExperimentStatus.ROLLED_BACK)
