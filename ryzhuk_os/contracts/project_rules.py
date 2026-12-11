"""Contratti `ProjectRulesChoice` e `RuleSource` (spec Progetti, sezione 9; tappa PG1).

La scelta del capo sulle regole d'autore di un progetto altrui (`AGENTS.md`, `CLAUDE.md`, ...):
seguirle, ignorarle o tenerne solo una parte.

Regole:
- la somma dei byte delle fonti non supera 32 KiB (tetto di Codex per `AGENTS.md`); lo schema
  JSON controlla solo il tetto di ogni fonte, la somma la controlla la classe;
- i percorsi delle fonti sono relativi alla cartella del progetto, senza `..`;
- `kept_items` (le regole tenute) esistono solo con il modo `partial`.

`RuleSource` e' annidato e non e' registrato. Il modulo non entra in `contracts/__init__.py`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, ClassVar

from .campi import (
    Contratto,
    errore,
    imposta,
    intero,
    opzionale,
    percorso_relativo,
    scelta,
    testi,
)
from .codec import register_contract

__all__ = [
    "MAX_RULES_BYTES",
    "SCHEMA_VERSION",
    "ProjectRulesChoice",
    "RuleMode",
    "RuleSource",
    "RuleStatus",
]

SCHEMA_VERSION = 1
MAX_RULES_BYTES = 32 * 1024

_SHA256 = re.compile(r"[0-9a-f]{64}")


class RuleMode(str, Enum):
    FOLLOW = "follow"
    IGNORE = "ignore"
    PARTIAL = "partial"


class RuleStatus(str, Enum):
    VALID = "valid"
    TO_REVIEW = "to_review"


@dataclass(frozen=True)
class RuleSource(Contratto):
    """Un file di regole letto: percorso relativo, impronta del contenuto e dimensione."""

    path: str
    sha256: str
    bytes: int

    def __post_init__(self) -> None:
        imposta(self, "path", percorso_relativo("sources.path", self.path))
        impronta = opzionale("sources.sha256", self.sha256)
        if not _SHA256.fullmatch(impronta):
            raise errore("sources.sha256: servono 64 cifre esadecimali minuscole")
        imposta(self, "sha256", impronta)
        imposta(self, "bytes", intero("sources.bytes", self.bytes, 0, MAX_RULES_BYTES))


def _fonti(valori: Any) -> tuple[RuleSource, ...]:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise errore("sources: serve un elenco")
    return tuple(v if isinstance(v, RuleSource) else RuleSource.from_dict(v) for v in valori)


@dataclass(frozen=True)
class ProjectRulesChoice(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "project-rules-choice"

    mode: RuleMode
    sources: tuple = ()
    kept_items: tuple = ()
    decided_at: str = ""
    status: RuleStatus = RuleStatus.VALID
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "mode", scelta(RuleMode, "mode", self.mode))
        imposta(self, "sources", _fonti(self.sources))
        imposta(self, "kept_items", testi("keptItems", self.kept_items))
        imposta(self, "decided_at", opzionale("decidedAt", self.decided_at))
        imposta(self, "status", scelta(RuleStatus, "status", self.status))
        if sum(fonte.bytes for fonte in self.sources) > MAX_RULES_BYTES:
            raise errore("sources: la somma dei byte supera 32 KiB")
        if self.kept_items and self.mode is not RuleMode.PARTIAL:
            raise errore("keptItems: le regole tenute valgono solo con il modo 'partial'")


register_contract(ProjectRulesChoice.CONTRACT_TYPE, str(SCHEMA_VERSION), ProjectRulesChoice)
