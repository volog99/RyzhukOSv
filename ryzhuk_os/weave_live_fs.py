"""Disco del Live Workspace: percorsi, blob immutabili, scansione e proiezione.

SPEC Weave 003 §1 (blob per hash), §6 (scrittura con fsync, GC) e §9 (protezioni
di filesystem). Qui non c'e' stato autorevole: lo tiene `weave_live`.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import tempfile
import uuid
from pathlib import Path
from typing import Iterator

MAX_FILE_BYTES = 2_000_000
MAX_FILES = 5_000
MAX_TOTAL_BYTES = 200_000_000
MAX_PATH_CHARS = 240
MAX_DEPTH = 20

_DEVICES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{n}" for n in range(1, 10)),
    *(f"lpt{n}" for n in range(1, 10)),
}
_SHORT_NAME = re.compile(r"^[^.]{1,6}~\d")


class LiveError(Exception):
    """Errore stabile del Live Workspace: codice (§8), messaggio in italiano, se si puo' riprovare."""

    def __init__(
        self, code: str, message: str, *, retryable: bool = False, details: dict | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = dict(details or {})
        self.correlation_id = uuid.uuid4().hex

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "details": self.details,
            "correlation_id": self.correlation_id,
        }


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_path(raw: object) -> str:
    """Percorso relativo canonico (separatore `/`), oppure `LiveError(INVALID_PATH)` (§9)."""

    def bad(why: str) -> LiveError:
        return LiveError("INVALID_PATH", "Percorso non valido: " + why)

    if not isinstance(raw, str) or not raw.strip():
        raise bad("vuoto")
    if len(raw) > MAX_PATH_CHARS or any(ord(ch) < 32 for ch in raw):
        raise bad("troppo lungo o con caratteri di controllo")
    text = raw.replace("\\", "/")
    if text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        raise bad("assoluto")
    parts = text.split("/")
    if len(parts) > MAX_DEPTH:
        raise bad("troppo profondo")
    for part in parts:
        if part in ("", ".", ".."):
            raise bad("contiene «..», «.» o parti vuote")
        if ":" in part:
            raise bad("contiene «:» (flussi o unita')")
        if part != part.rstrip(". "):
            raise bad("finisce con punto o spazio")
        stem = part.split(".")[0].lower()
        if stem in _DEVICES:
            raise bad("nome riservato di dispositivo")
        if _SHORT_NAME.match(part):
            raise bad("nome corto in stile 8.3")
        if part.lower() == ".git":
            raise bad("la cartella .git non si scrive")
    return "/".join(parts)


def fold_key(path: str) -> str:
    """Chiave per i conflitti `foo.ts` / `Foo.ts` fra Windows e Linux (§9)."""
    return path.casefold()


def check_collisions(paths: list[str], existing: dict | None = None) -> None:
    """Rifiuta due percorsi che differiscono solo per le maiuscole (anche rispetto al manifest)."""
    seen: dict[str, str] = {fold_key(p): p for p in (existing or {})}
    for path in paths:
        key = fold_key(path)
        other = seen.get(key)
        if other is not None and other != path:
            raise LiveError("INVALID_PATH", f"Percorsi in conflitto di maiuscole: {path} e {other}")
        seen[key] = path


def _fsync_dir(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(target: Path, data: bytes, *, executable: bool = False) -> None:
    """Scrive in un file temporaneo, fsync, poi sostituisce: mai un file a meta'."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".tmp-weave-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if executable and os.name != "nt":
            os.chmod(name, 0o755)
        os.replace(name, target)
        _fsync_dir(target.parent)
    except BaseException:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise


class BlobStore:
    """Blob immutabili per SHA-256. Un blob non si cambia: se c'e' gia', resta."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, digest: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", digest or ""):
            raise LiveError("INVALID_PATH", "Impronta del blob non valida")
        return self.root / digest[:2] / digest

    def has(self, digest: str) -> bool:
        return self.path(digest).is_file()

    def put(self, data: bytes) -> str:
        if len(data) > MAX_FILE_BYTES:
            raise LiveError("UNSUPPORTED_FILE_TYPE", "File oltre il limite di dimensione")
        digest = sha256_hex(data)
        target = self.path(digest)
        if target.is_file() and target.stat().st_size == len(data):
            return digest
        atomic_write(target, data)
        return digest

    def get(self, digest: str) -> bytes:
        try:
            data = self.path(digest).read_bytes()
        except OSError:
            raise LiveError("BLOB_MISSING", "Un contenuto del progetto manca dal disco") from None
        if sha256_hex(data) != digest:
            raise LiveError("BLOB_MISSING", "Un contenuto del progetto e' danneggiato")
        return data

    def digests(self) -> Iterator[str]:
        for sub in self.root.iterdir():
            if sub.is_dir() and len(sub.name) == 2:
                for item in sub.iterdir():
                    if item.is_file() and not item.name.startswith(".tmp-"):
                        yield item.name

    def clean_temporary(self) -> int:
        count = 0
        for item in self.root.rglob(".tmp-weave-*"):
            try:
                item.unlink()
                count += 1
            except OSError:
                pass
        return count


def _is_link(path: Path, info: os.stat_result) -> bool:
    if path.is_symlink():
        return True
    return bool(getattr(info, "st_file_attributes", 0) & 0x400)  # junction / reparse point


def scan_directory(root: str | Path) -> dict[str, tuple[bytes, bool]]:
    """Legge una cartella in `percorso -> (byte, eseguibile)`, rifiutando tutto cio' che e' pericoloso (§9).

    Collegamenti, hardlink, file speciali, file fuori quota: l'intero snapshot e' rifiutato.
    `.git` si salta (non e' contenuto del progetto).
    """
    base = Path(root)
    out: dict[str, tuple[bytes, bool]] = {}
    total = 0
    for current, dirs, names in os.walk(base):
        here = Path(current)
        dirs[:] = [d for d in dirs if not (here == base and d == ".git")]
        for name in [*dirs, *names]:
            item = here / name
            info = item.lstat()
            if _is_link(item, info):
                raise LiveError("INVALID_PATH", f"Collegamento simbolico non ammesso: {name}")
        for name in names:
            item = here / name
            info = item.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise LiveError("UNSUPPORTED_FILE_TYPE", f"File speciale non ammesso: {name}")
            if info.st_nlink > 1:
                raise LiveError("INVALID_PATH", f"Hardlink non ammesso: {name}")
            if info.st_size > MAX_FILE_BYTES:
                raise LiveError("UNSUPPORTED_FILE_TYPE", f"File troppo grande: {name}")
            total += info.st_size
            if len(out) >= MAX_FILES or total > MAX_TOTAL_BYTES:
                raise LiveError("BUDGET_EXCEEDED", "Il progetto supera la quota ammessa")
            relative = normalize_path(item.relative_to(base).as_posix())
            out[relative] = (item.read_bytes(), bool(info.st_mode & 0o111) and os.name != "nt")
    check_collisions(list(out))
    return out


def materialize(files: dict[str, tuple[bytes, bool]], dest: str | Path) -> Path:
    """Scrive una vista in `dest` (cartella nuova o vuota). Ogni percorso e' riverificato.

    Non si segue nessun collegamento e non si invoca Git: niente hook (§9).
    """
    target = Path(dest)
    target.mkdir(parents=True, exist_ok=True)
    base = target.resolve()
    for relative, (data, executable) in sorted(files.items()):
        clean = normalize_path(relative)
        path = base.joinpath(*clean.split("/"))
        walk = base
        for part in clean.split("/")[:-1]:
            walk = walk / part
            if walk.is_symlink():
                raise LiveError("INVALID_PATH", f"Collegamento simbolico nella vista: {part}")
        if path.is_symlink() or not path.resolve().is_relative_to(base):
            raise LiveError("INVALID_PATH", "Il percorso esce dalla vista")
        atomic_write(path, data, executable=executable)
    return base


def confine_view(root: str | Path, dest: str | Path | None) -> Path:
    """La cartella di una vista: un nome nuovo subito sotto `root`, mai annidato ne' fuori.

    Non crea nulla: la crea `claim_view_dir`, in modo atomico, quando la vista e' permessa.
    """
    if dest is None or not str(dest).strip():
        raise LiveError("INVALID_PATH", "Serve il nome della cartella della vista")
    base = Path(root).resolve()
    # un percorso assoluto sostituisce `base`: si controlla sotto
    target = (base / Path(dest)).resolve()
    if target.parent != base:
        raise LiveError(
            "INVALID_PATH", "La vista va solo in una cartella nuova dentro quella delle viste"
        )
    return target


def claim_view_dir(target: Path) -> Path:
    """Crea la cartella della vista; se c'e' gia' (anche vuota, anche di un'altra vista) no."""
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.mkdir(exist_ok=False)  # atomico: due viste sullo stesso nome, ne passa una
    except FileExistsError:
        raise LiveError("POLICY_DENIED", "La cartella della vista esiste gia'") from None
    return target


def confine_import(
    root: str | Path | None, state_dir: str | Path, directory: str | Path | None
) -> Path:
    """Una cartella da importare: solo sotto la radice dei progetti, mai lo stato del Workspace."""
    if not root:
        raise LiveError(
            "POLICY_DENIED", "Nessuna cartella dei progetti configurata: l'importazione e' spenta"
        )
    if directory is None or not str(directory).strip():
        raise LiveError("POLICY_DENIED", "Serve la cartella da importare")
    target, state = Path(directory).resolve(), Path(state_dir).resolve()
    if not target.is_relative_to(Path(root).resolve()):
        raise LiveError("POLICY_DENIED", "Si importa solo da dentro la cartella dei progetti")
    if target.is_relative_to(state) or state.is_relative_to(target):
        raise LiveError("POLICY_DENIED", "La cartella dello stato del Workspace non si importa")
    return target
