"""Esecutore dei controlli del Live Workspace (SPEC 003 §4.7; SPEC 002 §12.5 e §12.6).

La prova la produce solo il gateway: chi propone sceglie *quali* controlli (per nome,
da un elenco fisso deciso da chi costruisce il Workspace), mai il comando e mai l'esito.
I comandi girano in una cartella temporanea con la sola vista del candidato, con
ambiente ripulito (niente chiavi, token o credenziali), tempo massimo e output limitato.

Limite dichiarato: la rete NON e' bloccata dal sistema operativo; si toglie solo
l'ambiente (proxy, chiavi). L'isolamento vero della rete e' lavoro di S16a.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

MAX_LOG_BYTES = 20_000
DEFAULT_TIMEOUT = 60.0
_KEEP_ENV = ("PATH", "SYSTEMROOT", "COMSPEC", "PATHEXT", "LANG", "LC_ALL")

# Runner = (argv, cartella, ambiente, secondi) -> (codice di uscita, testo del log)
Runner = Callable[[Sequence[str], Path, Mapping[str, str], float], "tuple[int, str]"]


@dataclass(frozen=True)
class GateCommand:
    """Un controllo con nome fisso: l'argv non lo sceglie chi propone."""

    name: str
    argv: tuple[str, ...]
    timeout: float = DEFAULT_TIMEOUT


def clean_environment(home: Path) -> dict[str, str]:
    """Ambiente minimo: solo cio' che serve a far partire un programma. Nessun segreto."""
    env = {key: os.environ[key] for key in _KEEP_ENV if key in os.environ}
    temp = str(home)
    env.update(
        HOME=temp,
        USERPROFILE=temp,
        TEMP=temp,
        TMP=temp,
        TMPDIR=temp,
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONIOENCODING="utf-8",
        NO_PROXY="*",
        no_proxy="*",
        CI="1",
    )
    return env


def subprocess_runner(
    argv: Sequence[str], cwd: Path, env: Mapping[str, str], timeout: float
) -> tuple[int, str]:
    """Esegue senza shell, con tempo massimo e log limitato. Un blocco e' un fallimento, non un errore."""
    try:
        done = subprocess.run(  # noqa: S603 - argv fisso scelto da chi costruisce il Workspace
            list(argv),
            cwd=str(cwd),
            env=dict(env),
            capture_output=True,
            timeout=timeout,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return 124, "tempo massimo superato"
    except OSError:
        return 127, "il comando non si e' potuto avviare"
    text = (done.stdout + done.stderr).decode("utf-8", "replace")
    return done.returncode, text[-MAX_LOG_BYTES:]


def run_in_view(
    command: GateCommand, files: dict[str, tuple[bytes, bool]], runner: Runner
) -> tuple[bool, str]:
    """Materializza il candidato in una cartella a parte e lancia il controllo."""
    from .weave_live_fs import materialize

    with tempfile.TemporaryDirectory(prefix="weave-verify-") as tmp:
        view = materialize(files, Path(tmp) / "vista")
        home = Path(tmp) / "casa"
        home.mkdir()
        code, log = runner(command.argv, view, clean_environment(home), command.timeout)
    return code == 0, log
