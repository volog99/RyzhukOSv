"""Chiave di riserva del vault (ADR-095 punto 3, T-010-OS; corrette OS-1/2/3/7
dopo la revisione di sicurezza indipendente).

Il vault del bundle di divisione (`division_bundle.VAULT_PATH`,
`data/division_bundle_vault.json`) sigilla la chiave privata Ed25519 di firma
con `ryzhuk_os.store.seal`/`unseal`: su Windows quello chiama direttamente
CryptProtectData/CryptUnprotectData (nessuna chiave persistita da noi - la
protegge il profilo utente di Windows), ma quando DPAPI non e' disponibile
ricade su una chiave Fernet che, oggi, sta in `data/fernet.key` - nella
STESSA cartella che protegge. Chi copia `data/` si porta via sia il segreto
sigillato sia la chiave per aprirlo.

Questo modulo e' la "chiave di riserva" dedicata al vault del bundle: sta
sempre FUORI da `data/` (e fuori dal repository), e su Windows non e' MAI in
chiaro - un fallimento di DPAPI la' e' un errore esplicito, mai un ripiego
"raw:" (OS-3). Non tocca `ryzhuk_os/store.py` (fuori perimetro T-010-OS,
usato da tutto il resto di Ryzhuk OS): serve solo `division_bundle.py`.

Formato su disco (un file, non-JSON, permessi 0600):

    b"dpapi:" + blob DPAPI di Windows sulla chiave Fernet grezza
    b"raw:"   + chiave Fernet grezza (SOLO fuori da Windows: ripiego
                esplicito e documentato quando DPAPI non c'e' - MAI un
                silenzio, e MAI su `sys.platform` che inizia per "win")

`dpapi_func` e' iniettabile (stessa forma di `ryzhuk_os.store._dpapi`:
`(data: bytes, unprotect: bool) -> bytes | None`, `None` = "DPAPI non
disponibile o fallita") cosi' i test su Linux possono simulare DPAPI (e
simulare Windows con `monkeypatch.setattr(vault_key.sys, "platform", ...)`)
senza toccare la macchina reale, e su Windows la stessa funzione usa quella
vera.

Concorrenza (OS-1): la creazione/lettura della chiave e' protetta da un file
lock multipiattaforma (`locked`) - `msvcrt.locking` su Windows, `fcntl.flock`
altrove - PIU' una creazione esclusiva (`os.O_CREAT | os.O_EXCL`) come difesa
in profondita': chi perde la gara per creare il file rilegge quello di chi
l'ha vinta invece di corromperlo. `division_bundle.ensure_keypair` e
`_reseal_vault` usano lo stesso lock (sullo stesso percorso del vault) per lo
stesso motivo.

Rotazione (OS-7, punto aperto): un vecchio backup/copia di `data/` fatto
prima di una migrazione (o della prima installazione di questo modulo)
continua a contenere, cifrata con la chiave di riserva CONDIVISA di
`ryzhuk_os.store` (`data/fernet.key`, se mai esistita), lo stesso segreto
sigillato - questo modulo non cancella ne' ruota quella chiave condivisa (non
e' sua: la usano anche altri segreti fuori dal nostro perimetro), quindi un
backup vecchio resta leggibile con la chiave di allora. Ruotare la chiave
privata Ed25519 stessa (revocarla e generarne una nuova) resta un punto
aperto, fuori perimetro per T-010-OS.
"""

from __future__ import annotations

import contextlib
import os
import stat
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Iterator

# Non un secondo servizio autorevole per "secrets" (Engineering Fabric 01A,
# tests/test_architecture.py): questo modulo estende la protezione gia'
# autorevole di ryzhuk_os.vault/ryzhuk_os.store per il solo vault del bundle
# di divisione - nessun `__authoritative_service__` qui.

DpapiFunc = Callable[[bytes, bool], "bytes | None"]

# Stessa cartella di division_bundle.ROOT (ryzhuk_os/vault_key.py e
# ryzhuk_os/division_bundle.py sono nello stesso pacchetto), calcolata qui
# senza importare division_bundle: importarlo creerebbe un ciclo, dato che
# division_bundle importa questo modulo.
_REPO_ROOT = Path(__file__).resolve().parents[1]

CRYPTPROTECT_UI_FORBIDDEN = 0x1  # mai un popup DPAPI: processo non interattivo


class VaultKeyError(RuntimeError):
    """Errore esplicito (ADR-095 punto 3): mai un vault vuoto nuovo che
    sovrascrive in silenzio dei segreti esistenti - se la chiave di riserva
    non si puo' leggere, verificare o proteggere, si solleva e basta."""


def dpapi(data: bytes, unprotect: bool) -> bytes | None:
    """DPAPI di Windows via ctypes su `crypt32.dll`; `None` altrove o se fallisce.

    Stessa implementazione di `ryzhuk_os.store._dpapi` (nessuna dipendenza
    nuova): duplicata qui invece di importata per non introdurre una
    dipendenza da `store.py`, fuori perimetro per T-010-OS. `argtypes`/
    `restype` sono impostati esplicitamente (non lasciati al default `int`
    di ctypes, che su una firma con puntatori a struct puo' troncare/
    interpretare male il risultato su Python moderni) e
    `CRYPTPROTECT_UI_FORBIDDEN` evita che un processo non interattivo resti
    bloccato su un popup di Windows.
    """
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [
                ("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        # Istanze PRIVATE delle DLL (WinDLL, non ctypes.windll condiviso): gli
        # argtypes impostati qui non devono cambiare le stesse funzioni usate
        # da altri moduli (store.py, assistant_proxy.py) con le loro strutture,
        # altrimenti le loro chiamate falliscono con ArgumentError (visto sul
        # PC).
        crypt = ctypes.WinDLL("crypt32.dll")
        crypt.CryptProtectData.argtypes = [
            ctypes.POINTER(BLOB),
            wintypes.LPCWSTR,
            ctypes.POINTER(BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(BLOB),
        ]
        crypt.CryptProtectData.restype = wintypes.BOOL
        crypt.CryptUnprotectData.argtypes = [
            ctypes.POINTER(BLOB),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(BLOB),
        ]
        crypt.CryptUnprotectData.restype = wintypes.BOOL
        kernel32 = ctypes.WinDLL("kernel32.dll")
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p

        source = BLOB(
            len(data),
            ctypes.cast(
                ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_char)
            ),
        )
        result = BLOB()
        call = crypt.CryptUnprotectData if unprotect else crypt.CryptProtectData
        ok = call(
            ctypes.byref(source),
            None,
            None,
            None,
            None,
            CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(result),
        )
        if not ok:
            return None
        try:
            return ctypes.string_at(result.pbData, result.cbData)
        finally:
            kernel32.LocalFree(result.pbData)
    except Exception:  # noqa: BLE001 - qualunque errore vale "DPAPI non qui"
        return None


def _user_config_dir() -> Path:
    """Cartella di configurazione dell'utente corrente, sempre un percorso
    assoluto fuori dal repository (quindi fuori da `data/`). Una
    `XDG_CONFIG_HOME` RELATIVA viene ignorata (OS-7): potrebbe risolversi
    dentro la cartella di lavoro corrente, cioe' dentro il repository."""
    if sys.platform.startswith("win"):
        base = (
            os.environ.get("LOCALAPPDATA")
            or os.environ.get("APPDATA")
            or str(Path.home())
        )
        return Path(base) / "RyzhukOS"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "RyzhukOS"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else (Path.home() / ".config")
    return base / "ryzhukos"


def default_key_path() -> Path:
    """Percorso di default della chiave di riserva del vault: sempre fuori da
    `data/` e fuori dal repository (OS-7: verificato, non solo sperato)."""
    path = _user_config_dir() / "division_bundle_vault_key.bin"
    resolved = path.resolve()
    if resolved == _REPO_ROOT or _REPO_ROOT in resolved.parents:
        raise VaultKeyError(
            "la posizione di default della chiave di riserva del vault risolverebbe dentro "
            f"il repository ({_REPO_ROOT}): rifiutato (ADR-095 punto 3, sempre fuori da data/)"
        )
    return path


def protection_label(dpapi_func: DpapiFunc = dpapi) -> str:
    """Cosa la piattaforma puo' davvero promettere sulla chiave di riserva
    (mai un silenzio - questo e' cio' che finisce nei log/nel pannello)."""
    return (
        "DPAPI di Windows"
        if dpapi_func(b"probe", False) is not None
        else "file locale fuori da data/, permessi 0600 (nessun DPAPI su questa piattaforma)"
    )


# ------------------------------------------------------------------ lock


# Lock tra processi sul file `.lock` accanto alla chiave: msvcrt su Windows,
# fcntl altrove. Definiti per piattaforma (sys.platform) cosi' mypy verifica
# entrambi i rami con `--platform win32` e senza.
if sys.platform == "win32":
    import msvcrt

    def _lock_fd(fd: int) -> None:
        # LK_NBLCK in un ciclo breve, non LK_LOCK: LK_LOCK riprova solo dopo
        # 1 secondo per tentativo, e sotto contesa bloccava per secondi (visto
        # sul PC: 200 prove concorrenti ferme per minuti). Windows blocca anche
        # oltre la fine del file, quindi non serve scriverci prima.
        while True:
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                time.sleep(0.005)

    def _unlock_fd(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock_fd(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX)

    def _unlock_fd(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def locked(path: Path) -> Iterator[None]:
    """Lock multipiattaforma fra processi (e fra thread dello stesso
    processo: ogni `open()` separato ottiene una propria `flock`/lock di
    Windows, quindi il secondo chiamante attende comunque) sul file di lock
    accanto a `path` - MAI sul file protetto stesso, cosi' leggerlo non
    richiede il lock (OS-1: 0 vault illeggibili sotto concorrenza)."""
    # Il meccanismo di lock (`_lock_fd`) e' scelto all'import sulla piattaforma
    # REALE: un `sys.platform` finto impostato dai test per il ramo DPAPI/win32
    # (OS-3) non lo cambia.
    lock_path = path.with_name(path.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(lock_path.parent, 0o700)
    except OSError:  # pragma: no cover - filesystem senza permessi POSIX
        pass
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        _lock_fd(fd)
        yield
    finally:
        try:
            _unlock_fd(fd)
        finally:
            os.close(fd)


# ------------------------------------------------------------------ I/O


def _ensure_dir_0700(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    try:
        # OS-2: cartella 0700, non l'umask di sistema
        os.chmod(directory, 0o700)
    except OSError:  # pragma: no cover - filesystem senza permessi POSIX
        pass


def atomic_write_bytes(path: Path, payload: bytes, *, mode: int = 0o600) -> None:
    """Scrittura atomica generica (OS-2), riusata da `division_bundle.py` per
    il file del vault stesso e da `server.py` per il bundle esportato: un
    temporaneo con nome univoco creato 0600 via `os.open`, scritto e
    sincronizzato per intero, poi `os.replace` - un errore fra la scrittura
    del temporaneo e il replace lascia il file originale (se c'era) intatto
    e leggibile, perche' non viene mai toccato prima del replace finale."""
    _ensure_dir_0700(path.parent)
    tmp = path.with_name(
        f"{path.name}.{os.getpid()}-{threading.get_ident()}-{uuid.uuid4().hex[:8]}.tmp"
    )
    fd = os.open(str(tmp), os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    os.replace(tmp, path)
    try:
        os.chmod(path, mode)
    except OSError:  # pragma: no cover - filesystem senza permessi POSIX
        pass


def _payload_for(raw_key: bytes, *, dpapi_func: DpapiFunc) -> bytes:
    """Il contenuto da scrivere su disco per `raw_key`: DPAPI quando
    disponibile, altrimenti "raw:" - MA MAI su Windows (OS-3): la' un
    fallimento di DPAPI e' un errore esplicito, non un ripiego in chiaro."""
    protected = dpapi_func(raw_key, False)
    if protected is not None:
        return b"dpapi:" + protected
    if sys.platform.startswith("win"):
        raise VaultKeyError(
            "DPAPI non disponibile su Windows: rifiuto di scrivere la chiave di riserva del "
            "vault in chiaro (nessun ripiego 'raw:' e' mai ammesso su questa piattaforma)"
        )
    return b"raw:" + raw_key


def _atomic_write_new(path: Path, payload: bytes) -> bool:
    """Scrive `payload` in `path`, SOLO se `path` non esiste ancora
    (OS-1/OS-2): temporaneo con nome univoco creato 0600 via `os.open`,
    `fsync`, poi la creazione esclusiva di `path` stesso (`O_CREAT|O_EXCL`)
    reclama atomicamente il nome - se la si perde (qualcun altro l'ha gia'
    creato), il temporaneo viene scartato e si torna `False`: chi ha
    chiamato rilegge il file di chi ha vinto invece di sovrascriverlo.
    Se `path` esiste gia' viene sostituito con `os.replace` (atomico) solo
    dopo che il temporaneo e' stato scritto e sincronizzato per intero -
    un errore fra la scrittura del temporaneo e il replace lascia il file
    originale, se c'era, intatto e leggibile (OS-2)."""
    _ensure_dir_0700(path.parent)
    tmp = path.with_name(
        f"{path.name}.{os.getpid()}-{threading.get_ident()}-{uuid.uuid4().hex[:8]}.tmp"
    )
    fd = os.open(str(tmp), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    if not path.exists():
        try:
            claim_fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(claim_fd)
        except FileExistsError:
            with contextlib.suppress(OSError):
                tmp.unlink()
            return False
    os.replace(tmp, path)
    try:
        # 0600, indipendente dall'umask
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:  # pragma: no cover - filesystem senza permessi POSIX
        pass
    return True


def _read_key_file(path: Path, *, dpapi_func: DpapiFunc) -> bytes:
    raw = path.read_bytes()
    if raw.startswith(b"dpapi:"):
        result = dpapi_func(raw[len(b"dpapi:") :], True)
        if result is None:
            raise VaultKeyError(
                "impossibile decifrare la chiave di riserva del vault con DPAPI "
                "(profilo Windows diverso da quello che l'ha sigillata, o non caricato): "
                + str(path)
            )
        return result
    if raw.startswith(b"raw:"):
        return raw[len(b"raw:") :]
    raise VaultKeyError(
        "formato della chiave di riserva del vault non riconosciuto (file corrotto?): "
        + str(path)
    )


def ensure_vault_key(
    *,
    key_path: Path | None = None,
    legacy_path: Path | None = None,
    dpapi_func: DpapiFunc = dpapi,
) -> bytes:
    """La chiave Fernet di riserva del vault: letta dalla posizione corrente,
    migrata da `legacy_path` (chiave in chiaro dentro `data/`) o generata da
    zero - mai in chiaro su Windows, sempre fuori da `data/`, al riparo da
    corse fra thread/processi (OS-1: `locked`).

    Migrazione (OS-7: non distruttiva): se `key_path` non esiste ma
    `legacy_path` si', la vecchia chiave in chiaro viene letta e COPIATA
    (protetta) nella nuova posizione - la vecchia copia non viene MAI
    cancellata da qui: un backup precedente di `data/` resta leggibile con
    la chiave di allora (punto aperto di rotazione, vedi il docstring del
    modulo), ma questo modulo non ha ne' l'autorita' ne' la certezza che
    nient'altro dipenda ancora da quel file per cancellarlo in sicurezza.
    """
    path = key_path or default_key_path()
    with locked(path):
        if path.exists():
            return _read_key_file(path, dpapi_func=dpapi_func)

        if legacy_path is not None and legacy_path.exists():
            old_raw = legacy_path.read_bytes().strip()
            if not old_raw:
                raise VaultKeyError(
                    "la vecchia chiave di riserva del vault e' vuota: "
                    + str(legacy_path)
                )
            payload = _payload_for(old_raw, dpapi_func=dpapi_func)
            if not _atomic_write_new(path, payload):
                return _read_key_file(path, dpapi_func=dpapi_func)
            reread = _read_key_file(path, dpapi_func=dpapi_func)
            if reread != old_raw:
                raise VaultKeyError(
                    "migrazione della chiave di riserva del vault non verificata (la rilettura "
                    "non corrisponde): nessuna cancellazione, la vecchia copia resta in "
                    + str(legacy_path)
                )
            return reread

        from cryptography.fernet import Fernet

        fresh = Fernet.generate_key()
        payload = _payload_for(fresh, dpapi_func=dpapi_func)
        if not _atomic_write_new(path, payload):
            # Un altro thread/processo ha vinto la gara nel frattempo (difesa
            # in profondita': non dovrebbe succedere sotto lo stesso lock,
            # ma un filesystem che non supporta flock/msvcrt.locking in modo
            # affidabile - es. alcune condivisioni di rete - potrebbe farlo).
            return _read_key_file(path, dpapi_func=dpapi_func)
        return fresh


def seal(
    secret: str,
    *,
    key_path: Path | None = None,
    legacy_path: Path | None = None,
    dpapi_func: DpapiFunc = dpapi,
) -> str:
    """Sigilla `secret` per il vault del bundle: DPAPI diretto quando
    disponibile (nessuna chiave persistita), altrimenti la chiave di riserva
    Fernet fuori da `data/` (`ensure_vault_key`)."""
    raw = secret.encode("utf-8")
    protected = dpapi_func(raw, False)
    if protected is not None:
        import base64

        return "dpapi:" + base64.b64encode(protected).decode("ascii")
    key = ensure_vault_key(
        key_path=key_path, legacy_path=legacy_path, dpapi_func=dpapi_func
    )
    from cryptography.fernet import Fernet

    return "fernet:" + Fernet(key).encrypt(raw).decode("ascii")


def unseal(
    stored: str,
    *,
    key_path: Path | None = None,
    legacy_path: Path | None = None,
    dpapi_func: DpapiFunc = dpapi,
) -> str:
    """Dissigilla un valore scritto da `seal`. Un errore di decifratura e'
    sempre esplicito (`VaultKeyError`): mai un vuoto silenzioso che verrebbe
    scambiato per "nessun segreto"."""
    if stored.startswith("dpapi:"):
        import base64

        result = dpapi_func(base64.b64decode(stored[len("dpapi:") :]), True)
        if result is None:
            raise VaultKeyError(
                "impossibile decifrare con DPAPI: profilo Windows diverso da quello che ha "
                "sigillato il segreto, o non caricato"
            )
        return result.decode("utf-8")
    if stored.startswith("fernet:"):
        key = ensure_vault_key(
            key_path=key_path, legacy_path=legacy_path, dpapi_func=dpapi_func
        )
        from cryptography.fernet import Fernet, InvalidToken

        try:
            return (
                Fernet(key)
                .decrypt(stored[len("fernet:") :].encode("ascii"))
                .decode("utf-8")
            )
        except InvalidToken as exc:
            raise VaultKeyError(
                "impossibile decifrare il segreto del vault: dato corrotto o chiave di riserva "
                "cambiata"
            ) from exc
    raise VaultKeyError("formato di sigillo del vault non riconosciuto")
