"""Avvio di un programma esterno per un ponte P: JSON su stdout, errori tipizzati (S05).

Un ponte (Weave oggi, ccusage con S17) chiede a questo modulo di far girare un
programma e di tradurre ogni esito in una `BridgeResponse`:

- niente shell, niente stdin, finestra nascosta su Windows;
- un ambiente ridotto: le chiavi e i token della plancia non arrivano al
  programma esterno (passano solo le variabili di sistema elencate sotto);
- un tempo massimo, oltre il quale il programma e' fermato (`timeout`);
- un'uscita fuori da quelle ammesse diventa `failed`, con la prima riga di
  stderr; un'uscita che non e' un oggetto JSON diventa `invalid_output`.

Permessi, quarantena e breaker non sono qui: li controlla il ponte prima di
chiamare `run_program` (vedi `weave_bridge.py`).
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Sequence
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


def _spawn(argv: Sequence[str], *, cwd: Path | None, timeout: float, extra_env: dict | None):
    return subprocess.run(
        list(argv),
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        cwd=str(cwd) if cwd else None,
        env=program_environment(extra_env),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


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
    if len(stdout) > MAX_OUTPUT_BYTES:
        return BridgeResponse.failure(
            request, INVALID_OUTPUT, f"{label} ha risposto con un testo troppo lungo"
        )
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
