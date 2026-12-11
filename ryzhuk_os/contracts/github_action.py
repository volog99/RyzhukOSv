"""Contratto `GitHubActionRequest` (spec Progetti, sezione 9; tappa PG1).

Una richiesta di scrittura su GitHub (push di un branch o apertura di una PR) che il capo approva
con `gate.check`. L'ok e' legato a `state_hash`, l'impronta di tutti gli altri campi: se cambia
un campo (un commit in piu', un altro branch) l'impronta cambia e la domanda si rifa'.

Regole:
- `state_hash` = `sha256_jcs` (`approval_digest.py`) di tutti gli altri campi; vuoto in ingresso,
  la classe lo calcola; diverso da quello calcolato, la richiesta e' rifiutata;
- niente `force`: nessun campo, `force` in ingresso e' un errore, e il branch non puo' iniziare
  con `+` (refspec di push forzato) ne' con `-` (opzione);
- `push` vuole almeno un commit, `open_pr` un titolo (aggiunte di PG1, non nella tabella).

Il modulo non entra in `contracts/__init__.py`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, fields
from enum import Enum
from typing import Any, ClassVar

from ..approval_digest import sha256_jcs
from .campi import (
    Contratto,
    camel,
    errore,
    imposta,
    opzionale,
    percorso_relativo,
    ramo,
    scelta,
    to_json,
)
from .codec import register_contract

__all__ = ["SCHEMA_VERSION", "GitHubAction", "GitHubActionRequest"]

SCHEMA_VERSION = 1

_REPO = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+")
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_HASH = re.compile(r"sha256:[0-9a-f]{64}")


class GitHubAction(str, Enum):
    PUSH = "push"
    OPEN_PR = "open_pr"


def _elenco(nome: str, valori: Any) -> tuple:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise errore(f"{nome}: serve un elenco")
    return tuple(valori)


def _commit(valore: Any) -> str:
    if not isinstance(valore, str) or not _COMMIT.fullmatch(valore):
        raise errore(f"commits: serve un hash completo (40 o 64 cifre minuscole): {valore!r}")
    return valore


@dataclass(frozen=True)
class GitHubActionRequest(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "github-action-request"

    action: GitHubAction
    repo: str
    branch: str
    commits: tuple = ()
    files: tuple = ()
    title: str = ""
    body: str = ""
    schema_version: int = SCHEMA_VERSION
    state_hash: str = ""

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "action", scelta(GitHubAction, "action", self.action))
        repo = opzionale("repo", self.repo)
        if not _REPO.fullmatch(repo):
            raise errore("repo: serve 'proprietario/nome'")
        imposta(self, "repo", repo)
        branch = ramo("branch", self.branch)
        if not branch:
            raise errore("branch: serve un testo non vuoto")
        imposta(self, "branch", branch)
        imposta(self, "commits", tuple(_commit(c) for c in _elenco("commits", self.commits)))
        imposta(
            self,
            "files",
            tuple(percorso_relativo("files", f) for f in _elenco("files", self.files)),
        )
        imposta(self, "title", opzionale("title", self.title))
        imposta(self, "body", opzionale("body", self.body))
        if self.action is GitHubAction.PUSH and not self.commits:
            raise errore("commits: un push vuole almeno un commit")
        if self.action is GitHubAction.OPEN_PR and not self.title:
            raise errore("title: una PR vuole un titolo")
        attesa = self.fingerprint()
        data = opzionale("stateHash", self.state_hash)
        if data and not _HASH.fullmatch(data):
            raise errore("stateHash: serve 'sha256:' e 64 cifre esadecimali")
        if data and data != attesa:
            raise errore("stateHash: l'impronta non corrisponde ai campi, la richiesta e' cambiata")
        imposta(self, "state_hash", attesa)

    def fingerprint(self) -> str:
        """Impronta JCS di tutti i campi tranne `state_hash`."""
        return sha256_jcs(
            {
                camel(campo.name): to_json(getattr(self, campo.name))
                for campo in fields(self)
                if campo.name != "state_hash"
            }
        )

    @classmethod
    def from_dict(cls, data: Any) -> "GitHubActionRequest":
        if isinstance(data, dict) and "force" in data:
            raise errore("force: il push forzato non e' ammesso")
        return super().from_dict(data)


register_contract(GitHubActionRequest.CONTRACT_TYPE, str(SCHEMA_VERSION), GitHubActionRequest)
