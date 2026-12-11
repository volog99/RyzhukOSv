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
import stat
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .files import is_sensitive
from .native_edit import refused_part

INTERVAL_SECONDS = 0.3
MAX_TEXT_BYTES = 200_000  # oltre, il testo non si tiene in memoria: diff solo descrittivo
MAX_FILES = 5_000
MAX_KEPT_BYTES = 20_000_000  # testi tenuti in memoria in tutto; oltre, diff solo descrittivo
MAX_DIFF_CHARS = 20_000  # `maxLength` di `diff` nello schema
INTENT_SECONDS = 2.0  # quanto vale l'avviso «sto per scrivere» di NativeEditor
SECRET_DIFF = "(file riservato: diff omesso)\n"

Signature = tuple[int, int]
# Solo collegamenti simbolici e giunzioni: gli altri reparse point (file OneDrive su
# richiesta, deduplica) sono file veri e restano visibili.
_LINK_TAGS = frozenset(
    {
        getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C),
        getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003),
    }
)


# File OneDrive (o altro cloud) non scaricato: leggerlo lo scaricherebbe. Si firma, non si legge.
# Il tag di reparse cloud da solo non basta: un file gia' scaricato lo tiene.
_OFFLINE_ATTRIBUTES = 0x400000 | 0x40000 | 0x1000  # RECALL_ON_DATA_ACCESS, RECALL_ON_OPEN, OFFLINE
OFFLINE_DIFF = "(file non scaricato dal cloud: diff omesso)\n"


def _offline(info) -> bool:
    """Il file sta solo online (attributi di Windows; altrove sempre False)."""
    return bool(getattr(info, "st_file_attributes", 0) & _OFFLINE_ATTRIBUTES)


def _entries(folder: Path) -> list:
    return list(os.scandir(folder))


def _is_link(entry) -> bool:
    """Link simbolico o giunzione NTFS, anche dove 3.10/3.11 non li vedono link."""
    if entry.is_symlink() or getattr(entry, "is_junction", lambda: False)():
        return True
    try:
        tag = getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)
    except OSError:
        return True
    return tag in _LINK_TAGS


def _inside(root: Path, path: str) -> bool:
    try:
        real = os.path.realpath(path)
        return os.path.commonpath([real, str(root)]) == str(root)
    except ValueError:  # un altro disco su Windows
        return False


def _posix(rel: str) -> str:
    return str(rel).replace("\\", "/")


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
        path = _posix(path)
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
        self._offline: set[str] = set()  # solo online all'ultima scansione: testo mai letto
        self._lock = threading.Lock()
        self._expected: dict[str, float] = {}
        self._kept = 0  # byte dei testi tenuti in memoria
        self.scans = 0
        self.partial = False  # l'ultima scansione si e' fermata a MAX_FILES

    def _skip(self, name: str) -> bool:
        return refused_part(name) or is_sensitive(name)

    def _walk(self) -> tuple[dict[str, Signature], bool, set[str]]:
        """I file del worktree, se la scansione e' parziale (MAX_FILES) e i file solo online."""
        found: dict[str, Signature] = {}
        offline: set[str] = set()
        stack = [self.root]
        while stack:
            folder = stack.pop()
            try:
                entries = _entries(folder)
            except OSError:
                continue
            for entry in entries:
                if len(found) >= MAX_FILES:
                    return found, True, offline
                if self._skip(entry.name) or _is_link(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if _inside(self.root, entry.path):
                        stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    rel = Path(entry.path).relative_to(self.root).as_posix()
                    found[rel] = (info.st_mtime_ns, info.st_size)
                    if _offline(info):
                        offline.add(rel)
        return found, False, offline

    def _text(self, rel: str) -> str | None:
        """Il testo del file, o None se binario, troppo grande o illeggibile."""
        try:
            with open(self.root / rel, "rb") as handle:
                raw = handle.read(MAX_TEXT_BYTES + 1)
        except OSError:
            return None
        if len(raw) > MAX_TEXT_BYTES or b"\x00" in raw:
            return None
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def _keep(self, rel: str, text: str | None) -> None:
        """Tiene il testo come base del prossimo diff, entro MAX_KEPT_BYTES (sotto _lock)."""
        self._forget(rel)
        if text is not None and self._kept + len(text) > MAX_KEPT_BYTES:
            text = None
        self._texts[rel] = text
        self._kept += len(text or "")

    def _forget(self, rel: str) -> None:
        self._kept -= len(self._texts.pop(rel, None) or "")

    def expect(self, rel: str) -> None:
        """Una scrittura nativa sta per arrivare: la scansione non la pubblica come `watcher`."""
        with self._lock:
            self._expected[_posix(rel)] = self._clock() + INTENT_SECONDS

    def refresh(self, rel: str) -> None:
        """Riallinea la base su un file appena scritto da un'altra fonte."""
        rel = _posix(rel)
        try:
            info = (self.root / rel).stat()
        except OSError:
            info = None
        offline = info is not None and _offline(info)
        text = self._text(rel) if info is not None and not offline else None
        with self._lock:
            self._expected.pop(rel, None)
            if offline:
                self._offline.add(rel)
            else:
                self._offline.discard(rel)
            if info is None:
                self._signatures.pop(rel, None)
                self._forget(rel)
                return
            self._signatures[rel] = (info.st_mtime_ns, info.st_size)
            self._keep(rel, text)

    def poll(self) -> list[str]:
        """Una scansione: pubblica i cambi e ne restituisce i percorsi (la prima e' la base)."""
        current, partial, offline = self._walk()
        now = self._clock()
        with self._lock:
            self._expected = {k: v for k, v in self._expected.items() if v > now}
            first = self.scans == 0
            self.scans += 1
            self.partial = partial
            # scansione parziale: un file non visto non e' per forza cancellato
            seen = {
                rel: self._signatures.get(rel)
                for rel in sorted(set(current) | set(self._signatures))
                if current.get(rel) != self._signatures.get(rel) and (rel in current or not partial)
            }
            olds = {rel: self._texts.get(rel) if sig else "" for rel, sig in seen.items()}
            # scaricati senza cambiare firma: la base si legge ora, senza evento
            hydrated = {
                rel: current[rel]
                for rel in self._offline
                if rel in current and rel not in offline and rel not in seen
            }
            was_offline = self._offline
            # parziale: un file non visto resta com'era (anche solo online)
            kept = {rel for rel in was_offline if rel not in current} if partial else set()
            self._offline = set(offline) | kept
        bases = {rel: self._text(rel) for rel in hydrated}  # fuori dal lock
        news = {  # fuori dal lock; i file solo online non si leggono
            rel: (None if rel in offline else self._text(rel)) if rel in current else ""
            for rel in seen
        }
        changes: list[tuple[str, str]] = []
        with self._lock:
            for rel, signed in hydrated.items():
                if self._signatures.get(rel) == signed:
                    self._keep(rel, bases[rel])
            for rel, sig in seen.items():
                if self._signatures.get(rel) != sig:
                    continue  # nel frattempo l'ha riallineato `refresh`
                old, new = olds[rel], news[rel]
                if rel in current:
                    self._signatures[rel] = current[rel]
                    self._keep(rel, new)
                else:
                    self._signatures.pop(rel, None)
                    self._forget(rel)
                if first or (partial and sig is None) or rel in self._expected:
                    continue  # parziale: un file mai visto entra nella base senza evento
                if rel in offline or (old is None and rel in was_offline):
                    diff = f"--- {rel}\n+++ {rel}\n{OFFLINE_DIFF}"
                elif (old is None and new is None) or old == new:
                    continue
                elif old is None or new is None:
                    diff = f"--- {rel}\n+++ {rel}\n(file binario o troppo grande: diff omesso)\n"
                else:
                    diff = _unified(rel, old, new)
                changes.append((rel, diff))
        for rel, diff in changes:
            try:
                self._emit(path=rel, diff=diff)
            except Exception:  # noqa: BLE001 - un publish rotto non ferma gli altri cambi
                pass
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
            try:
                self.poll()
            except Exception:  # noqa: BLE001 - il filo dell'osservatore non muore
                pass
            if stop.wait(self.interval):
                return
