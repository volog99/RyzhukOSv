"""La governance adattiva del Governor: modalita' operative e monitoraggio esiti.

La sezione 8.2 definisce le classi di autonomia G0-G4; la sezione 14 impone il
downgrade immediato a Observer Mode quando manca telemetria, ledger o verifier;
la sezione 6.6 affida all'Outcome Monitor la misura dell'effetto reale per
confermare, sospendere o annullare la modifica.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.improvement import AutonomyClass


class GovernorMode(str, Enum):
    OBSERVER = "observer"
    RESEARCH = "research"
    SANDBOX = "sandbox"
    AUTONOMOUS = "autonomous"


MODE_BY_AUTONOMY = {
    AutonomyClass.OBSERVATION: GovernorMode.OBSERVER,
    AutonomyClass.SAFE_OPTIMIZATION: GovernorMode.AUTONOMOUS,
    AutonomyClass.REVERSIBLE_EXPERIMENT: GovernorMode.SANDBOX,
    AutonomyClass.CONTROLLED_CHANGE: GovernorMode.SANDBOX,
    AutonomyClass.CRITICAL_ACTION: GovernorMode.OBSERVER,
}


class Outcome(str, Enum):
    CONFIRMED = "confirmed"
    SUSPENDED = "suspended"
    ROLLED_BACK = "rolled_back"


@dataclass(frozen=True)
class GovernanceState:
    """La salute dell'infrastruttura che il Governor non puo' fabbricare."""

    telemetry_ok: bool
    ledger_ok: bool
    verifier_ok: bool


def mode_for(autonomy: AutonomyClass, state: GovernanceState) -> GovernorMode:
    """La modalita' effettiva, con downgrade a Observer se l'infrastruttura manca.

    La perdita di telemetria, ledger o verifier blocca la promozione ma non
    l'osservazione: il Governor degrada subito a Observer Mode.
    """
    if not (state.telemetry_ok and state.ledger_ok and state.verifier_ok):
        return GovernorMode.OBSERVER
    return MODE_BY_AUTONOMY[autonomy]


def can_promote(mode: GovernorMode) -> bool:
    """Solo sandbox o autonomo possono promuovere; observer e research no."""
    return mode in (GovernorMode.SANDBOX, GovernorMode.AUTONOMOUS)


_COMPARATORS: dict[str, Callable[[float, float], bool]] = {
    "gt": lambda value, target: value > target,
    "lt": lambda value, target: value < target,
    "gte": lambda value, target: value >= target,
    "lte": lambda value, target: value <= target,
    "eq": lambda value, target: value == target,
}


def _satisfies(value: float, operator: str, target: float) -> bool:
    comparator = _COMPARATORS.get(operator)
    if comparator is None:
        raise ContractValidationError("unknown threshold operator: " + operator)
    return comparator(value, target)


def assess_outcome(
    measured: dict[str, float], thresholds: dict[str, tuple[str, float]]
) -> Outcome:
    """Conferma, sospende o annulla in base ai valori misurati e alle soglie.

    - ogni soglia mancante rende l'esito sospeso (telemetria incompleta);
    - una soglia violata annulla la modifica (rollback automatico);
    - tutte rispettate confermano.
    """
    missing = [metric for metric in thresholds if metric not in measured]
    if missing:
        return Outcome.SUSPENDED
    for metric, (operator, target) in thresholds.items():
        if not _satisfies(measured[metric], operator, target):
            return Outcome.ROLLED_BACK
    return Outcome.CONFIRMED


@dataclass(frozen=True)
class Diagnosis:
    """Una metrica violata, correlata dal System Observer per aprire una missione."""

    metric: str
    observed: float
    operator: str
    target: float

    @property
    def detail(self) -> str:
        return (
            self.metric
            + " = "
            + str(self.observed)
            + " viola "
            + self.operator
            + " "
            + str(self.target)
        )


def detect_degradation(
    measured: dict[str, float], thresholds: dict[str, tuple[str, float]]
) -> tuple[Diagnosis, ...]:
    """Il System Observer correla la telemetria: ogni soglia violata diventa una diagnosi.

    Il criterio 17 vuole che un degrado simulato produca una diagnosi e una
    ImprovementProposal tracciabile. Questa funzione e' il primo passo: dalle
    metriche osservate alle diagnosi che alimentano la proposta.
    """
    diagnoses: list[Diagnosis] = []
    for metric, (operator, target) in thresholds.items():
        observed = measured.get(metric)
        if observed is None:
            continue
        if not _satisfies(observed, operator, target):
            diagnoses.append(
                Diagnosis(
                    metric=metric, observed=observed, operator=operator, target=target
                )
            )
    return tuple(diagnoses)


def compare_baseline(
    baseline: dict[str, float], variant: dict[str, float]
) -> dict[str, float]:
    """Il delta (variante - baseline) per ogni metrica condivisa.

    Un delta negativo su una metrica "minore e' meglio" (es. latenza, errori)
    indica un miglioramento: e' il confronto misurabile richiesto dal criterio 20.
    """
    deltas: dict[str, float] = {}
    for metric in sorted(set(baseline) & set(variant)):
        deltas[metric] = variant[metric] - baseline[metric]
    return deltas
