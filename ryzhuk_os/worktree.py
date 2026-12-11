"""Worktree per task: un'area di lavoro isolata con confini di percorso.

La sezione 5.6 della specifica assegna a ogni esecuzione capacita' temporanee e
minime, con un worktree per task. Qui vive il recinto del filesystem: nessun
percorso puo' uscire dalla radice del worktree (nemmeno con `..` o un percorso
assoluto) e ogni capacita' — lettura, scrittura, esecuzione, rete — e'
dichiarata e verificata prima dell'uso.
"""

from __future__ import annotations

import os
import shutil
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Union

from .contracts.external_agent import DEFAULT_EXCLUSIONS, is_excluded


class PathEscapeError(ValueError):
    """Un percorso tenta di uscire dal worktree: viene rifiutato."""


def confined_path(root: Path, relative: str) -> Path:
    """Riduce un percorso dentro una radice, rifiutando `..`, assoluti e prefissi ambigui.

    Il confronto usa il suffisso `os.sep`, cosi' una radice `/proj` non accetta
    `/project` come se fosse al suo interno.
    """
    candidate = (root / relative).resolve()
    root_str = str(root)
    candidate_str = str(candidate)
    if candidate_str != root_str and not candidate_str.startswith(root_str + os.sep):
        raise PathEscapeError(relative)
    return candidate


@dataclass(frozen=True)
class Worktree:
    root: Path
    task_id: str
    allowed_capabilities: tuple[str, ...] = ("read", "write")
    network: bool = False

    @classmethod
    def create(
        cls,
        base: Path,
        task_id: str = "",
        allowed_capabilities: tuple[str, ...] = (),
        network: bool = False,
    ) -> "Worktree":
        task_id = task_id or uuid.uuid4().hex[:12]
        root = (base / task_id).resolve()
        root.mkdir(parents=True, exist_ok=True)
        capabilities = allowed_capabilities or ("read", "write")
        return cls(
            root=root,
            task_id=task_id,
            allowed_capabilities=tuple(capabilities),
            network=network,
        )

    def allow(self, capability: str) -> bool:
        if capability == "network":
            return self.network
        return capability in self.allowed_capabilities

    def require(self, capability: str) -> None:
        if not self.allow(capability):
            raise PermissionError("capability not allowed: " + capability)

    def resolve(self, relative: str) -> Path:
        """Riduce un percorso al worktree e rifiuta ogni tentativo di uscita."""
        return confined_path(self.root, relative)

    def write_text(self, relative: str, text: str) -> Path:
        self.require("write")
        path = self.resolve(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read_text(self, relative: str) -> str:
        self.require("read")
        return self.resolve(relative).read_text(encoding="utf-8")

    def exists(self, relative: str) -> bool:
        return self.resolve(relative).exists()

    def list(self, relative: str = "") -> list[str]:
        self.require("read")
        base = self.resolve(relative)
        if not base.is_dir():
            return []
        return sorted(path.name for path in base.iterdir())

    def destroy(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


# -- copia per una CLI di terzi (S16a) ----------------------------------------
#
# Il codice che va a Claude Code, Codex, Gemini CLI o Copilot CLI e' una copia,
# non il progetto: dentro non finiscono `.env`, `data/`, il vault e `.git`
# (esclusioni di `ExternalAgentRun`), nemmeno attraverso un symlink, una
# junction o un file tracciato da git, e i nomi si confrontano come li vede
# Windows (maiuscole, punti e spazi finali). Alla fine si ricontrolla la copia:
# se qualcosa di escluso c'e' comunque, la copia si cancella.

DEFAULT_SNAPSHOT_BYTES = 512 * 1024 * 1024
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
# Bit dei tag dei reparse point che puntano a un altro nome (symlink, junction).
_NAME_SURROGATE = 0x20000000

PathLike = Union[str, "os.PathLike[str]"]


class SnapshotRefused(Exception):
    """La copia non si fa (o si annulla): il motivo e' per la persona."""


@dataclass(frozen=True)
class Snapshot:
    """Cosa e' stato copiato: per il driver S16b e per il registro."""

    target: Path
    files: int
    bytes: int
    skipped: tuple[str, ...]


def _windows_name(part: str) -> str:
    # Win32 toglie punti e spazi finali: «data.» apre «data». Vale ovunque
    # per prudenza: escludere un nome in piu' non porta fuori niente.
    return part.rstrip(" .") or part


def snapshot_excludes(relative_path: str, exclusions: Iterable[str]) -> bool:
    """Vero se il percorso relativo cade in un'esclusione, letto come su Windows."""
    parts = str(relative_path or "").replace("\\", "/").split("/")
    cleaned = "/".join(_windows_name(p) for p in parts if p)
    return is_excluded(cleaned, tuple(exclusions))


def _is_link(entry: os.DirEntry) -> bool:
    """Symlink, junction o altro reparse point «name surrogate»: non si seguono mai.

    Gli altri reparse point (segnaposto di OneDrive, deduplica) sono file veri e si
    copiano. Se il tipo non si legge, nel dubbio l'elemento non si segue.
    """
    if entry.is_symlink():
        return True
    try:
        info = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    if not getattr(info, "st_file_attributes", 0) & _REPARSE_POINT:
        return False
    tag = getattr(info, "st_reparse_tag", 0)
    if not tag:
        try:
            tag = getattr(os.lstat(entry.path), "st_reparse_tag", 0)
        except OSError:
            return True
    return not tag or bool(tag & _NAME_SURROGATE)


def _all_exclusions(exclusions: Iterable[str] | None) -> tuple[str, ...]:
    extra = [str(v) for v in (exclusions or ()) if str(v or "").strip()]
    return tuple(dict.fromkeys(list(DEFAULT_EXCLUSIONS) + extra))


def snapshot_problem(target: PathLike, exclusions: Iterable[str] | None = None) -> str:
    """Il primo percorso escluso o collegamento rimasto nella copia, o "" se pulita."""
    rules = _all_exclusions(exclusions)
    root = Path(target)
    pending = [""]
    while pending:
        relative = pending.pop()
        try:
            entries = list(os.scandir(root / relative if relative else root))
        except OSError:
            return relative or "."
        for entry in entries:
            child = f"{relative}/{entry.name}" if relative else entry.name
            if snapshot_excludes(child, rules) or _is_link(entry):
                return child
            if entry.is_dir(follow_symlinks=False):
                pending.append(child)
    return ""


def _inside(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


def snapshot_for_external_agent(
    source: PathLike,
    target: PathLike,
    halted: Callable[[], str],
    exclusions: Iterable[str] | None = None,
    max_bytes: int = DEFAULT_SNAPSHOT_BYTES,
) -> Snapshot:
    """Copia `source` in `target` (nuova o vuota) senza cio' che e' escluso.

    `halted` e' obbligatorio: il freno generale e la pausa dell'agente
    (`enclosure.halted`) si leggono prima di cominciare e prima di ogni file.
    Una destinazione non vuota non si tocca; se la copia si ferma a meta' o il
    controllo finale trova qualcosa, la copia si cancella.
    """
    if not callable(halted):
        raise SnapshotRefused("manca il controllo del freno: la copia non parte")
    if not str(source or "").strip() or not str(target or "").strip():
        raise SnapshotRefused("servono la cartella del progetto e quella della copia")
    origin = Path(source).resolve()
    destination = Path(target).resolve()
    if not origin.is_dir():
        raise SnapshotRefused("la cartella del progetto non esiste")
    if _inside(destination, origin) or _inside(origin, destination):
        raise SnapshotRefused("la copia deve stare fuori dalla cartella del progetto")
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise SnapshotRefused("la cartella della copia deve essere nuova o vuota")
    stopped = halted()
    if stopped:
        raise SnapshotRefused(stopped)
    rules = _all_exclusions(exclusions)
    created = not destination.exists()
    destination.mkdir(parents=True, exist_ok=True)
    try:
        return _copy(origin, destination, halted, rules, max(0, int(max_bytes)))
    except BaseException:
        shutil.rmtree(destination, ignore_errors=True)
        if not created:
            destination.mkdir(parents=True, exist_ok=True)
        raise


def _copy(
    origin: Path,
    destination: Path,
    halted: Callable[[], str],
    rules: tuple[str, ...],
    max_bytes: int,
) -> Snapshot:
    total = 0
    skipped: list[str] = []
    excluded: list[str] = []
    copied: dict[str, int] = {}
    pending = [""]
    while pending:
        relative = pending.pop()
        folder = origin / relative if relative else origin
        try:
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda e: e.name)
        except OSError:
            if not relative:
                raise SnapshotRefused("la cartella del progetto non si legge: copia annullata")
            # cartella illeggibile: resta fuori, senza la sua copia vuota
            _remove_quietly(destination / relative)
            skipped.append(relative)
            continue
        for entry in entries:
            child = f"{relative}/{entry.name}" if relative else entry.name
            if snapshot_excludes(child, rules):
                excluded.append(entry.path)
                skipped.append(child)
                continue
            if _is_link(entry):
                skipped.append(child)
                continue
            if entry.is_dir(follow_symlinks=False):
                try:
                    (destination / child).mkdir()
                except OSError:  # percorso troppo lungo, permessi
                    skipped.append(child)
                    continue
                pending.append(child)
                continue
            if not entry.is_file(follow_symlinks=False):
                skipped.append(child)
                continue
            stopped = halted()
            if stopped:
                raise SnapshotRefused(stopped)
            try:
                size = entry.stat(follow_symlinks=False).st_size
            except OSError:
                skipped.append(child)
                continue
            if total + size > max_bytes:
                raise SnapshotRefused(
                    f"il progetto supera il limite della copia ({max_bytes} byte): "
                    "escludi le cartelle pesanti"
                )
            try:
                shutil.copy2(entry.path, destination / child, follow_symlinks=False)
            except OSError:  # file bloccato, percorso troppo lungo
                _remove_quietly(destination / child)
                skipped.append(child)
                continue
            copied[child] = size
            total += size
    for child in _hard_links_to(excluded, origin, copied, halted):
        _remove_quietly(destination / child)
        total -= copied.pop(child)
        skipped.append(child)
    problem = snapshot_problem(destination, rules)
    if problem:
        raise SnapshotRefused(f"nella copia e' rimasto «{problem}»: copia annullata")
    return Snapshot(target=destination, files=len(copied), bytes=total, skipped=tuple(skipped))


def _brake(halted: Callable[[], str]) -> None:
    stopped = halted()
    if stopped:
        raise SnapshotRefused(stopped)


def _remove_quietly(path: Path) -> None:
    try:
        if path.is_dir() and not path.is_symlink():
            path.rmdir()
        elif path.exists() or path.is_symlink():
            path.unlink()
    except OSError:
        pass


def _identity(path: str) -> tuple[int, int] | None:
    """(st_dev, st_ino) di un file con piu' nomi (collegamento fisico), o None."""
    try:
        info = os.lstat(path)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink < 2:
        return None
    return (info.st_dev, info.st_ino)


def _hard_links_to(
    excluded: list[str], origin: Path, copied: dict[str, int], halted: Callable[[], str]
) -> list[str]:
    """I file copiati che sono un altro nome di un file escluso (stesso st_dev e st_ino).

    Il freno si legge per ogni voce esclusa e per ogni cartella scorsa al suo interno.
    """
    identities: set[tuple[int, int]] = set()
    for path in excluded:
        _brake(halted)
        names = [path]
        try:
            info = os.lstat(path)
        except OSError:
            continue
        reparse = getattr(info, "st_file_attributes", 0) & _REPARSE_POINT
        if stat.S_ISDIR(info.st_mode) and not reparse:  # mai dentro junction o symlink
            names = []
            for folder, _, found in os.walk(path, followlinks=False):
                _brake(halted)
                names.extend(os.path.join(folder, name) for name in found)
        identities.update(i for i in map(_identity, names) if i is not None)
    if not identities:
        return []
    return [child for child in copied if _identity(str(origin / child)) in identities]
