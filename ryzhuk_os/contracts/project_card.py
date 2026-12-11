"""Contratti `ProjectCard` e `ProjectRecipe` (spec Progetti, sezione 9; tappa PG1).

La scheda di un progetto dell'area «Progetti»: da dove viene, dove sta, su quale branch si
lavora, lo stato della mappa, le ricette di avvio e test e la scelta sulle regole d'autore.

Regole:
- `remote_url` vuoto o solo `https://github.com/<proprietario>/<nome>` (niente credenziali
  nell'indirizzo, niente altri host o schemi);
- `work_branch` diverso da `default_branch` (quando ci sono entrambi): non si lavora sul branch
  principale di un progetto;
- `argv` di una ricetta e' una lista di stringhe, mai una stringa per la shell.

`ProjectRecipe` e' annidato e non e' registrato. Il modulo non entra in `contracts/__init__.py`.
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
    opzionale,
    percorso_relativo,
    ramo,
    scelta,
    testo,
)
from .codec import register_contract
from .project_rules import ProjectRulesChoice

__all__ = [
    "SCHEMA_VERSION",
    "MapStatus",
    "ProjectCard",
    "ProjectOrigin",
    "ProjectRecipe",
    "RecipeConfidence",
    "RecipeKind",
]

SCHEMA_VERSION = 1

_GITHUB = re.compile(r"https://github\.com/[A-Za-z0-9-]+/(?!\.\.?(?:\.git)?$)[A-Za-z0-9._-]+")


class ProjectOrigin(str, Enum):
    LOCAL = "local"
    GITHUB = "github"


class MapStatus(str, Enum):
    NONE = "none"
    PARTIAL = "partial"
    READY = "ready"
    STALE = "stale"


class RecipeKind(str, Enum):
    START = "start"
    TEST = "test"


class RecipeConfidence(str, Enum):
    HIGH = "alta"
    MEDIUM = "media"
    LOW = "bassa"


def _argv(valori: Any) -> tuple[str, ...]:
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise errore("argv: serve una lista di stringhe, mai una stringa per la shell")
    if not valori or any(not isinstance(v, str) or not v for v in valori):
        raise errore("argv: serve almeno un elemento e ogni elemento e' un testo non vuoto")
    return tuple(valori)


@dataclass(frozen=True)
class ProjectRecipe(Contratto):
    """Come si avvia o si provano i test, con il file e la riga da cui viene."""

    kind: RecipeKind
    argv: tuple
    source_file: str
    source_line: int
    confidence: RecipeConfidence

    def __post_init__(self) -> None:
        imposta(self, "kind", scelta(RecipeKind, "recipes.kind", self.kind))
        imposta(self, "argv", _argv(self.argv))
        imposta(self, "source_file", percorso_relativo("recipes.sourceFile", self.source_file))
        imposta(self, "source_line", intero("recipes.sourceLine", self.source_line, 1))
        imposta(self, "confidence", scelta(RecipeConfidence, "recipes.confidence", self.confidence))


def _ricette(valori: Any) -> tuple[ProjectRecipe, ...]:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise errore("recipes: serve un elenco")
    return tuple(v if isinstance(v, ProjectRecipe) else ProjectRecipe.from_dict(v) for v in valori)


@dataclass(frozen=True)
class ProjectCard(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "project-card"

    project_id: str
    name: str
    origin: ProjectOrigin
    root: str
    remote_url: str = ""
    work_branch: str = ""
    last_used_at: str = ""
    default_branch: str = ""
    deep_summary: str = ""
    archived: bool = False
    map_status: MapStatus = MapStatus.NONE
    recipes: tuple = ()
    rules_choice: Optional[ProjectRulesChoice] = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "project_id", testo("projectId", self.project_id))
        imposta(self, "name", testo("name", self.name))
        imposta(self, "origin", scelta(ProjectOrigin, "origin", self.origin))
        imposta(self, "root", testo("root", self.root))
        url = opzionale("remoteUrl", self.remote_url)
        if url and not _GITHUB.fullmatch(url):
            raise errore("remoteUrl: solo 'https://github.com/<proprietario>/<nome>'")
        imposta(self, "remote_url", url)
        imposta(self, "work_branch", ramo("workBranch", self.work_branch))
        imposta(self, "default_branch", ramo("defaultBranch", self.default_branch))
        if self.work_branch and self.work_branch == self.default_branch:
            raise errore("workBranch: deve essere diverso dal branch di default")
        imposta(self, "last_used_at", opzionale("lastUsedAt", self.last_used_at))
        imposta(self, "deep_summary", opzionale("deepSummary", self.deep_summary))
        if not isinstance(self.archived, bool):
            raise errore("archived: serve vero o falso")
        imposta(self, "map_status", scelta(MapStatus, "mapStatus", self.map_status))
        imposta(self, "recipes", _ricette(self.recipes))
        if self.rules_choice is not None and not isinstance(self.rules_choice, ProjectRulesChoice):
            imposta(self, "rules_choice", ProjectRulesChoice.from_dict(self.rules_choice))


register_contract(ProjectCard.CONTRACT_TYPE, str(SCHEMA_VERSION), ProjectCard)
