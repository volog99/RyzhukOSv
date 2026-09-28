"""Contratto dati della RYZHUK Failure Memory (T-018c2, RFC-009 SS3.7).

Copre SOLO la lacuna descritta da RFC-009 SS3.7: lo schema fonte B
(`symptoms, root_cause, solution, prevention, files, tests,
related_memories, status`) applicato alle voci di
`docs/errors-and-fixes/CATALOG.md` del sito, che oggi ha solo Sintomo,
Causa, Fix, Regressione/riferimento. Non sostituisce Code Memory
(RFC-006): resta un pezzo separato, `type: error_fix` quando entra li'.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text, utc_now

STATUSES = ("open", "solved", "recurring", "deprecated")

# Transizioni ammesse (07_RYZHUK_ASSISTANT_SPEC.md SS8: registra -> classifica
# -> cerca cause -> propone -> verifica -> registra la lezione). `open` e'
# sempre raggiungibile da `recurring` (si ripresenta) e viceversa; `deprecated`
# e' capolinea salvo revisione esplicita.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("solved", "deprecated"),
    "solved": ("recurring", "deprecated"),
    "recurring": ("solved", "deprecated"),
    "deprecated": ("open",),
}


@dataclass(frozen=True)
class FailureEntry:
    """Una voce del catalogo errori (`rz.data.failure_entry` 1.0)."""

    id: str
    symptoms: str
    root_cause: str = ""
    solution: str = ""
    prevention: str = ""
    files: tuple[str, ...] = ()
    tests: tuple[str, ...] = ()
    related_memories: tuple[str, ...] = ()
    status: str = "open"
    first_seen: str = ""
    last_seen: str = ""
    occurrences: int = 1

    CONTRACT_TYPE: ClassVar[str] = "failure-entry"
    ID_PATTERN: ClassVar[re.Pattern] = re.compile(r"^ERR-\d{3,}$")

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("symptoms", self.symptoms)
        if not self.ID_PATTERN.match(self.id):
            raise ContractValidationError(f"id fuori formato ERR-0xx: {self.id}")
        if self.status not in STATUSES:
            raise ContractValidationError(
                f"status sconosciuto: {self.status!r} (ammessi: {STATUSES})"
            )
        if self.occurrences < 1:
            raise ContractValidationError("occurrences deve essere almeno 1")
        if not self.first_seen:
            object.__setattr__(self, "first_seen", utc_now())
        if not self.last_seen:
            object.__setattr__(self, "last_seen", self.first_seen)

    def can_transition_to(self, new_status: str) -> bool:
        return new_status in ALLOWED_TRANSITIONS.get(self.status, ())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "symptoms": self.symptoms,
            "rootCause": self.root_cause,
            "solution": self.solution,
            "prevention": self.prevention,
            "files": list(self.files),
            "tests": list(self.tests),
            "relatedMemories": list(self.related_memories),
            "status": self.status,
            "firstSeen": self.first_seen,
            "lastSeen": self.last_seen,
            "occurrences": self.occurrences,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FailureEntry":
        def _list(key: str) -> tuple[str, ...]:
            return tuple(str(v) for v in (data.get(key) or []) if str(v).strip())

        return cls(
            id=str(data.get("id", "")),
            symptoms=str(data.get("symptoms", "")),
            root_cause=str(data.get("rootCause", data.get("root_cause", ""))),
            solution=str(data.get("solution", "")),
            prevention=str(data.get("prevention", "")),
            files=_list("files"),
            tests=_list("tests"),
            related_memories=_list("relatedMemories") or _list("related_memories"),
            status=str(data.get("status", "open")),
            first_seen=str(data.get("firstSeen", data.get("first_seen", ""))),
            last_seen=str(data.get("lastSeen", data.get("last_seen", ""))),
            occurrences=int(data.get("occurrences", 1)),
        )


register_contract(FailureEntry.CONTRACT_TYPE, "1.0", FailureEntry)
