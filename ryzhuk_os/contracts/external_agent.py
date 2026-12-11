"""Contratto `ExternalAgentRun` (spec plancia e squadra, sezioni 5 e 9; tappa S16a).

Una corsa di un agente esterno a riga di comando (Claude Code, Codex, Gemini CLI, Copilot CLI):
quale CLI, dove gira, con quale accesso, quale contatore di costo la ferma, in quale worktree,
con quale budget, strumento di permesso, esclusioni del worktree e riserva della porta dei costi.

Regole (rifiuto alla costruzione, mai a meta' corsa):
- `subscription` con fornitore `anthropic` solo con Claude Code (termini d'uso dell'abbonamento);
- `api_key` senza contatore (`none`) e' bloccato per ogni CLI (regola del contatore, sez. 5);
- `max-budget-usd` e' un'opzione della sola Claude Code e chiede un budget maggiore di zero;
- Gemini CLI in abbonamento non e' pilotabile finche' manca la fonte (sez. 5);
- `cloud` chiede la riserva della porta dei costi (`guard`).

Il driver (S16b, `external_agent_driver.py`) legge da qui la variabile del segreto da passare alla
CLI (`secret_variable`) e le esclusioni del worktree (`is_excluded`). Il modulo non entra in
`contracts/__init__.py`.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from enum import Enum
from typing import Any, ClassVar

from .campi import Contratto, errore, imposta, numero, opzionale, scelta, testi, testo
from .codec import register_contract

__all__ = [
    "DEFAULT_EXCLUSIONS",
    "SCHEMA_VERSION",
    "SECRET_VARIABLES",
    "AccessMode",
    "CostCounter",
    "ExternalAgentRun",
    "ExternalCli",
    "RunEnvironment",
    "is_excluded",
]

SCHEMA_VERSION = 1


class ExternalCli(str, Enum):
    CLAUDE_CODE = "claude-code"
    CODEX = "codex"
    GEMINI_CLI = "gemini-cli"
    COPILOT_CLI = "copilot-cli"


class RunEnvironment(str, Enum):
    LOCAL = "local"
    CLOUD = "cloud"


class AccessMode(str, Enum):
    SUBSCRIPTION = "subscription"
    API_KEY = "api_key"


class CostCounter(str, Enum):
    MAX_BUDGET_USD = "max-budget-usd"
    CCUSAGE = "ccusage"
    NONE = "none"


# L'unica variabile con un segreto che la CLI riceve in modo `api_key` (nessun'altra chiave passa).
# Copilot CLI: in S16b non verificabile senza rete (nessuna copia locale di `@github/copilot`);
# resta `COPILOT_GITHUB_TOKEN`, il primo nell'ordine noto (poi `GH_TOKEN`, `GITHUB_TOKEN`), da
# riverificare alla prima prova reale della CLI.
SECRET_VARIABLES: dict[ExternalCli, str] = {
    ExternalCli.CLAUDE_CODE: "ANTHROPIC_API_KEY",
    ExternalCli.CODEX: "OPENAI_API_KEY",
    ExternalCli.GEMINI_CLI: "GEMINI_API_KEY",
    ExternalCli.COPILOT_CLI: "COPILOT_GITHUB_TOKEN",
}

# Mai nel worktree di un agente esterno. Un nome senza `/` vale a qualunque profondita'; con `/`
# iniziale solo in cima al worktree. Confronto senza maiuscole (Windows non le distingue).
DEFAULT_EXCLUSIONS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.env",
    ".envrc",
    "/data",
    "/vault",
    ".git",
)


def is_excluded(relative_path: str, exclusions: tuple[str, ...] | list[str]) -> bool:
    """Vero se il percorso relativo (separatori `/` o `\\`) cade in un'esclusione."""
    parti = [p for p in str(relative_path or "").replace("\\", "/").split("/") if p and p != "."]
    if not parti:
        return False
    parti = [p.casefold() for p in parti]
    for voce in exclusions:
        modello = str(voce or "").strip().replace("\\", "/").rstrip("/").casefold()
        if not modello:
            continue
        if modello.startswith("/"):
            if fnmatch.fnmatchcase(parti[0], modello.lstrip("/")):
                return True
        elif any(fnmatch.fnmatchcase(parte, modello) for parte in parti):
            return True
    return False


def _esclusioni(valori: Any) -> tuple[str, ...]:
    extra = testi("exclusions", valori)
    tutte = list(DEFAULT_EXCLUSIONS)
    for voce in extra:
        if voce not in tutte:
            tutte.append(voce)
    return tuple(tutte)


@dataclass(frozen=True)
class ExternalAgentRun(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "external-agent-run"

    run_id: str
    cli: ExternalCli
    access_mode: AccessMode
    provider: str
    worktree: str
    environment: RunEnvironment = RunEnvironment.LOCAL
    cost_counter: CostCounter = CostCounter.NONE
    budget_usd: float = 0
    permission_tool: str = ""
    exclusions: tuple[str, ...] = DEFAULT_EXCLUSIONS
    guard_reservation_id: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        for nome in ("run_id", "worktree"):
            imposta(self, nome, testo(nome, getattr(self, nome)))
        imposta(self, "provider", testo("provider", self.provider).casefold())
        imposta(self, "cli", scelta(ExternalCli, "cli", self.cli))
        imposta(self, "environment", scelta(RunEnvironment, "environment", self.environment))
        imposta(self, "access_mode", scelta(AccessMode, "accessMode", self.access_mode))
        imposta(self, "cost_counter", scelta(CostCounter, "costCounter", self.cost_counter))
        imposta(self, "budget_usd", numero("budgetUsd", self.budget_usd))
        imposta(self, "permission_tool", opzionale("permissionTool", self.permission_tool))
        imposta(
            self,
            "guard_reservation_id",
            opzionale("guardReservationId", self.guard_reservation_id),
        )
        imposta(self, "exclusions", _esclusioni(self.exclusions))
        self._regole()

    def _regole(self) -> None:
        abbonamento = self.access_mode is AccessMode.SUBSCRIPTION
        if abbonamento and self.provider == "anthropic" and self.cli is not ExternalCli.CLAUDE_CODE:
            raise errore("l'abbonamento Anthropic si usa solo con Claude Code")
        if abbonamento and self.cli is ExternalCli.GEMINI_CLI:
            raise errore("Gemini CLI in abbonamento non e' pilotabile: serve una chiave API")
        if self.access_mode is AccessMode.API_KEY and self.cost_counter is CostCounter.NONE:
            raise errore(
                "con la chiave API serve un contatore di costo: senza, l'avvio e' bloccato"
            )
        if self.cost_counter is CostCounter.MAX_BUDGET_USD:
            if self.cli is not ExternalCli.CLAUDE_CODE:
                raise errore("il contatore max-budget-usd esiste solo in Claude Code")
            if self.budget_usd <= 0:
                raise errore("con max-budget-usd serve un budget maggiore di zero")
        if self.environment is RunEnvironment.CLOUD and not self.guard_reservation_id:
            raise errore("l'esecuzione in cloud chiede prima una riserva della porta dei costi")

    def secret_variable(self) -> str:
        """Nome dell'unica variabile con il segreto per la CLI; vuoto in abbonamento."""
        if self.access_mode is AccessMode.SUBSCRIPTION:
            return ""
        return SECRET_VARIABLES[self.cli]


register_contract(ExternalAgentRun.CONTRACT_TYPE, str(SCHEMA_VERSION), ExternalAgentRun)
