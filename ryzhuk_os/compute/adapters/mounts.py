"""Validazione dei mount e rilevazione capacità dei backend locali (Task 8).

La regola centrale: una cartella montata deve restare dentro una radice
autorizzata. Si valida il percorso risolto (niente escape via `..`, symlink o
junction) prima del lancio e di nuovo dentro l'ambiente. Qualsiasi deviazione
è negata in modo esplicito.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable


class MountValidationError(RuntimeError):
    """Un percorso montato fuori dalle radici autorizzate."""


def authorize_mount(
    requested: str,
    authorized_roots: tuple[str, ...],
    resolve: Callable[[str], str] | None = None,
) -> str:
    """Valida ``requested`` dentro ``authorized_roots``; ritorna il percorso risolto.

    ``resolve`` è iniettabile nei test per simulare symlink/junction; di default
    usa ``Path.resolve`` (che attraversa davvero i link su questo filesystem).
    """
    if not requested:
        raise MountValidationError("percorso vuoto")
    resolver = resolve or (lambda value: str(Path(value).resolve()))
    resolved = resolver(requested)
    resolved_path = Path(resolved)
    for root in authorized_roots:
        root_path = Path(resolver(root))
        try:
            resolved_path.relative_to(root_path)
            return resolved
        except ValueError:
            continue
    raise MountValidationError(
        f"escape fuori dalle radici autorizzate: {requested} -> {resolved}"
    )


def validate_inside(requested: str, authorized_roots: tuple[str, ...]) -> str:
    """La stessa validazione ripetuta dentro l'ambiente (difesa in profondità)."""
    return authorize_mount(requested, authorized_roots)


def detect_backend(kind: str, exists: Callable[[str], bool] | None = None) -> str:
    """Stato reale di un backend locale: available / unavailable / unknown.

    ``exists`` simula la presenza di un eseguibile (docker, wsl.exe, ecc.).
    """
    probe = exists or (lambda candidate: False)
    if kind == "host":
        return "available"  # l'host locale c'è sempre
    if kind == "docker":
        return "available" if probe("docker") else "unavailable"
    if kind == "wsl":
        return "available" if probe("wsl.exe") else "unavailable"
    if kind == "windows_sandbox":
        return "available" if probe("WindowsSandbox.exe") else "unavailable"
    return "unknown"
