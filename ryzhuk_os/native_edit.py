"""Editor transazionale nativo: compare-and-swap, backup e ripristino.

Implementazione indipendente (solo libreria standard Python).
Non esegue comandi, non concede permessi e non invoca motori AI esterni.
Il chiamante DEVE fornire un controllo di autorizzazione per ogni apply/rollback.
"""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Callable, Iterator

from .files import is_sensitive

MAX_BYTES = 2_000_000
STATE_DIR = ".ryzhuk-native-edits"
DENIED = frozenset({".git", "data", ".venv", "venv", "__pycache__", "node_modules", STATE_DIR})
LEASE_FILE = "leases.json"
LEASE_MAX_SECONDS = 3600.0

# Risolve link e nomi corti 8.3 di Windows (`GIT~1` -> `.git`); i test la sostituiscono.
_realpath = os.path.realpath


def refused_part(part: str) -> bool:
    """Parte di percorso vietata o non canonica: controllo unico per editor, proposte e osservatore.

    Vuota, `.`/`..`, con punto o spazio finale (Windows li toglie: `.git.` apre `.git`), con
    `:` (flussi NTFS come `.env::$DATA`), cartelle riservate e `*.egg-info`.
    """
    low = part.lower()
    return not part or part[-1] in ". " or ":" in part or low in DENIED or low.endswith(".egg-info")


def secret(*paths: str) -> bool:
    """Uno dei percorsi (richiesto o risolto) e' un file di segreti."""
    return any(is_sensitive(p) for p in paths)


# Chiamata dopo ogni scrittura riuscita (apply o rollback): path, agente, diff unificato.
WriteHook = Callable[..., None]


class NativeEditError(RuntimeError):
    """Modifica non sicura, input non valido o errore di integrita'."""


class EditConflict(NativeEditError):
    """Il contenuto e' cambiato dalla creazione della proposta."""


def digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


@dataclass(frozen=True)
class EditProposal:
    work_order_id: str
    agent_id: str
    path: str
    original_sha256: str | None
    updated_text: str
    diff: str
    workspace_id: str


@dataclass(frozen=True)
class FileLease:
    """Un file riservato a un agente fino a `expires_at` (secondi dell'orologio dell'editor)."""

    path: str
    agent_id: str
    expires_at: float


@dataclass(frozen=True)
class EditReceipt:
    transaction_id: str
    work_order_id: str
    agent_id: str
    path: str
    before_sha256: str | None
    after_sha256: str
    status: str


class NativeEditor:
    def __init__(
        self,
        root: str | Path,
        *,
        on_write: WriteHook | None = None,
        on_intent: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise NativeEditError("workspace non valido")
        self.workspace_id = hashlib.sha256(os.fsencode(str(self.root))).hexdigest()
        self.on_write = on_write
        self.on_intent = on_intent
        self.clock = clock

    def _notify(self, path: str, agent_id: str, before: bytes | None, after: bytes | None) -> None:
        """Avvisa l'hook (edit.live, fonte «native»); un hook rotto non annulla la scrittura."""
        if self.on_write is None:
            return
        old = before.decode("utf-8") if before is not None else ""
        new = after.decode("utf-8") if after is not None else ""
        diff = "".join(
            difflib.unified_diff(
                old.splitlines(True), new.splitlines(True), fromfile=path, tofile=path
            )
        )
        try:
            self.on_write(path=path, agent_id=agent_id, diff=diff)
        except Exception:  # noqa: BLE001 - il file e' gia' scritto: l'avviso e' accessorio
            pass

    def _intent(self, path: str) -> None:
        """Avvisa prima di scrivere: l'osservatore non attribuisce la scrittura a nessuno."""
        if self.on_intent is None:
            return
        try:
            self.on_intent(path)
        except Exception:  # noqa: BLE001 - l'avviso e' accessorio
            pass

    # -- lease sui file (S15b): un solo agente alla volta, sopra _lock ---------

    def _lease_key(self, path: str) -> str:
        # Dal percorso risolto e senza maiuscole: `App.py`, `APP~1.PY` e `app.py` sono un file.
        return self.resolve(path).lower()

    def _leases(self, state: Path) -> dict[str, dict]:
        file = state / LEASE_FILE
        if not file.is_file():
            return {}
        try:
            rows = json.loads(file.read_text("utf-8"))
        except (OSError, ValueError):
            rows = None
        valid = isinstance(rows, dict) and all(
            isinstance(v, dict)
            and isinstance(v.get("agent_id"), str)
            and isinstance(v.get("expires_at"), (int, float))
            and not isinstance(v.get("expires_at"), bool)
            for v in rows.values()
        )
        if not valid:
            raise NativeEditError("archivio dei lease illeggibile")
        now = self.clock()
        return {k: v for k, v in rows.items() if v["expires_at"] > now}

    def _check_lease(self, state: Path, path: str, agent_id: str) -> None:
        row = self._leases(state).get(self._lease_key(path))
        if row and row.get("agent_id") != agent_id:
            raise EditConflict("file riservato a un altro agente")

    def lease(self, path: str, agent_id: str, *, seconds: float) -> FileLease:
        """Riserva il file all'agente; lo stesso agente rinnova, un altro trova conflitto."""
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("agente richiesto")
        if not 0 < seconds <= LEASE_MAX_SECONDS:
            raise ValueError("durata del lease non valida")
        key = self._lease_key(path)
        with self._lock() as state:
            rows = self._leases(state)
            held = rows.get(key)
            if held and held.get("agent_id") != agent_id:
                raise EditConflict("file riservato a un altro agente")
            rows[key] = {"agent_id": agent_id, "expires_at": self.clock() + seconds}
            self._atomic(state / LEASE_FILE, json.dumps(rows, sort_keys=True).encode("utf-8"))
            return FileLease(key, agent_id, rows[key]["expires_at"])

    def release(self, path: str, agent_id: str) -> bool:
        key = self._lease_key(path)
        with self._lock() as state:
            rows = self._leases(state)
            if rows.get(key, {}).get("agent_id") != agent_id:
                return False
            del rows[key]
            self._atomic(state / LEASE_FILE, json.dumps(rows, sort_keys=True).encode("utf-8"))
            return True

    def lease_of(self, path: str) -> FileLease | None:
        key = self._lease_key(path)
        with self._lock() as state:
            row = self._leases(state).get(key)
        return FileLease(key, row["agent_id"], row["expires_at"]) if row else None

    def resolve(self, relative: str) -> str:
        """Il percorso controllato e risolto sotto la radice (posix), come lo apre il disco."""
        return self._vet(relative)[1]

    def _path(self, relative: str) -> Path:
        return self._vet(relative)[0]

    def _vet(self, relative: str) -> tuple[Path, str]:
        if not isinstance(relative, str) or not relative or "\x00" in relative:
            raise NativeEditError("percorso non valido")
        if (
            Path(relative).is_absolute()
            or PureWindowsPath(relative).drive
            or PureWindowsPath(relative).root
        ):
            raise NativeEditError("percorso assoluto vietato")
        parts = relative.replace("\\", "/").split("/")
        if any(refused_part(p) for p in parts):
            raise NativeEditError("percorso riservato o non canonico")
        current = self.root
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise NativeEditError("link simbolici vietati")
        try:
            real = Path(_realpath(str(current))).relative_to(self.root)
        except ValueError:
            raise NativeEditError("fuori dal workspace") from None
        if any(refused_part(p) for p in real.parts):
            raise NativeEditError("percorso riservato o non canonico")
        if (current.parent.exists() and not current.parent.is_dir()) or (
            current.exists() and not current.is_file()
        ):
            raise NativeEditError("file o cartella padre non valido")
        return current, real.as_posix()

    def _read(self, path: Path) -> bytes | None:
        if not path.exists():
            return None
        if path.stat().st_size > MAX_BYTES:
            raise NativeEditError("file troppo grande")
        raw = path.read_bytes()
        if len(raw) > MAX_BYTES or b"\x00" in raw:
            raise NativeEditError("file binario o troppo grande")
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            raise NativeEditError("testo non UTF-8") from None
        return raw

    def propose_replace(
        self,
        *,
        work_order_id: str,
        agent_id: str,
        path: str,
        search: str,
        replace: str,
        occurrences: int = 1,
    ) -> EditProposal:
        if not work_order_id.strip() or not agent_id.strip():
            raise NativeEditError("work order e agente richiesti")
        if not search or not isinstance(replace, str) or occurrences < 1:
            raise NativeEditError("sostituzione non valida")
        target = self._path(path)
        raw = self._read(target)
        if raw is None:
            raise NativeEditError("file inesistente")
        old = raw.decode("utf-8")
        if old.count(search) != occurrences:
            raise EditConflict("il testo non ha il numero di occorrenze previsto")
        new = old.replace(search, replace, occurrences)
        if new == old or len(new.encode("utf-8")) > MAX_BYTES:
            raise NativeEditError("modifica nulla o troppo grande")
        diff = "".join(
            difflib.unified_diff(
                old.splitlines(True), new.splitlines(True), fromfile=path, tofile=path
            )
        )
        return EditProposal(
            work_order_id, agent_id, path, digest(raw), new, diff, self.workspace_id
        )

    def propose_write(
        self,
        *,
        work_order_id: str,
        agent_id: str,
        path: str,
        text: str,
        expected_sha256: str | None,
    ) -> EditProposal:
        if not work_order_id.strip() or not agent_id.strip():
            raise NativeEditError("work order e agente richiesti")
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES:
            raise NativeEditError("testo non valido o troppo grande")
        target = self._path(path)
        old = self._read(target)
        if digest(old) != expected_sha256:
            raise EditConflict("versione del file differente")
        if old == text.encode("utf-8"):
            raise NativeEditError("modifica nulla")
        before = old.decode("utf-8") if old is not None else ""
        diff = "".join(
            difflib.unified_diff(
                before.splitlines(True), text.splitlines(True), fromfile=path, tofile=path
            )
        )
        return EditProposal(
            work_order_id, agent_id, path, expected_sha256, text, diff, self.workspace_id
        )

    def _state(self) -> Path:
        state = self.root / STATE_DIR
        if state.is_symlink():
            raise NativeEditError("archivio modifiche simbolico vietato")
        state.mkdir(mode=0o700, exist_ok=True)
        if not state.is_dir():
            raise NativeEditError("archivio modifiche non valido")
        if sys.platform != "win32" and stat.S_IMODE(state.stat().st_mode) & 0o077:
            raise NativeEditError("archivio modifiche accessibile ad altri utenti")
        return state

    @contextlib.contextmanager
    def _lock(self) -> Iterator[Path]:
        state = self._state()
        fd = os.open(state / "lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            if sys.platform == "win32":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"0")
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield state
            finally:
                if sys.platform == "win32":
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    @staticmethod
    def _atomic(path: Path, data: bytes, mode: int = 0o600) -> None:
        fd, temp = tempfile.mkstemp(prefix=".rz-edit-", dir=str(path.parent))
        try:
            if sys.platform != "win32":
                os.fchmod(fd, mode)
            with os.fdopen(fd, "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temp, path)
            if sys.platform != "win32":
                directory_fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    @staticmethod
    def _manifest(state: Path, row: dict) -> None:
        NativeEditor._atomic(
            state / (row["id"] + ".json"), json.dumps(row, sort_keys=True).encode("utf-8")
        )

    def apply(
        self,
        proposal: EditProposal,
        *,
        authorize: Callable[[EditProposal], bool],
        transaction_id: str | None = None,
    ) -> EditReceipt:
        """Scrive la proposta; `transaction_id` scelto prima permette a chi chiama di
        salvarlo prima della scrittura e di riconciliarlo con il journal dopo un crash."""
        if not callable(authorize):
            raise PermissionError("autorizzazione esplicita obbligatoria")
        if transaction_id is not None and not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
            raise NativeEditError("transazione non valida")
        if proposal.workspace_id != self.workspace_id:
            raise PermissionError("workspace differente")
        new = proposal.updated_text.encode("utf-8")
        if len(new) > MAX_BYTES or b"\x00" in new:
            raise NativeEditError("contenuto non valido")
        with self._lock() as state:
            target, real = self._vet(proposal.path)
            old = self._read(target)
            if digest(old) != proposal.original_sha256:
                raise EditConflict("file modificato da un altro agente")
            self._check_lease(state, proposal.path, proposal.agent_id)
            if not authorize(proposal):
                raise PermissionError("modifica non autorizzata")
            transaction_id = transaction_id or uuid.uuid4().hex
            if (state / (transaction_id + ".json")).exists():
                raise NativeEditError("transazione gia' usata")
            row = dict(
                id=transaction_id,
                path=proposal.path,
                agent_id=proposal.agent_id,
                work_order_id=proposal.work_order_id,
                before=digest(old),
                after=digest(new),
                status="prepared",
            )
            if old is not None:
                with (state / (transaction_id + ".backup")).open("xb") as file:
                    if sys.platform != "win32":
                        os.fchmod(file.fileno(), 0o600)
                    file.write(old)
                    file.flush()
                    os.fsync(file.fileno())
            self._manifest(state, row)
            target.parent.mkdir(parents=True, exist_ok=True)
            # Revalidate after creating parents before committing content.
            self._path(proposal.path)
            mode = stat.S_IMODE(target.stat().st_mode) if old is not None else 0o600
            self._intent(proposal.path)
            self._atomic(target, new, mode=mode)
            row["status"] = "committed"
            self._manifest(state, row)
            receipt = EditReceipt(
                transaction_id,
                proposal.work_order_id,
                proposal.agent_id,
                proposal.path,
                digest(old),
                hashlib.sha256(new).hexdigest(),
                "committed",
            )
        self._notify(real, proposal.agent_id, old, new)
        return receipt

    def rollback(
        self, receipt: EditReceipt, *, authorize: Callable[[EditReceipt], bool]
    ) -> EditReceipt:
        if not callable(authorize):
            raise PermissionError("autorizzazione al ripristino obbligatoria")
        with self._lock() as state:
            manifest = state / (receipt.transaction_id + ".json")
            if not manifest.is_file():
                raise NativeEditError("transazione sconosciuta")
            row = json.loads(manifest.read_text("utf-8"))
            if (row["path"], row["after"], row["work_order_id"], row["agent_id"]) != (
                receipt.path,
                receipt.after_sha256,
                receipt.work_order_id,
                receipt.agent_id,
            ):
                raise NativeEditError("ricevuta non corrispondente")
            target, real = self._vet(row["path"])
            current = self._read(target)
            if digest(current) != row["after"]:
                raise EditConflict("impossibile ripristinare: il file e' cambiato")
            if row["status"] not in ("committed", "prepared"):
                raise NativeEditError("transazione non ripristinabile")
            self._check_lease(state, row["path"], receipt.agent_id)
            if not authorize(receipt):
                raise PermissionError("ripristino non autorizzato")
            original: bytes | None = None
            self._intent(row["path"])
            if row["before"] is None:
                target.unlink()
            else:
                original = (state / (receipt.transaction_id + ".backup")).read_bytes()
                if digest(original) != row["before"]:
                    raise NativeEditError("backup corrotto")
                mode = stat.S_IMODE(target.stat().st_mode)
                self._atomic(target, original, mode=mode)
            row["status"] = "rolled_back"
            self._manifest(state, row)
            undone = EditReceipt(
                receipt.transaction_id,
                receipt.work_order_id,
                receipt.agent_id,
                receipt.path,
                receipt.before_sha256,
                receipt.after_sha256,
                "rolled_back",
            )
        self._notify(real, receipt.agent_id, current, original)
        return undone

    def recover(self) -> dict[str, str]:
        """Riconcilia journal preparati senza rieseguire modifiche al sorgente."""
        decisions = {}
        with self._lock() as state:
            for manifest in state.glob("*.json"):
                row = json.loads(manifest.read_text("utf-8"))
                if row.get("status") != "prepared":
                    continue
                current = digest(self._read(self._path(row["path"])))
                if current == row["after"]:
                    row["status"] = "committed"
                elif current == row["before"]:
                    row["status"] = "aborted"
                else:
                    row["status"] = "conflicted"
                self._manifest(state, row)
                decisions[row["id"]] = row["status"]
        return decisions
