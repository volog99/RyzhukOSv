"""Avvio di un programma esterno per un ponte P: JSON su stdout, errori tipizzati (S05).

Un ponte (Weave oggi, ccusage con S17) chiede a questo modulo di far girare un
programma e di tradurre ogni esito in una `BridgeResponse`:

- niente shell, niente stdin, finestra nascosta su Windows;
- un ambiente ridotto: le chiavi e i token della plancia non arrivano al
  programma esterno (passano solo le variabili di sistema elencate sotto);
- un tempo massimo, oltre il quale il programma e' fermato (`timeout`);
- un'uscita letta a blocchi fino a `MAX_OUTPUT_BYTES`: oltre, il programma e'
  fermato e la risposta e' `invalid_output` (niente risposte enormi in memoria);
- un'uscita fuori da quelle ammesse diventa `failed`, con la prima riga di
  stderr; un'uscita che non e' un oggetto JSON diventa `invalid_output`.

Permessi, quarantena e breaker non sono qui: li controlla il ponte prima di
chiamare `run_program` (vedi `weave_bridge.py`).
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .contracts.bridge import (
    FAILED,
    INVALID_OUTPUT,
    NOT_INSTALLED,
    TIMEOUT,
    BridgeRequest,
    BridgeResponse,
)

# Solo cio' che serve a un programma per partire: percorsi, cartelle
# temporanee e lingua. Mai chiavi, token o variabili della plancia.
PASSED_ENVIRONMENT = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "TMPDIR",
    "HOME",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
)
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
STDERR_CHARS = 300
STDERR_KEPT_BYTES = 64 * 1024
CHUNK_BYTES = 64 * 1024
READER_JOIN_SECONDS = 5.0
VERSION_TIMEOUT_SECONDS = 10.0


def program_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    """L'ambiente del programma esterno: solo le variabili di sistema ammesse."""
    environment = {name: os.environ[name] for name in PASSED_ENVIRONMENT if name in os.environ}
    environment.update(extra or {})
    return environment


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()[:STDERR_CHARS]
    return ""


@dataclass
class _Finished:
    returncode: int
    stdout: bytes
    stderr: bytes
    too_long: bool


def _drain(stream, limit: int, kept: list, on_overflow=None) -> None:
    """Legge a blocchi e tiene al massimo `limit` byte; il resto si scarta.

    Si continua a leggere fino alla fine anche oltre il limite, cosi' il
    programma non resta bloccato su una pipe piena.
    """
    size = 0
    overflowed = False
    try:
        while True:
            chunk = stream.read1(CHUNK_BYTES)
            if not chunk:
                return
            if size + len(chunk) > limit:
                kept.append(chunk[: max(0, limit - size)])
                size = limit
                if not overflowed:
                    overflowed = True
                    if on_overflow is not None:
                        on_overflow()
                continue
            kept.append(chunk)
            size += len(chunk)
    except (OSError, ValueError):
        return
    finally:
        stream.close()


def _spawn(argv: Sequence[str], *, cwd: Path | None, timeout: float, extra_env: dict | None):
    """Avvia, legge stdout e stderr con un limite e aspetta al massimo `timeout`.

    Alza `OSError` se il programma non parte e `subprocess.TimeoutExpired` se
    non finisce in tempo (dopo averlo fermato).
    """
    process = subprocess.Popen(
        list(argv),
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(cwd) if cwd else None,
        env=program_environment(extra_env),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    limit = MAX_OUTPUT_BYTES
    too_long = threading.Event()

    def stop_for_overflow() -> None:
        too_long.set()
        process.kill()

    out: list = []
    err: list = []
    readers = [
        threading.Thread(
            target=_drain, args=(process.stdout, limit + 1, out, stop_for_overflow), daemon=True
        ),
        threading.Thread(target=_drain, args=(process.stderr, STDERR_KEPT_BYTES, err), daemon=True),
    ]
    for reader in readers:
        reader.start()
    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise
    finally:
        # Un nipote che tiene aperta la pipe non deve bloccare la plancia.
        for reader in readers:
            reader.join(READER_JOIN_SECONDS)
    return _Finished(returncode, b"".join(out), b"".join(err), too_long.is_set())


def run_program(
    argv: Sequence[str],
    request: BridgeRequest,
    *,
    label: str,
    cwd: Path | None = None,
    ok_exit_codes: Sequence[int] = (0,),
    extra_env: dict[str, str] | None = None,
) -> BridgeResponse:
    """Fa girare il programma e traduce l'esito; non alza eccezioni per il programma."""
    try:
        done = _spawn(argv, cwd=cwd, timeout=request.timeout_seconds, extra_env=extra_env)
    except subprocess.TimeoutExpired:
        return BridgeResponse.failure(
            request,
            TIMEOUT,
            f"{label} non ha risposto entro {request.timeout_seconds:g} secondi"
            " ed e' stato fermato",
        )
    except OSError:
        return BridgeResponse.failure(
            request, NOT_INSTALLED, f"{label} non e' installato o non si avvia su questo PC"
        )
    if done.too_long:
        return BridgeResponse.failure(
            request, INVALID_OUTPUT, f"{label} ha risposto con un testo troppo lungo"
        )
    stderr = done.stderr.decode("utf-8", errors="replace") if done.stderr else ""
    if done.returncode not in tuple(ok_exit_codes):
        reason = _first_line(stderr)
        message = f"{label} si e' fermato con il codice {done.returncode}"
        return BridgeResponse.failure(
            request,
            FAILED,
            message + (": " + reason if reason else ""),
            exit_code=done.returncode,
        )
    stdout = done.stdout or b""
    try:
        result = json.loads(
            stdout.decode("utf-8"),
            parse_constant=_refuse_constant,
        )
    except (UnicodeDecodeError, ValueError):
        result = None
    if not isinstance(result, dict):
        return BridgeResponse.failure(
            request,
            INVALID_OUTPUT,
            f"{label} non ha risposto con un oggetto JSON",
            exit_code=done.returncode,
        )
    return BridgeResponse(
        request_id=request.request_id,
        bridge=request.bridge,
        ok=True,
        result=result,
        exit_code=done.returncode,
    )


def _refuse_constant(name: str):
    raise ValueError("valore JSON non ammesso: " + name)


def program_version(argv: Sequence[str], *, extra_env: dict[str, str] | None = None) -> str | None:
    """La riga di `--version`, oppure None se il programma non parte o non risponde."""
    try:
        done = _spawn(
            [*argv, "--version"], cwd=None, timeout=VERSION_TIMEOUT_SECONDS, extra_env=extra_env
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return _first_line((done.stdout or b"").decode("utf-8", errors="replace"))
