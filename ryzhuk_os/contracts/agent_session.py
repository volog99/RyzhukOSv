"""Contratto `AgentSession` (spec ambienti e sessioni, sezione 3).

Una sessione di un agente (interno o CLI esterna) dentro un ambiente. Il costo e' cumulativo e
sempre in euro. La tabella degli stati e' qui; il controllo dei passaggi e' `check_transition`
di `contracts/environment.py`. Il modulo non entra in `contracts/__init__.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar

from .campi import (
    Contratto,
    errore,
    imposta,
    intero,
    numero,
    opzionale,
    scelta,
    testo,
)
from .codec import register_contract

SCHEMA_VERSION = 1


class AgentKind(str, Enum):
    INTERNAL = "internal"
    CLAUDE_CODE = "claude-code"
    CODEX = "codex"
    CLINE = "cline"
    GOOSE = "goose"
    OPENHANDS = "openhands"


class Transport(str, Enum):
    INTERNAL = "internal"
    ACP = "acp"
    PTY = "pty"


class PauseMode(str, Enum):
    NONE = ""
    TURN = "turn"
    FREEZE = "freeze"


class CostSource(str, Enum):
    REPORTED = "reported"
    ESTIMATED = "estimated"


class SessionState(str, Enum):
    QUEUED = "queued"
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    FROZEN = "frozen"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    RESUMABLE = "resumable"
    CLOSED = "closed"
    # R8: quota del provider esaurita; il valore resta in italiano come nella spec
    QUOTA_EXHAUSTED = "quota_esaurita"


S = SessionState
SESSION_TRANSITIONS: dict[SessionState, frozenset[SessionState]] = {
    S.QUEUED: frozenset({S.STARTING, S.CLOSED}),
    S.STARTING: frozenset({S.RUNNING, S.FAILED, S.QUOTA_EXHAUSTED}),
    S.RUNNING: frozenset({S.PAUSED, S.FROZEN, S.STOPPING, S.FAILED, S.QUOTA_EXHAUSTED}),
    S.PAUSED: frozenset({S.RUNNING, S.STOPPING, S.QUEUED}),
    # con la coppia di ripiego si chiude (closed, o stopping se il processo e' vivo);
    # senza ripiego attende il rinnovo della quota e torna in coda (spec sezione 3, R8)
    S.QUOTA_EXHAUSTED: frozenset({S.QUEUED, S.CLOSED, S.STOPPING}),
    S.FROZEN: frozenset({S.RUNNING, S.STOPPING}),
    S.STOPPING: frozenset({S.STOPPED}),
    S.STOPPED: frozenset({S.RESUMABLE, S.CLOSED}),
    S.FAILED: frozenset({S.RESUMABLE, S.CLOSED}),
    S.RESUMABLE: frozenset({S.QUEUED}),
    S.CLOSED: frozenset(),
}
del S


@dataclass(frozen=True)
class SessionCost(Contratto):
    """Costo cumulativo della sessione, in euro."""

    tokens_in: int = 0
    tokens_out: int = 0
    eur: float = 0
    source: CostSource = CostSource.ESTIMATED

    def __post_init__(self) -> None:
        imposta(self, "tokens_in", intero("tokensIn", self.tokens_in, 0))
        imposta(self, "tokens_out", intero("tokensOut", self.tokens_out, 0))
        imposta(self, "eur", numero("eur", self.eur))
        imposta(self, "source", scelta(CostSource, "source", self.source))


@dataclass(frozen=True)
class AgentSession(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "agent-session"

    session_id: str
    env_id: str
    agent_kind: AgentKind
    agent_id: str
    transport: Transport = Transport.INTERNAL
    native_session_id: str = ""
    terminal_id: str = ""
    state: SessionState = SessionState.QUEUED
    pause_mode: PauseMode = PauseMode.NONE
    priority: int = 0
    foreground: bool = False
    started_at: str = ""
    last_event_at: str = ""
    cost: SessionCost = field(default_factory=SessionCost)
    budget_eur: float = 0
    budget_turns: int = 0
    budget_minutes: int = 0
    stop_reason: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        for nome in ("session_id", "env_id", "agent_id"):
            imposta(self, nome, testo(nome, getattr(self, nome)))
        for nome in (
            "native_session_id",
            "terminal_id",
            "started_at",
            "last_event_at",
            "stop_reason",
        ):
            imposta(self, nome, opzionale(nome, getattr(self, nome)))
        imposta(self, "agent_kind", scelta(AgentKind, "agentKind", self.agent_kind))
        imposta(self, "transport", scelta(Transport, "transport", self.transport))
        imposta(self, "state", scelta(SessionState, "state", self.state))
        pause_mode = "" if self.pause_mode is None else self.pause_mode
        imposta(self, "pause_mode", scelta(PauseMode, "pauseMode", pause_mode))
        imposta(self, "priority", intero("priority", self.priority, 0))
        if not isinstance(self.foreground, bool):
            raise errore("foreground: serve vero o falso")
        cost = self.cost
        if cost is None:
            cost = SessionCost()
        elif isinstance(cost, dict):
            cost = SessionCost.from_dict(cost)
        if not isinstance(cost, SessionCost):
            raise errore("cost: serve un oggetto")
        imposta(self, "cost", cost)
        imposta(self, "budget_eur", numero("budgetEur", self.budget_eur))
        imposta(self, "budget_turns", intero("budgetTurns", self.budget_turns, 0))
        imposta(self, "budget_minutes", intero("budgetMinutes", self.budget_minutes, 0))
        self._coerenza()

    def _coerenza(self) -> None:
        interno_kind = self.agent_kind is AgentKind.INTERNAL
        interno_transport = self.transport is Transport.INTERNAL
        if interno_kind != interno_transport:
            raise errore("transport: l'agente interno usa solo il trasporto interno, e viceversa")
        if self.state is SessionState.PAUSED and self.pause_mode is not PauseMode.TURN:
            raise errore("pauseMode: una sessione in pausa ha la pausa al turno")
        if self.state is SessionState.FROZEN and self.pause_mode is not PauseMode.FREEZE:
            raise errore("pauseMode: una sessione congelata ha la pausa a congelamento")


register_contract(AgentSession.CONTRACT_TYPE, str(SCHEMA_VERSION), AgentSession)
