"""Chiave di riserva del vault (ADR-095 punto 3, T-010-OS).

Il vault del bundle di divisione (`division_bundle.VAULT_PATH`,
`data/division_bundle_vault.json`) sigilla la chiave privata Ed25519 di firma
con `ryzhuk_os.store.seal`/`unseal`: su Windows quello chiama direttamente
CryptProtectData/CryptUnprotectData (nessuna chiave persistita da noi - la
protegge il profilo utente di Windows), ma quando DPAPI non e' disponibile
ricade su una chiave Fernet che, oggi, sta in `data/fernet.key` - nella
STESSA cartella che protegge. Chi copia `data/` si porta via sia il segreto
sigillato sia la chiave per aprirlo.

Questo modulo e' la "chiave di riserva" dedicata al vault del bundle: sta
sempre FUORI da `data/`, e su Windows non e' mai in chiaro (avvolta a sua
volta con DPAPI). Non tocca `ryzhuk_os/store.py` (fuori perimetro T-010-OS,
usato da tutto il resto di Ryzhuk OS): serve solo `division_bundle.py`.

Formato su disco (un file, non-JSON, permessi 0600 dove il filesystem lo
supporta):

    b"dpapi:" + blob DPAPI di Windows sulla chiave Fernet grezza
    b"raw:"   + chiave Fernet grezza (Linux/macOS: nessun DPAPI, ripiego
                esplicito e documentato - MAI un silenzio)

`dpapi_func` e' iniettabile (stessa forma di `ryzhuk_os.store._dpapi`:
`(data: bytes, unprotect: bool) -> bytes | None`, `None` = "DPAPI non
disponibile qui") cosi' i test su Linux possono simulare DPAPI con un doppio
di prova senza toccare la macchina reale, e su Windows la stessa funzione usa
quella vera.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path
from typing import Callable

# Non un secondo servizio autorevole per "secrets" (Engineering Fabric 01A,
# tests/test_architecture.py): questo modulo estende la protezione gia'
# autorevole di ryzhuk_os.vault/ryzhuk_os.store per il solo vault del bundle
# di divisione - nessun `__authoritative_service__` qui.

DpapiFunc = Callable[[bytes, bool], "bytes | None"]


class VaultKeyError(RuntimeError):
    """Errore esplicito (ADR-095 punto 3): mai un vault vuoto nuovo che
    sovrascrive in silenzio dei segreti esistenti - se la chiave di riserva
    non si puo' leggere o verificare, si solleva e basta."""


def dpapi(data: bytes, unprotect: bool) -> bytes | None:
    """DPAPI di Windows via ctypes su `crypt32.dll`; `None` altrove o se fallisce.

    Stessa implementazione di `ryzhuk_os.store._dpapi` (nessuna dipendenza
    nuova): duplicata qui invece di importata per non introdurre una
    dipendenza da `store.py`, fuori perimetro per T-010-OS.
    """
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        source = BLOB(
            len(data), ctypes.cast(ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_char))
        )
        result = BLOB()
        crypt = ctypes.windll.crypt32
        call = crypt.CryptUnprotectData if unprotect else crypt.CryptProtectData
        if not call(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
            return None
        try:
            return ctypes.string_at(result.pbData, result.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(result.pbData)
    except Exception:  # noqa: BLE001 - qualunque errore vale "DPAPI non qui"
        return None


def _user_config_dir() -> Path:
    """Cartella di configurazione dell'utente corrente, fuori dal repository
    (quindi fuori da `data/`, che sta dentro il repository)."""
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "RyzhukOS"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "RyzhukOS"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "ryzhukos"


def default_key_path() -> Path:
    """Percorso di default della chiave di riserva del vault: sempre fuori da
    `data/`, indipendentemente dalla piattaforma."""
    return _user_config_dir() / "division_bundle_vault_key.bin"


def protection_label(dpapi_func: DpapiFunc = dpapi) -> str:
    """Cosa la piattaforma puo' davvero promettere sulla chiave di riserva
    (mai un silenzio - questo e' cio' che finisce nei log/nel pannello)."""
    return (
        "DPAPI di Windows"
        if dpapi_func(b"probe", False) is not None
        else ("file locale fuori da data/, permessi 0600 (nessun DPAPI su questa piattaforma)")
    )


def _write_key_file(path: Path, raw_key: bytes, *, dpapi_func: DpapiFunc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    protected = dpapi_func(raw_key, False)
    payload = b"dpapi:" + protected if protected is not None else b"raw:" + raw_key
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(payload)
    try:
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)  # 0600: solo il proprietario
    except OSError:  # pragma: no cover - filesystem senza permessi POSIX
        pass
    os.replace(tmp, path)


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
        "formato della chiave di riserva del vault non riconosciuto (file corrotto?): " + str(path)
    )


def ensure_vault_key(
    *,
    key_path: Path | None = None,
    legacy_path: Path | None = None,
    dpapi_func: DpapiFunc = dpapi,
) -> bytes:
    """La chiave Fernet di riserva del vault: letta dalla posizione corrente,
    migrata da `legacy_path` (chiave in chiaro dentro `data/`) o generata da
    zero - mai in chiaro su Windows, sempre fuori da `data/`.

    Migrazione (nessuna perdita di segreti): se `key_path` non esiste ma
    `legacy_path` si', la vecchia chiave in chiaro viene letta, riscritta
    protetta nella nuova posizione, e RILETTA con successo prima che la
    vecchia copia venga rimossa. Se la rilettura non torna la stessa chiave,
    la vecchia copia resta intatta e si solleva `VaultKeyError`: mai una
    cancellazione non verificata.
    """
    path = key_path or default_key_path()
    if path.exists():
        return _read_key_file(path, dpapi_func=dpapi_func)

    if legacy_path is not None and legacy_path.exists():
        old_raw = legacy_path.read_bytes().strip()
        if not old_raw:
            raise VaultKeyError(
                "la vecchia chiave di riserva del vault e' vuota: " + str(legacy_path)
            )
        _write_key_file(path, old_raw, dpapi_func=dpapi_func)
        reread = _read_key_file(path, dpapi_func=dpapi_func)
        if reread != old_raw:
            raise VaultKeyError(
                "migrazione della chiave di riserva del vault non verificata (la rilettura non "
                "corrisponde): la vecchia copia resta intatta in " + str(legacy_path)
            )
        try:
            legacy_path.unlink()
        except OSError:  # pragma: no cover - rimozione best-effort
            pass
        return reread

    from cryptography.fernet import Fernet

    fresh = Fernet.generate_key()
    _write_key_file(path, fresh, dpapi_func=dpapi_func)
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
    key = ensure_vault_key(key_path=key_path, legacy_path=legacy_path, dpapi_func=dpapi_func)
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
        key = ensure_vault_key(key_path=key_path, legacy_path=legacy_path, dpapi_func=dpapi_func)
        from cryptography.fernet import Fernet, InvalidToken

        try:
            return Fernet(key).decrypt(stored[len("fernet:") :].encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise VaultKeyError(
                "impossibile decifrare il segreto del vault: dato corrotto o chiave di riserva "
                "cambiata"
            ) from exc
    raise VaultKeyError("formato di sigillo del vault non riconosciuto")
