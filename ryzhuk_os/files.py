"""La cartella del progetto come la vedi tu, e come la vedono loro.

Un elenco dei file veri, il contenuto di ciascuno, la possibilita' di
modificarli, e — la parte che conta — l'avviso quando qualcosa cambia sotto le
mani. Perche' se gli agenti scrivono sul disco mentre tu guardi, quello che
guardi deve aggiornarsi da solo: altrimenti stai leggendo il passato.

Il controllo delle modifiche non usa le notifiche del sistema operativo: le
interfacce cambiano da un sistema all'altro. Si guarda la cartella a intervalli
e si confronta con
l'ultima fotografia. E' meno elegante e funziona ovunque, che in questo
progetto vale di piu'.

Il perimetro e' una cartella sola, quella che hai scelto nel pannello. Fuori
non si legge e non si scrive; `data/` e `.git/` restano invisibili anche
dentro, perche' li' ci sono le chiavi e la storia, non il lavoro.
"""

from __future__ import annotations

import hashlib
import threading
import time
from pathlib import Path

NASCOSTE = {".git", "__pycache__", "node_modules", ".venv", "data", ".ryzhuk-native-edits"}
MAX_TESTO = 2_000_000  # oltre, non e' un file da editor
MAX_VOCI = 4000  # oltre, la cartella e' troppo grande per un elenco
INTERVALLO = 2.0  # secondi fra due sguardi alla cartella


RISERVATO = "file riservato"
# Spec progetti 7.4: i file che portano segreti non arrivano mai a un modello.
SENSIBILI_ESATTI = {
    ".env",
    "credentials.json",
    "credentials.yml",
    ".git-credentials",
    ".netrc",
    ".npmrc",
    ".pypirc",
}
SENSIBILI_PREFISSI = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
SENSIBILI_SUFFISSI = (".pem", ".key", ".p12", ".pfx")
ENV_AMMESSI = {".env.example", ".env.sample"}


def _plain_name(path: str | Path) -> str:
    """Il nome come lo apre Windows: senza `:flusso` NTFS, punti e spazi finali.

    `credentials.json.`, `.env ` e `.env::$DATA` aprono lo stesso file di
    `credentials.json` e `.env`: il confronto si fa sul nome che conta.
    """
    name = str(path or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return name.split(":", 1)[0].rstrip(". ").lower()


def is_sensitive(path: str | Path) -> bool:
    """Il file porta segreti (chiavi, credenziali, `.env`): non si legge per i modelli."""
    name = _plain_name(path)
    if not name:
        return False
    if name in ENV_AMMESSI:
        return False
    if name in SENSIBILI_ESATTI or name.startswith(".env."):
        return True
    if name.startswith(SENSIBILI_PREFISSI):
        return True
    return name.endswith(SENSIBILI_SUFFISSI)


class FileError(RuntimeError):
    """Qualcosa che l'operatore deve leggere."""


class Reserved(FileError):
    """Il file porta segreti: a un modello non arriva."""


def inside(root: Path, relative: str) -> Path:
    """Il percorso, se e' davvero dentro la cartella scelta."""
    wanted = (relative or "").strip().replace("\\", "/").lstrip("/")
    path = (Path(root) / wanted).resolve()
    try:
        path.relative_to(Path(root).resolve())
    except ValueError:
        raise FileError("fuori dalla cartella del progetto") from None
    if any(part in NASCOSTE for part in path.parts):
        raise FileError("cartella riservata")
    return path


def reserved(root: Path, relative: str) -> bool:
    """Il file e' riservato: per il nome chiesto o per quello vero sul disco.

    Il nome vero (`resolve`) riconduce i nomi corti 8.3 (`CREDEN~1.JSO`) e i
    collegamenti al file a cui portano. Un percorso che non si risolve non e'
    riservato qui: la lettura lo rifiuta comunque.
    """
    if is_sensitive(relative):
        return True
    if not str(relative or "").strip():
        return False
    try:
        return is_sensitive(inside(root, relative).name)
    except (FileError, OSError, ValueError):
        return False


def read_for_model(root: Path, relative: str) -> dict:
    """L'unica lettura per i modelli: come `read`, ma mai un file riservato."""
    if reserved(root, relative):
        raise Reserved(RISERVATO)
    return read(root, relative)


def tree(root: Path) -> list[dict]:
    """Tutti i file e le cartelle, in ordine, con quanto pesano."""
    root = Path(root)
    if not root.exists():
        raise FileError(f"la cartella «{root}» non esiste")
    out: list[dict] = []
    for path in sorted(root.rglob("*"), key=lambda p: str(p).lower()):
        relative = path.relative_to(root)
        if any(part in NASCOSTE for part in relative.parts):
            continue
        try:
            info = path.stat()
        except OSError:
            continue
        out.append(
            {
                "path": str(relative).replace("\\", "/"),
                "name": path.name,
                "dir": path.is_dir(),
                "size": 0 if path.is_dir() else info.st_size,
                "mtime": round(info.st_mtime, 3),
                "depth": len(relative.parts) - 1,
            }
        )
        if len(out) >= MAX_VOCI:
            break
    return out


def is_binary(sample: bytes) -> bool:
    return b"\x00" in sample


def read(root: Path, relative: str) -> dict:
    """Il contenuto di un file, qualunque estensione abbia."""
    path = inside(root, relative)
    if not path.exists() or path.is_dir():
        raise FileError("non e' un file")
    info = path.stat()
    if info.st_size > MAX_TESTO:
        return {
            "path": relative,
            "binary": True,
            "text": "",
            "size": info.st_size,
            "mtime": round(info.st_mtime, 3),
            "why": "troppo grande per l'editor",
        }
    raw = path.read_bytes()
    if is_binary(raw[:4096]):
        return {
            "path": relative,
            "binary": True,
            "text": "",
            "size": info.st_size,
            "mtime": round(info.st_mtime, 3),
            "why": "file binario",
        }
    return {
        "path": relative,
        "binary": False,
        "text": raw.decode("utf-8", "replace"),
        "size": info.st_size,
        "mtime": round(info.st_mtime, 3),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "why": "",
    }


def write(
    root: Path,
    relative: str,
    text: str,
    expected_mtime: float | None = None,
    expected_sha256: str | None = None,
) -> dict:
    """Salvataggio dell'operatore, condividendo lock e journal con gli agenti.

    Questa funzione e' per l'interfaccia autenticata dell'operatore: NON
    autorizza scritture dei modelli. Missioni e agenti devono usare invece
    NativeEditor/apply_native_edit con il proprio gate di permessi.
    """
    from .native_edit import EditConflict, NativeEditError, NativeEditor, digest

    try:
        editor = NativeEditor(root)
        path = editor._path(relative)
        previous = editor._read(path)
        fingerprint = digest(previous)
        if expected_sha256 is not None and fingerprint != expected_sha256:
            raise EditConflict("il file e' cambiato da quando lo hai aperto")
        if expected_sha256 is None and expected_mtime is not None and previous is not None:
            current = round(path.stat().st_mtime, 3)
            if abs(current - float(expected_mtime)) > 0.002:
                raise EditConflict("il file e' cambiato da quando lo hai aperto")
        if not isinstance(text, str):
            raise NativeEditError("il contenuto deve essere testo")
        data = text.encode("utf-8")
        if previous == data:
            # Anche un salvataggio identico deve verificare la revisione
            # sotto il lock condiviso: nessun successo fittizio su file mutato.
            with editor._lock():
                locked_path = editor._path(relative)
                if digest(editor._read(locked_path)) != fingerprint:
                    raise EditConflict("il file e' cambiato durante il salvataggio")
                info = locked_path.stat()
                return {
                    "path": relative,
                    "size": info.st_size,
                    "mtime": round(info.st_mtime, 3),
                    "sha256": fingerprint,
                }
        proposal = editor.propose_write(
            work_order_id="operator-file-save",
            agent_id="operator",
            path=relative,
            text=text,
            expected_sha256=fingerprint,
        )
        receipt = editor.apply(proposal, authorize=lambda _: True)
        info = path.stat()
        return {
            "path": relative,
            "size": info.st_size,
            "mtime": round(info.st_mtime, 3),
            "sha256": receipt.after_sha256,
        }
    except (NativeEditError, OSError, ValueError) as error:
        raise FileError(str(error)) from error


def snapshot(root: Path) -> dict:
    """Una fotografia della cartella: percorso → (quando, quanto)."""
    try:
        return {row["path"]: (row["mtime"], row["size"]) for row in tree(root) if not row["dir"]}
    except FileError:
        return {}


def differences(before: dict, after: dict) -> list[dict]:
    """Cosa e' cambiato fra due fotografie."""
    changes = []
    for path, state in after.items():
        if path not in before:
            changes.append({"path": path, "change": "creato"})
        elif before[path] != state:
            changes.append({"path": path, "change": "modificato"})
    for path in before:
        if path not in after:
            changes.append({"path": path, "change": "sparito"})
    return changes


class Watcher:
    """Guarda la cartella e avvisa la pagina quando qualcosa si muove."""

    def __init__(self, root_of, publish, interval: float = INTERVALLO) -> None:
        self.root_of = root_of  # funzione: ridice la cartella ogni volta
        self.publish = publish
        self.interval = interval
        self.running = False
        self._snapshot: dict = {}
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self._snapshot = snapshot(self.root_of())
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.running = False

    def once(self) -> list[dict]:
        """Un solo sguardo: usato dal ciclo e dai test."""
        fresh = snapshot(self.root_of())
        changes = differences(self._snapshot, fresh)
        self._snapshot = fresh
        if changes:
            self.publish({"kind": "fileChanged", "changes": changes[:50], "at": time.time()})
        return changes

    def _loop(self) -> None:
        while self.running:
            try:
                self.once()
            except Exception:  # noqa: BLE001 - un errore non ferma l'occhio
                pass
            time.sleep(self.interval)
