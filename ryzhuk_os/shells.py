"""Catalogo delle shell presenti sull'host (spec ambienti-sessioni 6.1 a).

Rileva le shell con `shutil.which` (iniettabile: i test usano un finto) e
sceglie quella chiesta per id. Senza id vale il default di oggi,
`terminal.default_shell()`: `COMSPEC` su Windows, `SHELL` o `/bin/bash` su
POSIX. Non avvia nulla: dice solo quale comando lanciare, quale a capo mandare
e come uscire.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import shutil
from dataclasses import dataclass
from typing import Callable, Mapping, Optional

Which = Callable[[str], Optional[str]]

# Ordine fisso: e' anche l'ordine dell'elenco in plancia.
_WINDOWS_IDS = ("cmd", "powershell", "pwsh", "wsl", "gitbash")
_POSIX_IDS = ("bash", "zsh", "sh")

_LABELS = {
    "cmd": "Prompt dei comandi",
    "powershell": "Windows PowerShell",
    "pwsh": "PowerShell 7",
    "wsl": "WSL",
    "gitbash": "Git Bash",
    "bash": "Bash",
    "zsh": "Zsh",
    "sh": "sh",
    "default": "Shell di sistema",
}

# Le cartelle di sistema dove `bash.exe` e' il lanciatore di WSL, non Git Bash.
_WINDOWS_SYSTEM_DIRS = frozenset({"system32", "sysnative", "syswow64"})


class ShellError(ValueError):
    """La shell chiesta non si puo' usare; il messaggio e' per il capo."""


@dataclass(frozen=True)
class ShellInfo:
    """Una shell che si puo' aprire su questo computer."""

    id: str
    label: str
    argv: tuple[str, ...]
    newline: str  # ConPTY vuole CR (terminal.py, `_WinPty.write`); POSIX LF
    exit_command: str = "exit"

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "command": list(self.argv),
            "newline": self.newline,
            "exit": self.exit_command,
        }


def _is_windows(os_name: str | None) -> bool:
    return (os.name if os_name is None else os_name) == "nt"


def _env(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _in_windows_system_dir(path: str) -> bool:
    folder = ntpath.basename(ntpath.dirname(path)).lower()
    return folder in _WINDOWS_SYSTEM_DIRS


def _git_bash(which: Which, environ: Mapping[str, str]) -> str | None:
    """Il `bash.exe` di Git for Windows; mai quello di System32 (e' WSL)."""
    candidates: list[str] = []
    for key in ("ProgramFiles", "ProgramW6432"):
        root = (environ.get(key) or "").strip()
        if root:
            candidates.append(ntpath.join(root, "Git", "bin", "bash.exe"))
    local = (environ.get("LOCALAPPDATA") or "").strip()
    if local:
        candidates.append(ntpath.join(local, "Programs", "Git", "bin", "bash.exe"))
    # Risalendo da git.exe (`Git\cmd`, `Git\bin`, `Git\mingw64\bin`) si trova `Git\bin`.
    git = which("git.exe") or which("git")
    if git and not _in_windows_system_dir(git):
        folder = ntpath.dirname(git)
        for _ in range(3):
            candidates.append(ntpath.join(folder, "bin", "bash.exe"))
            parent = ntpath.dirname(folder)
            if parent == folder:
                break
            folder = parent
    for candidate in candidates:
        found = which(candidate)
        if found and not _in_windows_system_dir(found):
            return found
    return None


def _windows(which: Which, environ: Mapping[str, str]) -> list[ShellInfo]:
    found: list[ShellInfo] = []

    def add(shell_id: str, path: str | None, *extra: str) -> None:
        if path:
            found.append(ShellInfo(shell_id, _LABELS[shell_id], (path, *extra), "\r"))

    comspec = (environ.get("COMSPEC") or "").strip()
    add("cmd", which(comspec) if comspec else which("cmd.exe"))
    add("powershell", which("powershell.exe"), "-NoLogo")
    add("pwsh", which("pwsh.exe"), "-NoLogo")
    add("wsl", which("wsl.exe"))
    add("gitbash", _git_bash(which, environ))
    return found


def _posix(which: Which) -> list[ShellInfo]:
    found: list[ShellInfo] = []
    for shell_id in _POSIX_IDS:
        path = which(shell_id)
        if path:
            found.append(ShellInfo(shell_id, _LABELS[shell_id], (path,), "\n"))
    return found


def catalog(
    which: Which = shutil.which,
    *,
    os_name: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> list[ShellInfo]:
    """Le shell presenti sull'host, nell'ordine fisso della piattaforma."""
    if _is_windows(os_name):
        return _windows(which, _env(environ))
    return _posix(which)


def _default(os_name: str | None, environ: Mapping[str, str]) -> ShellInfo:
    """Lo stesso default di `terminal.default_shell()`, letto dall'ambiente dato."""
    if _is_windows(os_name):
        path = (environ.get("COMSPEC") or "").strip() or "cmd.exe"
        return ShellInfo("cmd", _LABELS["cmd"], (path,), "\r")
    path = (environ.get("SHELL") or "").strip() or "/bin/bash"
    name = posixpath.basename(path)
    shell_id = name if name in _POSIX_IDS else "default"
    return ShellInfo(shell_id, _LABELS[shell_id], (path,), "\n")


def _present_text(found: list[ShellInfo]) -> str:
    if not found:
        return "nessuna shell rilevata su questo computer"
    return "presenti: " + ", ".join(shell.id for shell in found)


def resolve(
    shell_id: str | None,
    *,
    which: Which = shutil.which,
    os_name: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> ShellInfo:
    """La shell scelta per id; senza id (o vuoto) il default dell'host."""
    env = _env(environ)
    if shell_id is None or (isinstance(shell_id, str) and not shell_id.strip()):
        return _default(os_name, env)
    if not isinstance(shell_id, str):
        raise ShellError("la shell va indicata con il suo nome, per esempio cmd o powershell")
    wanted = shell_id.strip().lower()
    found = catalog(which, os_name=os_name, environ=env)
    for shell in found:
        if shell.id == wanted:
            return shell
    known = _WINDOWS_IDS if _is_windows(os_name) else _POSIX_IDS
    shown = shell_id.strip()[:40]
    if wanted not in known:
        raise ShellError(f"shell «{shown}» sconosciuta; {_present_text(found)}")
    raise ShellError(
        f"la shell «{shown}» non e' presente su questo computer; {_present_text(found)}"
    )
