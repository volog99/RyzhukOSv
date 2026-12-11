"""Contratto `ProjectPhaseState` (spec plancia e squadra, sezioni 6bis e 9; tappa S19).

Un progetto e' un work order radice nel `WorkflowStore`. Gli stati di `TRANSITIONS` non
distinguono idea, spec e piano: lo fa la fase, salvata nel payload del checkpoint
(`payload["phase"]`, `payload["project_id"]`, `payload["project_phase"]`).

Regole:
- le fasi vanno in ordine (`PHASE_ORDER`): una fase che salta la precedente e' rifiutata, un
  ritorno indietro (riavvolgimento, verifica negativa) e' ammesso;
- tre ok del capo (`ApprovalGate`: idea, spec, prodotto), ognuno legato all'impronta del
  documento approvato: vale solo se coincide con l'impronta del documento attuale;
- l'ok della spec porta il progetto dalla fase `spec` alla fase `plan` (lo stato resta
  `planned`, spec 6bis).

Il modulo non entra in `contracts/__init__.py`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, ClassVar

from .campi import Contratto, errore, imposta, opzionale, scelta, testo
from .codec import register_contract

__all__ = [
    "GATE_FOR_TARGET",
    "GATE_PHASE",
    "PHASE_ORDER",
    "SCHEMA_VERSION",
    "ApprovalGate",
    "ProjectPhase",
    "ProjectPhaseState",
    "check_phase_step",
    "phase_for",
]

SCHEMA_VERSION = 1


class ProjectPhase(str, Enum):
    REQUEST = "request"
    IDEA = "idea"
    SPEC = "spec"
    PLAN = "plan"
    EXECUTE = "execute"
    VERIFY = "verify"
    DELIVER = "deliver"


PHASE_ORDER: tuple[ProjectPhase, ...] = tuple(ProjectPhase)


class ApprovalGate(str, Enum):
    IDEA = "idea"
    SPEC = "spec"
    PRODUCT = "product"


# In quale fase si propone il documento di ogni porta.
GATE_PHASE: dict[ApprovalGate, ProjectPhase] = {
    ApprovalGate.IDEA: ProjectPhase.IDEA,
    ApprovalGate.SPEC: ProjectPhase.SPEC,
    ApprovalGate.PRODUCT: ProjectPhase.DELIVER,
}

# Lo stato di arrivo che chiede l'ok di una porta (spec 6bis): senza, la radice resta ferma.
GATE_FOR_TARGET: dict[str, ApprovalGate] = {
    "planned": ApprovalGate.IDEA,
    "approved": ApprovalGate.SPEC,
    "released": ApprovalGate.PRODUCT,
}

# Fase di ogni stato del percorso normativo; gli stati assenti (attese, ritorni, esiti
# terminali fuori dal percorso) tengono la fase precedente. `planned` e' a parte.
_STATUS_PHASE: dict[str, ProjectPhase] = {
    "draft": ProjectPhase.REQUEST,
    "clarified": ProjectPhase.REQUEST,
    "scoped": ProjectPhase.IDEA,
    "risk_assessed": ProjectPhase.IDEA,
    "approved": ProjectPhase.PLAN,
    "queued": ProjectPhase.PLAN,
    "running": ProjectPhase.EXECUTE,
    "self_checked": ProjectPhase.EXECUTE,
    "retry_scheduled": ProjectPhase.EXECUTE,
    "compensating": ProjectPhase.EXECUTE,
    "independent_review": ProjectPhase.VERIFY,
    "integration_review": ProjectPhase.VERIFY,
    "release_candidate": ProjectPhase.DELIVER,
    "human_approval": ProjectPhase.DELIVER,
    "released": ProjectPhase.DELIVER,
    "verified": ProjectPhase.DELIVER,
    "closed": ProjectPhase.DELIVER,
}

_HASH = re.compile(r"sha256:[0-9a-f]{64}")


def phase_for(status: str, previous: ProjectPhase | str) -> ProjectPhase:
    """La fase del progetto quando la radice arriva in `status`, venendo da `previous`."""
    prima = scelta(ProjectPhase, "phase", previous)
    if status == "planned":
        # Dalla richiesta o dall'idea si entra nella spec; da esecuzione in poi (ritorno dopo
        # `rolled_back` o cambio di decisione) si torna al piano.
        if PHASE_ORDER.index(prima) <= PHASE_ORDER.index(ProjectPhase.SPEC):
            return ProjectPhase.SPEC
        return ProjectPhase.PLAN
    return _STATUS_PHASE.get(str(status), prima)


def check_phase_step(old: ProjectPhase | str, new: ProjectPhase | str) -> None:
    """Rifiuta un passaggio che salta una fase; avanti di una, ferma o indietro va bene."""
    prima = scelta(ProjectPhase, "phase", old)
    dopo = scelta(ProjectPhase, "phase", new)
    if PHASE_ORDER.index(dopo) > PHASE_ORDER.index(prima) + 1:
        raise errore(f"la fase {dopo.value!r} salta una fase dopo {prima.value!r}")


def _impronte(nome: str, valori: Any) -> dict[str, str]:
    if valori is None:
        return {}
    if not isinstance(valori, dict):
        raise errore(f"{nome}: serve un oggetto")
    esito: dict[str, str] = {}
    for chiave, valore in valori.items():
        porta = scelta(ApprovalGate, nome, chiave)
        impronta = opzionale(nome, valore)
        if not _HASH.fullmatch(impronta):
            raise errore(f"{nome}: impronta non valida per {porta.value!r}")
        esito[porta.value] = impronta
    return esito


@dataclass(frozen=True)
class ProjectPhaseState(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "project-phase"

    project_id: str
    phase: ProjectPhase = ProjectPhase.REQUEST
    documents: dict = field(default_factory=dict)
    approvals: dict = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "project_id", testo("projectId", self.project_id))
        imposta(self, "phase", scelta(ProjectPhase, "phase", self.phase))
        imposta(self, "documents", _impronte("documents", self.documents))
        imposta(self, "approvals", _impronte("approvals", self.approvals))

    def approved(self, gate: ApprovalGate | str) -> bool:
        """Vero se l'ok della porta e' legato all'impronta del documento attuale."""
        porta = scelta(ApprovalGate, "gate", gate).value
        attuale = self.documents.get(porta, "")
        return bool(attuale) and self.approvals.get(porta) == attuale

    def with_phase(self, phase: ProjectPhase | str) -> "ProjectPhaseState":
        check_phase_step(self.phase, phase)
        return replace(self, phase=scelta(ProjectPhase, "phase", phase))

    def with_document(self, gate: ApprovalGate | str, digest: str) -> "ProjectPhaseState":
        """Un documento nuovo per la porta: si propone solo nella sua fase."""
        porta = scelta(ApprovalGate, "gate", gate)
        if self.phase is not GATE_PHASE[porta]:
            raise errore(
                f"il documento {porta.value!r} si propone nella fase "
                f"{GATE_PHASE[porta].value!r}, non in {self.phase.value!r}"
            )
        return replace(self, documents={**self.documents, porta.value: digest})

    def with_approval(self, gate: ApprovalGate | str, digest: str) -> "ProjectPhaseState":
        """L'ok del capo sull'impronta che ha visto; l'ok della spec apre la fase `plan`."""
        porta = scelta(ApprovalGate, "gate", gate)
        if self.phase is not GATE_PHASE[porta]:
            raise errore(f"l'ok {porta.value!r} non vale nella fase {self.phase.value!r}")
        if not digest or self.documents.get(porta.value) != digest:
            raise errore("ok su una versione vecchia del documento: rifiutato")
        nuovo = replace(self, approvals={**self.approvals, porta.value: digest})
        if porta is ApprovalGate.SPEC:
            nuovo = nuovo.with_phase(ProjectPhase.PLAN)
        return nuovo


register_contract(ProjectPhaseState.CONTRACT_TYPE, str(SCHEMA_VERSION), ProjectPhaseState)
