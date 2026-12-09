"""Un recinto piu' stretto: esegue i comandi dentro Docker, quando c'e'.

La shell recintata di tools.py gia' limita a un comando per riga, senza
concatenazioni ne' ridirezioni. Docker aggiunge un secondo recinto: il comando
gira in un contenitore usa-e-getta, senza rete, con la cartella di lavoro
montata e il resto del filesystem effimero. Se Docker non e' installato (o il
demone non risponde), si torna al recinto di prima: un recinto che non parte
non deve fermare il lavoro.
"""

from __future__ import annotations

import shutil
import subprocess
import time

IMAGE = "python:3.12-slim"  # leggera, comune, ha gia' python per gli script
NETWORK = "none"  # nessuna rete: il contenitore non parla con fuori
CHECK_TTL = 30.0  # il demone si ricontrolla ogni mezzo minuto

_checked_at = 0.0
_checked_ready = False


class SandboxUnavailable(RuntimeError):
    """L'isolamento richiesto non e' disponibile: si rifiuta invece di degradare."""


def available() -> bool:
    """Docker e' installato e il demone risponde (ricontrollato ogni tanto).

    Controllare solo il binario non basta: Docker Desktop puo' essere installato
    ma spento, e allora ogni comando fallirebbe senza motivo. La verifica e'
    memorizzata per non interrogare il demone a ogni singolo comando.
    """
    global _checked_at, _checked_ready
    if shutil.which("docker") is None:
        return False
    now = time.monotonic()
    if now - _checked_at > CHECK_TTL:
        try:
            done = subprocess.run(
                ["docker", "version", "--format", "{{.Server.Version}}"],
                capture_output=True,
                timeout=5,
            )
            _checked_ready = done.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _checked_ready = False
        _checked_at = now
    return _checked_ready


def wrap(
    parts: list[str], cwd: str, strict: bool = False, interactive: bool = False
) -> list[str] | None:
    """Il comando dentro Docker, o None se Docker non e' disponibile.

    La cartella di lavoro viene montata in /work: l'agente continua a vedere i
    suoi file, ma il processo gira in un contenitore che sparisce appena finisce
    e non ha rete. Sul demone di Windows il percorso col drive viene convertito
    da Docker stesso.

    Con `strict=True` un plugin non fidato viene rifiutato (fail-closed) invece
    di degradare al recinto di sola shell: l'isolamento e' una precondizione,
    non un'opzione (criterio 19).

    `interactive=True` tiene aperto l'ingresso del contenitore (`-i`): serve a
    chi manda il prompt su stdin o scrive comandi in una shell che resta su.
    """
    if not available():
        if strict:
            raise SandboxUnavailable("Docker is unavailable and strict isolation is required")
        return None
    return [
        "docker",
        "run",
        "--rm",
        *(["-i"] if interactive else []),
        f"--network={NETWORK}",
        "-w",
        "/work",
        "-v",
        f"{cwd}:/work",
        IMAGE,
    ] + list(parts)
