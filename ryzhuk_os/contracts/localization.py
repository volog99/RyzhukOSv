"""Contratti `LocalizationCandidate` e `LocalizationResult` (spec Progetti, sezione 9; tappa PG1).

«Dove tocco?»: per una richiesta, i file (e le righe) del progetto da cambiare.

Regole:
- percorso relativo alla cartella del progetto, senza `..`;
- `line_start <= line_end`; entrambi a 0 vuol dire «file intero» (la mappa del livello 0 puo'
  indicare un file senza righe);
- al massimo 10 candidati;
- `cost_usd` (la valuta del Governor, `cost_governor.py`; l'interfaccia converte) e' assente al
  livello 0, che e' gratis; sul filo la chiave manca.

Il modulo non entra in `contracts/__init__.py`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, ClassVar, Optional

from .campi import (
    Contratto,
    errore,
    imposta,
    intero,
    numero,
    opzionale,
    percorso_relativo,
    scelta,
    testi,
    testo,
)
from .codec import register_contract

__all__ = [
    "MAX_CANDIDATES",
    "SCHEMA_VERSION",
    "CandidateSource",
    "LocalizationCandidate",
    "LocalizationResult",
]

SCHEMA_VERSION = 1
MAX_CANDIDATES = 10
MAX_LEVEL = 3

_HASH = re.compile(r"sha256:[0-9a-f]{64}")


class CandidateSource(str, Enum):
    MAP = "map"
    AGENT = "agent"
    BOTH = "both"


@dataclass(frozen=True)
class LocalizationCandidate(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "localization-candidate"

    path: str
    confidence: float
    symbols: tuple = ()
    line_start: int = 0
    line_end: int = 0
    reason: str = ""
    source: CandidateSource = CandidateSource.MAP
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "path", percorso_relativo("path", self.path))
        imposta(self, "symbols", testi("symbols", self.symbols))
        inizio = intero("lineStart", self.line_start, 0)
        fine = intero("lineEnd", self.line_end, 0)
        if (inizio == 0) != (fine == 0) or inizio > fine:
            raise errore("righe: serve lineStart <= lineEnd (entrambe 0 per il file intero)")
        imposta(self, "line_start", inizio)
        imposta(self, "line_end", fine)
        imposta(self, "reason", opzionale("reason", self.reason))
        fiducia = numero("confidence", self.confidence)
        if fiducia > 1:
            raise errore("confidence: serve un valore tra 0 e 1")
        imposta(self, "confidence", fiducia)
        imposta(self, "source", scelta(CandidateSource, "source", self.source))


def _candidati(valori: Any) -> tuple[LocalizationCandidate, ...]:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise errore("candidates: serve un elenco")
    if len(valori) > MAX_CANDIDATES:
        raise errore(f"candidates: al massimo {MAX_CANDIDATES}")
    return tuple(
        v if isinstance(v, LocalizationCandidate) else LocalizationCandidate.from_dict(v)
        for v in valori
    )


@dataclass(frozen=True)
class LocalizationResult(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "localization-result"

    project_id: str
    request_hash: str
    level: int
    candidates: tuple = ()
    unknowns: tuple = ()
    cost_usd: Optional[float] = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "project_id", testo("projectId", self.project_id))
        impronta = opzionale("requestHash", self.request_hash)
        if not _HASH.fullmatch(impronta):
            raise errore("requestHash: serve 'sha256:' e 64 cifre esadecimali")
        imposta(self, "request_hash", impronta)
        imposta(self, "level", intero("level", self.level, 0, MAX_LEVEL))
        imposta(self, "candidates", _candidati(self.candidates))
        imposta(self, "unknowns", testi("unknowns", self.unknowns))
        if self.cost_usd is not None:
            imposta(self, "cost_usd", numero("costUsd", self.cost_usd))
            if self.level == 0:
                raise errore("costUsd: il livello 0 e' gratis, il costo non c'e'")

    def to_dict(self) -> dict:
        dati = super().to_dict()
        if self.cost_usd is None:
            dati.pop("costUsd")
        return dati


register_contract(LocalizationCandidate.CONTRACT_TYPE, str(SCHEMA_VERSION), LocalizationCandidate)
register_contract(LocalizationResult.CONTRACT_TYPE, str(SCHEMA_VERSION), LocalizationResult)
