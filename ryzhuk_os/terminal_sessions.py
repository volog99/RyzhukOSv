"""Sessioni terminale persistenti (Task 2).

Un `TerminalSessionManager` mantiene processi vivi al di là delle riconnessioni
del pannello: cambiare pagina non uccide la shell. Ogni sessione ha un profilo
(PowerShell, CMD, Bash/WSL, SSH), un transcript limitato e redatto, un cursore
di riconnessione, un exit code e un flag di cancellazione.

Riutilizza il backend di `ryzhuk_os.terminal` (ConPTY/PTY/pipe) e la redazione di
`ryzhuk_os.guardrails.redact`: nessun nuovo motore di policy o di segreti.
"""

from __future__ import annotations

import threading
import uuid

from . import guardrails, terminal

# Profili -> argv del processo. `ssh` richiede una destinazione nell'argv;
# il chiamante la passa come lista già pronta quando necessario.
_PROFILES: dict[str, list[str]] = {
    "cmd": ["cmd.exe"],
    "powershell": ["powershell.exe", "-NoLogo", "-NoExit"],
    "pwsh": ["pwsh.exe", "-NoLogo", "-NoExit"],
    "bash": ["bash", "-l"],
    "wsl": ["wsl.exe"],
    "ssh": ["ssh"],
}

MAX_TRANSCRIPT_DEFAULT = 200_000  # byte, oltre si tronca dall'inizio


def profile_argv(profile: str) -> list[str]:
    """Gli argv della shell per un profilo; default alla shell di sistema."""
    lowered = (profile or "").strip().lower()
    if lowered in _PROFILES:
        return list(_PROFILES[lowered])
    return list(terminal.default_shell())


def redact_transcript(text: str) -> str:
    """Il transcript non deve conservare segreti in chiaro."""
    return guardrails.redact(text)


class TerminalSession:
    """Uno shell persistente avvolto attorno a `terminal.Terminal`.

    Il transcript è limitato e redatto; il cursore di riconnessione dice al
    pannello da che byte ripartire senza riprodurre tutto l'output.
    """

    def __init__(
        self, profile: str, *, cwd: str = "", max_transcript: int = MAX_TRANSCRIPT_DEFAULT
    ):
        self.profile = profile
        self.cwd = cwd
        self.max_transcript = max(1, max_transcript)
        self.transcript = ""
        self.exit_code: int | None = None
        self.cancelled = False
        self._lock = threading.Lock()
        self._term: terminal.Terminal | None = None

    def start(self, cols: int = 80, rows: int = 24) -> None:
        if self._term is not None:
            return
        self._term = terminal.Terminal(
            command=profile_argv(self.profile),
            cwd=self.cwd or None,
            cols=cols,
            rows=rows,
        )

    @property
    def alive(self) -> bool:
        return self._term is not None and self._term.alive()

    @property
    def reconnect_cursor(self) -> int:
        """Byte di transcript già visti dal client: riprende da qui."""
        with self._lock:
            return len(self.transcript)

    def _append(self, data: bytes) -> None:
        with self._lock:
            self.transcript += redact_transcript(data.decode("utf-8", "replace"))
            if len(self.transcript) > self.max_transcript:
                self.transcript = self.transcript[-self.max_transcript :]

    def write(self, data: bytes) -> None:
        if self._term is not None and not self.cancelled:
            self._term.write(data)

    def read(self) -> bytes:
        """I byte nuovi dall'ultima lettura, già registrati nel transcript."""
        if self._term is None:
            return b""
        chunk = self._term.read_available()
        if chunk:
            self._append(chunk)
        if not self.alive and self.exit_code is None and not self.cancelled:
            self.exit_code = 0
        return chunk

    def resize(self, cols: int, rows: int) -> None:
        if self._term is not None:
            self._term.resize(cols, rows)

    def run(self, command: str, timeout: float = 20.0) -> dict:
        """Un comando con output, usato anche per rilevare l'exit code."""
        self.start()
        assert self._term is not None
        result = self._term.run(command, timeout=timeout)
        self._append(result["output"].encode("utf-8", "replace"))
        if result.get("code") is not None:
            self.exit_code = int(result["code"])
        if not self._term.alive() and self.exit_code is None:
            self.exit_code = 0
        return result

    def cancel(self) -> None:
        """Chiede l'arresto: chiude il processo e segna la cancellazione."""
        self.cancelled = True
        if self._term is not None:
            self._term.close()

    def close(self) -> None:
        self.cancel()


class TerminalSessionManager:
    """Il registro delle sessioni: crea, ritrova, elenca e chiude."""

    def __init__(self, max_transcript: int = MAX_TRANSCRIPT_DEFAULT):
        self.max_transcript = max_transcript
        self._sessions: dict[str, TerminalSession] = {}
        self._lock = threading.Lock()

    def create(self, profile: str, *, cwd: str = "", cols: int = 80, rows: int = 24) -> str:
        session = TerminalSession(profile, cwd=cwd, max_transcript=self.max_transcript)
        session.start(cols=cols, rows=rows)
        session_id = uuid.uuid4().hex
        with self._lock:
            self._sessions[session_id] = session
        return session_id

    def get(self, session_id: str) -> TerminalSession | None:
        with self._lock:
            return self._sessions.get(session_id)

    def list_sessions(self) -> list[dict]:
        with self._lock:
            return [
                {
                    "id": session_id,
                    "profile": session.profile,
                    "alive": session.alive,
                    "exitCode": session.exit_code,
                    "cursor": session.reconnect_cursor,
                    "cancelled": session.cancelled,
                }
                for session_id, session in self._sessions.items()
            ]

    def close(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is not None:
            session.close()
