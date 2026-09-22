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

from agenthub.contracts.common import ContractValidationError
from agenthub.contracts.improvement import AutonomyClass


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


def assess_outcome(measured: dict[str, float], thresholds: dict[str, tuple[str, float]]) -> Outcome:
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
