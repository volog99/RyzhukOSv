"""Contratto `ManagerDecision` (spec ambienti e sessioni, sezioni 3 e 5).

Una decisione del gestore delle sessioni: la regola (R1-R8) che l'ha presa, i dati che l'hanno
fatta scattare (solo valori semplici), l'azione, le sessioni o gli ambienti toccati, lo stato e
il perche'. Il modulo non entra in `contracts/__init__.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, ClassVar

from ._campi import Contratto, errore, imposta, opzionale, scelta, testi, testo
from .codec import register_contract

SCHEMA_VERSION = 1


class Rule(str, Enum):
    R1 = "R1"
    R2 = "R2"
    R3 = "R3"
    R4 = "R4"
    R5 = "R5"
    R6 = "R6"
    R7 = "R7"
    R8 = "R8"


class DecisionState(str, Enum):
    PROPOSTA = "proposta"
    APPLICATA = "applicata"
    FORZATA = "forzata"
    ANNULLATA = "annullata"
    RIFIUTATA = "rifiutata"


def _inputs(valore: Any) -> dict:
    if valore is None:
        return {}
    if not isinstance(valore, dict):
        raise errore("inputs: serve un oggetto")
    pulito = {}
    for chiave, dato in valore.items():
        if not isinstance(chiave, str) or not chiave.strip():
            raise errore("inputs: ogni chiave e' un testo non vuoto")
        if not isinstance(dato, (str, int, float, bool)):
            raise errore("inputs: servono solo valori semplici (testo, numero, vero o falso)")
        pulito[chiave] = dato
    return pulito


@dataclass(frozen=True)
class ManagerDecision(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "manager-decision"

    decision_id: str
    rule: Rule
    action: str
    reason: str
    inputs: dict = field(default_factory=dict)
    targets: tuple[str, ...] = ()
    state: DecisionState = DecisionState.PROPOSTA
    created_at: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        for nome in ("decision_id", "action", "reason"):
            imposta(self, nome, testo(nome, getattr(self, nome)))
        imposta(self, "rule", scelta(Rule, "rule", self.rule))
        imposta(self, "state", scelta(DecisionState, "state", self.state))
        imposta(self, "inputs", _inputs(self.inputs))
        imposta(self, "targets", testi("targets", self.targets))
        imposta(self, "created_at", opzionale("createdAt", self.created_at))


register_contract(ManagerDecision.CONTRACT_TYPE, str(SCHEMA_VERSION), ManagerDecision)
