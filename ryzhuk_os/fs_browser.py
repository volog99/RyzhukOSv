"""Selettore di percorso della plancia (contratto `rz.api.fs_browser` 1.0, T-102).

Il campo «percorso» dell'interfaccia (GRAFICA-G §5) chiede al backend: quali sono
le posizioni rapide, cosa c'e' in una cartella, se un percorso e' usabile e, solo
per il proprietario, di crearne una nuova. Questo modulo non conosce il server:
prende percorsi e restituisce dizionari, cosi' si prova con cartelle temporanee.

Regole (le stesse del contratto):

* sola lettura, tranne `make_dir` che crea UNA cartella (il genitore deve esistere);
* percorsi sempre normalizzati (`expanduser` + `resolve(strict=False)`), assoluti,
  senza byte nulli; un errore di input e' un `FsError` con frase in italiano;
* nessun contenuto di file, nessun git eseguito (si legge `.git/HEAD`);
* i link simbolici non vengono mai percorsi ricorsivamente: qui non c'e' ricorsione.
"""

from __future__ import annotations

import datetime as dt
import os
import string
import threading
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

MAX_ENTRIES = 2000  # tetto delle voci di un elenco
MAX_RECENT = 8  # percorsi recenti tenuti in memoria
COUNT_LIMIT = 500  # oltre questo numero di figli il conteggio si omette
COUNT_DIRS = 100  # per quante sottocartelle si conta (poi si omette: costoso)
FILE_ATTRIBUTE_HIDDEN = 0x2  # Windows


class FsError(Exception):
    """Errore leggibile: `status` e' il codice HTTP, `str(errore)` la frase."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------ normalizzazione


def normalize(raw: str) -> Path:
    """Percorso assoluto e risolto, o `FsError` se vuoto/relativo/con byte nulli."""
    text = (raw or "").strip()
    if not text:
        raise FsError("Indica un percorso.")
    if "\x00" in text:
        raise FsError("Il percorso contiene caratteri non validi.")
    try:
        path = Path(text).expanduser()
    except (RuntimeError, ValueError) as error:
        raise FsError("Percorso non valido: " + str(error)) from error
    if not path.is_absolute():
        raise FsError(
            "Il percorso deve essere assoluto (per esempio C:\\Progetti o /home/nome)."
        )
    try:
        return path.resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as error:
        raise FsError("Percorso non valido: " + str(error)) from error


def _key(path: Path | str) -> str:
    """Chiave di confronto: su Windows le maiuscole non contano."""
    return os.path.normcase(str(path))


def is_inside(path: Path, roots: Iterable[Path]) -> bool:
    """`path` sta dentro (o coincide con) una delle radici?"""
    target = _key(path)
    for root in roots:
        base = _key(root)
        try:
            if os.path.commonpath([target, base]) == base:
                return True
        except ValueError:  # unita' diverse su Windows, o misto assoluto/relativo
            continue
    return False


def _iso(timestamp: float) -> str:
    return dt.datetime.fromtimestamp(timestamp, tz=dt.timezone.utc).isoformat(
        timespec="seconds"
    )


def _is_hidden(name: str, entry: os.DirEntry[str]) -> bool:
    if name.startswith("."):
        return True
    try:
        attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attributes & FILE_ATTRIBUTE_HIDDEN)


# ------------------------------------------------------------------- recenti


class Recents:
    """Gli ultimi percorsi usati, in memoria (nessuna tabella: si perdono al riavvio)."""

    def __init__(self, limit: int = MAX_RECENT) -> None:
        self._limit = limit
        self._items: list[str] = []
        self._lock = threading.Lock()

    def add(self, path: Path | str) -> None:
        text = str(path)
        with self._lock:
            self._items = [p for p in self._items if _key(p) != _key(text)]
            self._items.insert(0, text)
            del self._items[self._limit :]

    def items(self) -> list[str]:
        with self._lock:
            return list(self._items)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


RECENTS = Recents()


# ------------------------------------------------------------------ posizioni


def _roots() -> list[Path]:
    """Radici/unita': le lettere di unita' esistenti su Windows, `/` altrove."""
    if os.name == "nt":
        return [
            Path(f"{c}:\\") for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")
        ]
    return [Path("/")]


def _first_existing(home: Path, names: Sequence[str]) -> Path | None:
    for name in names:
        candidate = home / name
        if candidate.is_dir():
            return candidate
    return None


def places(
    projects: Sequence[tuple[str, str | Path]],
    recents: Recents | None = None,
    home: Path | None = None,
) -> dict[str, Any]:
    """Le posizioni rapide, raggruppate: `progetti`, `utente`, `unita`, `recenti`.

    `projects` sono coppie (etichetta, percorso) decise dal server: cartella
    progetto scelta, cartella dati, cartella del pacchetto. Le cartelle che non
    esistono non compaiono.
    """
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add(group: str, ident: str, label: str, folder: Path | str | None) -> None:
        if folder is None or not str(folder).strip():
            return
        try:
            path = Path(folder).expanduser().resolve(strict=False)
        except (OSError, RuntimeError, ValueError):
            return
        if not path.is_dir() or (group, _key(path)) in seen:
            return
        seen.add((group, _key(path)))
        items.append({"id": ident, "group": group, "label": label, "path": str(path)})

    for index, (label, folder) in enumerate(projects):
        add("progetti", f"progetto-{index}", label, folder)
    home_dir = home if home is not None else Path.home()
    add("utente", "home", "Home", home_dir)
    add("utente", "desktop", "Desktop", _first_existing(home_dir, ("Desktop",)))
    add(
        "utente",
        "documenti",
        "Documenti",
        _first_existing(home_dir, ("Documenti", "Documents")),
    )
    add(
        "utente",
        "download",
        "Download",
        _first_existing(home_dir, ("Download", "Downloads")),
    )
    for index, root in enumerate(_roots()):
        add("unita", f"unita-{index}", str(root), root)
    for index, folder in enumerate((recents or RECENTS).items()):
        add("recenti", f"recente-{index}", Path(folder).name or folder, folder)
    return {"places": items}


# --------------------------------------------------------------------- elenco


def _crumbs(path: Path) -> list[dict[str, str]]:
    crumbs: list[dict[str, str]] = []
    current = Path(path.anchor) if path.anchor else path
    crumbs.append({"name": str(current), "path": str(current)})
    for part in path.parts[1:]:
        current = current / part
        crumbs.append({"name": part, "path": str(current)})
    return crumbs


def _count_children(folder: str) -> int | None:
    """Quanti figli ha una cartella; `None` se sono troppi o non leggibile."""
    total = 0
    try:
        with os.scandir(folder) as scan:
            for _ in scan:
                total += 1
                if total > COUNT_LIMIT:
                    return None
    except OSError:
        return None
    return total


def parse_extensions(raw: str) -> tuple[str, ...]:
    """`".gguf,json"` -> `(".gguf", ".json")` (minuscole, sempre col punto)."""
    found = []
    for piece in (raw or "").split(","):
        piece = piece.strip().lower()
        if piece:
            found.append(piece if piece.startswith(".") else "." + piece)
    return tuple(found)


def list_dir(
    raw_path: str,
    files: bool = False,
    hidden: bool = False,
    extensions: Sequence[str] = (),
) -> dict[str, Any]:
    """Il contenuto di una cartella: cartelle prima, poi file, per nome."""
    path = normalize(raw_path)
    if not path.exists():
        raise FsError("Il percorso non esiste: " + str(path))
    if not path.is_dir():
        raise FsError("È un file, serve una cartella: " + str(path))
    wanted = tuple(e.lower() for e in extensions)
    dirs: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []
    try:
        with os.scandir(path) as scan:
            for entry in scan:
                name = entry.name
                if not hidden and _is_hidden(name, entry):
                    continue
                try:
                    is_dir = entry.is_dir()  # segue il link solo per il tipo
                    stat = entry.stat()
                except OSError:
                    continue  # voce sparita o illeggibile: si salta
                item: dict[str, Any] = {
                    "name": name,
                    "path": str(path / name),
                    "kind": "dir" if is_dir else "file",
                    "modified": _iso(stat.st_mtime),
                }
                if is_dir:
                    dirs.append(item)
                elif files:
                    if wanted and not name.lower().endswith(wanted):
                        continue
                    item["size"] = stat.st_size
                    others.append(item)
    except PermissionError as error:
        raise FsError("Non hai il permesso di leggere questa cartella.", 403) from error
    except OSError as error:
        raise FsError("Cartella non leggibile: " + str(error)) from error
    dirs.sort(key=lambda e: e["name"].lower())
    others.sort(key=lambda e: e["name"].lower())
    entries = dirs + others
    truncated = len(entries) > MAX_ENTRIES
    entries = entries[:MAX_ENTRIES]
    # Il conteggio dei figli costa una lettura per cartella: solo per le prime.
    for item in [e for e in entries if e["kind"] == "dir"][:COUNT_DIRS]:
        if not os.path.islink(item["path"]):
            count = _count_children(item["path"])
            if count is not None:
                item["items"] = count
    parent = path.parent
    return {
        "path": str(path),
        "parent": None if parent == path else str(parent),
        "crumbs": _crumbs(path),
        "entries": entries,
        "truncated": truncated,
    }


# ------------------------------------------------------------------- verifica


def _git_branch(start: Path) -> dict[str, str] | None:
    """Il ramo git di `start` o di un suo antenato, leggendo `.git/HEAD`."""
    current = start
    for _ in range(16):
        marker = current / ".git"
        try:
            if marker.is_file():  # worktree: «gitdir: <percorso>»
                text = marker.read_text(encoding="utf-8", errors="replace").strip()
                if text.startswith("gitdir:"):
                    git_dir = Path(text[len("gitdir:") :].strip())
                    if not git_dir.is_absolute():
                        git_dir = current / git_dir
                    return _read_head(git_dir)
                return None
            if marker.is_dir():
                return _read_head(marker)
        except OSError:
            return None
        if current.parent == current:
            return None
        current = current.parent
    return None


def _read_head(git_dir: Path) -> dict[str, str] | None:
    try:
        head = (git_dir / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if head.startswith("ref:"):
        ref = head[4:].strip()
        return {
            "branch": (
                ref[len("refs/heads/") :] if ref.startswith("refs/heads/") else ref
            )
        }
    return {"branch": "(scollegato " + head[:7] + ")"} if head else None


def check(
    raw_path: str, kind: str = "dir", authorized: Sequence[Path] = ()
) -> dict[str, Any]:
    """Il percorso e' usabile? Esiste, di che tipo, scrivibile, dentro il perimetro."""
    wanted = "file" if kind == "file" else "dir"
    path = normalize(raw_path)
    exists = path.exists()
    real_kind = None
    if exists:
        real_kind = "dir" if path.is_dir() else "file"
    inside = is_inside(path, authorized)
    result: dict[str, Any] = {
        "path": str(path),
        "exists": exists,
        "kind": real_kind,
        "writable": False,
        "inside_authorized": inside,
        "git": None,
        "ok": False,
    }
    if not exists:
        parent = path.parent
        if parent.is_dir():
            result["writable"] = os.access(parent, os.W_OK)
            result["message"] = (
                "non esiste ancora"
                if result["writable"]
                else "non esiste ancora · la cartella superiore non è scrivibile"
            )
        else:
            result["message"] = "non esiste ancora · manca anche la cartella superiore"
        return result
    result["writable"] = os.access(path, os.W_OK)
    if real_kind == "dir":
        result["git"] = _git_branch(path)
    else:
        result["git"] = _git_branch(path.parent)
    if real_kind != wanted:
        result["message"] = (
            "è un file, serve una cartella"
            if wanted == "dir"
            else "è una cartella, serve un file"
        )
        return result
    result["ok"] = True
    parts = ["esiste", "scrivibile" if result["writable"] else "sola lettura"]
    if result["git"]:
        parts.append("git " + result["git"]["branch"])
    if not inside:
        parts.append("fuori dalle cartelle autorizzate")
    result["message"] = " · ".join(parts)
    return result


# ---------------------------------------------------------------------- mkdir


def make_dir(raw_path: str) -> dict[str, Any]:
    """Crea UNA cartella: il genitore deve esistere, se esiste gia' e' 409."""
    path = normalize(raw_path)
    if path.exists() or path.is_symlink():
        raise FsError("Esiste già: " + str(path), 409)
    if not path.parent.is_dir():
        raise FsError("La cartella superiore non esiste: " + str(path.parent))
    try:
        path.mkdir()
    except FileExistsError as error:
        raise FsError("Esiste già: " + str(path), 409) from error
    except PermissionError as error:
        raise FsError("Non hai il permesso di creare questa cartella.", 403) from error
    except OSError as error:
        raise FsError("Impossibile creare la cartella: " + str(error)) from error
    return {"path": str(path), "created": True}
