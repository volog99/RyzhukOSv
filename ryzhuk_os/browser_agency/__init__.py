"""Runtime browser isolato; adapter reali restano capability opzionali."""

from __future__ import annotations

from dataclasses import dataclass, field

from ryzhuk_os.contracts.common import ContractValidationError


@dataclass
class BrowserSession:
    id: str
    engine: str
    cookies: dict[str, str] = field(default_factory=dict)
    paused: bool = False

    def __post_init__(self) -> None:
        if self.engine not in {"chromium", "firefox", "webkit"}:
            raise ContractValidationError("unsupported browser engine")


class BrowserRuntime:
    def __init__(self) -> None:
        self._sessions: dict[str, BrowserSession] = {}

    def create(self, session_id: str, engine: str = "chromium") -> BrowserSession:
        if session_id in self._sessions:
            raise ContractValidationError("duplicate browser session")
        session = BrowserSession(session_id, engine)
        self._sessions[session_id] = session
        return session

    def sessions(self) -> tuple[BrowserSession, ...]:
        return tuple(self._sessions.values())
