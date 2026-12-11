"""`edit.live` da due fonti (S15b): l'hook di NativeEditor e l'osservatore del worktree.

L'osservatore scandisce il worktree ogni 300 ms (solo libreria standard, nessun watcher
del sistema operativo) e confronta firma (mtime, dimensione) e testo con la scansione
precedente. Per ogni file cambiato pubblica un evento `edit.live` con il diff unificato.
`LiveEditFeed` costruisce gli eventi secondo `schemas/contracts/squad-event.schema.json`
(kind `edit.live`, fonti `native` e `watcher`) con un `seq` unico per le due fonti.
"""

# Idea da BloopAI/vibe-kanban/crates/services/src/services/diff_stream.rs (09576b3, Apache-2.0)

from __future__ import annotations

import difflib
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .files import is_sensitive
from .native_edit import DENIED

INTERVAL_SECONDS = 0.3
MAX_TEXT_BYTES = 200_000  # oltre, il testo non si tiene in memoria: diff solo descrittivo
MAX_FILES = 5_000
MAX_DIFF_CHARS = 20_000  # `maxLength` di `diff` nello schema
INTENT_SECONDS = 2.0  # quanto vale l'avviso «sto per scrivere» di NativeEditor
SECRET_DIFF = "(file riservato: diff omesso)\n"

Signature = tuple[int, int]


def _unified(path: str, old: str, new: str) -> str:
    return "".join(
        difflib.unified_diff(old.splitlines(True), new.splitlines(True), fromfile=path, tofile=path)
    )


class LiveEditFeed:
    """Trasforma scritture native e cambi visti dall'osservatore in eventi `edit.live`."""

    def __init__(self, publish: Callable[[dict], object], *, squad_id: str) -> None:
        if not isinstance(squad_id, str) or not squad_id.strip():
            raise ValueError("squadra richiesta")
        self._publish = publish
        self.squad_id = squad_id
        self._seq = 0
        self._lock = threading.Lock()
        self._observer: WorktreeObserver | None = None

    def attach(self, observer: WorktreeObserver) -> None:
        """Le scritture native aggiornano la base dell'osservatore: niente doppioni."""
        self._observer = observer

    def intent(self, path: str) -> None:
        """Hook `NativeEditor(on_intent=...)`: la prossima scrittura su `path` e' nativa."""
        if self._observer is not None:
            self._observer.expect(path)

    def _emit(self, *, path: str, agent_id: str, diff: str, source: str) -> dict:
        with self._lock:
            seq = self._seq
            self._seq += 1
        if is_sensitive(path):
            diff = SECRET_DIFF  # spec progetti 7.4: i segreti non escono dalla macchina
        if len(diff) > MAX_DIFF_CHARS:
            diff = diff[: MAX_DIFF_CHARS - 40] + "\n... diff tagliato per la plancia ...\n"
        event = {
            "event_id": uuid.uuid4().hex,
            "kind": "edit.live",
            "squad_id": self.squad_id,
            "agent_id": agent_id,
            "channel": "common",
            "at": datetime.now(timezone.utc).isoformat(),
            "schema_version": "1.0",
            "path": path,
            "source": source,
            "seq": seq,
            "diff": diff,
        }
        self._publish(event)
        return event

    def native(self, *, path: str, agent_id: str, diff: str) -> None:
        """Hook di `NativeEditor(on_write=...)`."""
        if self._observer is not None:
            self._observer.refresh(path)
        self._emit(path=path, agent_id=agent_id, diff=diff, source="native")

    def watcher(self, *, path: str, diff: str, agent_id: str = "") -> None:
        """Callback di `WorktreeObserver`."""
        self._emit(path=path, agent_id=agent_id, diff=diff, source="watcher")


class WorktreeObserver:
    """Scansione a intervalli del worktree; `tick` e' sicuro da chiamare spesso."""

    def __init__(
        self,
        root: str | Path,
        emit: Callable[..., None],
        *,
        clock: Callable[[], float] = time.monotonic,
        interval: float = INTERVAL_SECONDS,
    ) -> None:
        self.root = Path(root).resolve(strict=True)
        if interval <= 0:
            raise ValueError("intervallo non valido")
        self._emit = emit
        self._clock = clock
        self.interval = interval
        self._last: float | None = None
        self._signatures: dict[str, Signature] = {}
        self._texts: dict[str, str | None] = {}
        self._lock = threading.Lock()
        self._expected: dict[str, float] = {}
        self.scans = 0

    def _skip(self, name: str) -> bool:
        return name in DENIED or name.endswith(".egg-info") or is_sensitive(name)

    def _walk(self) -> dict[str, Signature]:
        found: dict[str, Signature] = {}
        stack = [self.root]
        while stack and len(found) < MAX_FILES:
            folder = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                if self._skip(entry.name) or entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    rel = Path(entry.path).relative_to(self.root).as_posix()
                    found[rel] = (info.st_mtime_ns, info.st_size)
        return found

    def _text(self, rel: str) -> str | None:
        """Il testo del file, o None se binario, troppo grande o illeggibile."""
        try:
            raw = (self.root / rel).read_bytes()
        except OSError:
            return None
        if len(raw) > MAX_TEXT_BYTES or b"\x00" in raw:
            return None
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def expect(self, rel: str) -> None:
        """Una scrittura nativa sta per arrivare: la scansione non la pubblica come `watcher`."""
        with self._lock:
            self._expected[rel] = self._clock() + INTENT_SECONDS

    def refresh(self, rel: str) -> None:
        """Riallinea la base su un file appena scritto da un'altra fonte."""
        path = self.root / rel
        with self._lock:
            self._expected.pop(rel, None)
            try:
                info = path.stat()
            except OSError:
                self._signatures.pop(rel, None)
                self._texts.pop(rel, None)
                return
            self._signatures[rel] = (info.st_mtime_ns, info.st_size)
            self._texts[rel] = self._text(rel)

    def poll(self) -> list[str]:
        """Una scansione: pubblica i cambi e ne restituisce i percorsi (la prima e' la base)."""
        current = self._walk()
        changes: list[tuple[str, str]] = []
        now = self._clock()
        with self._lock:
            self._expected = {k: v for k, v in self._expected.items() if v > now}
            first = self.scans == 0
            self.scans += 1
            for rel in sorted(set(current) | set(self._signatures)):
                if current.get(rel) == self._signatures.get(rel):
                    continue
                old = self._texts.get(rel) if rel in self._signatures else ""
                new = self._text(rel) if rel in current else ""
                if rel in current:
                    self._signatures[rel] = current[rel]
                    self._texts[rel] = new
                else:
                    self._signatures.pop(rel, None)
                    self._texts.pop(rel, None)
                if first or rel in self._expected or (old is None and new is None) or old == new:
                    continue
                if old is None or new is None:
                    diff = f"--- {rel}\n+++ {rel}\n(file binario o troppo grande: diff omesso)\n"
                else:
                    diff = _unified(rel, old, new)
                changes.append((rel, diff))
        for rel, diff in changes:
            self._emit(path=rel, diff=diff)
        return [rel for rel, _diff in changes]

    def tick(self) -> list[str] | None:
        """Scandisce se sono passati `interval` secondi dall'ultima scansione; altrimenti None."""
        now = self._clock()
        if self._last is not None and now - self._last < self.interval - 1e-9:
            return None
        self._last = now
        return self.poll()

    def run(self, stop: threading.Event) -> None:
        """Ciclo per un filo dedicato: scansiona finche' `stop` non e' acceso."""
        while True:
            self.poll()
            if stop.wait(self.interval):
                return
