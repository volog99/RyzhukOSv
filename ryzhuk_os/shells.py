"""Catalogo delle shell presenti sull'host (spec ambienti-sessioni 6.1 a).

Rileva le shell con `shutil.which` (iniettabile: i test usano un finto) e
sceglie quella chiesta per id. Senza id vale il default di
`terminal.default_shell()`: `COMSPEC` su Windows, `SHELL` o `/bin/bash` su
POSIX, ma solo se e' davvero presente. Non avvia nulla: dice solo quale comando
lanciare, quale a capo mandare e come uscire.

Sicurezza: `which` riceve solo percorsi assoluti, costruiti dalle cartelle
assolute del PATH. Con un nome nudo, su Windows, cercherebbe prima nella
cartella corrente (anche con `path=` su Python 3.10 e 3.11): un `pwsh.exe`
piantato li' diventerebbe una shell legittima. Ogni risultato non assoluto
si scarta comunque.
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


def _is_absolute(path: object, windows: bool) -> bool:
    """Assoluto davvero: su Windows con unita' o UNC (`C:x` e `\\x` non lo sono)."""
    if not isinstance(path, str) or not path:
        return False
    if windows:
        drive, _rest = ntpath.splitdrive(path)
        return bool(drive) and ntpath.isabs(path)
    return posixpath.isabs(path)


def _join(windows: bool, *parts: str) -> str:
    return ntpath.join(*parts) if windows else posixpath.join(*parts)


def _checked(which: Which, candidate: str, windows: bool) -> str | None:
    """Il file se esiste; solo percorsi assoluti in entrata e in uscita."""
    if not _is_absolute(candidate, windows):
        return None
    found = which(candidate)
    return found if _is_absolute(found, windows) else None


def _path_dirs(environ: Mapping[str, str], windows: bool) -> list[str]:
    raw = environ.get("PATH") or environ.get("Path") or ""
    folders: list[str] = []
    for item in raw.split(";" if windows else ":"):
        folder = item.strip().strip('"')
        if _is_absolute(folder, windows) and folder not in folders:
            folders.append(folder)
    return folders


def _search(which: Which, name: str, environ: Mapping[str, str], windows: bool) -> str | None:
    """Come `which(name)`, ma solo nelle cartelle assolute del PATH."""
    for folder in _path_dirs(environ, windows):
        found = _checked(which, _join(windows, folder, name), windows)
        if found:
            return found
    return None


def _in_windows_system_dir(path: str) -> bool:
    folder = ntpath.basename(ntpath.dirname(path)).lower()
    return folder in _WINDOWS_SYSTEM_DIRS


def _git_root(git: str) -> str | None:
    """La cartella di Git for Windows da `Git\\cmd`, `Git\\bin` o `Git\\mingw64\\bin`."""
    folder = ntpath.dirname(git)
    if ntpath.basename(folder).lower() not in ("cmd", "bin"):
        return None
    root = ntpath.dirname(folder)
    if ntpath.basename(folder).lower() == "bin" and ntpath.basename(root).lower() == "mingw64":
        root = ntpath.dirname(root)
    # `Git` o `PortableGit`: una cartella qualunque non porta a un bash qualunque.
    if not ntpath.basename(root).lower().endswith("git"):
        return None
    return root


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
    git = _search(which, "git.exe", environ, True)
    git_root = _git_root(git) if git else None
    if git_root:
        candidates.append(ntpath.join(git_root, "bin", "bash.exe"))
    for candidate in candidates:
        found = _checked(which, candidate, True)
        if found and not _in_windows_system_dir(found):
            return found
    return None


def _cmd(which: Which, environ: Mapping[str, str]) -> str | None:
    """`COMSPEC` se assoluto ed esistente, altrimenti `%SystemRoot%\\System32\\cmd.exe`."""
    candidates = [(environ.get("COMSPEC") or "").strip()]
    system_root = (environ.get("SystemRoot") or environ.get("SYSTEMROOT") or "").strip()
    if system_root:
        candidates.append(ntpath.join(system_root, "System32", "cmd.exe"))
    for candidate in candidates:
        found = _checked(which, candidate, True)
        if found:
            return found
    return None


def _windows(which: Which, environ: Mapping[str, str]) -> list[ShellInfo]:
    found: list[ShellInfo] = []

    def add(shell_id: str, path: str | None, *extra: str) -> None:
        if path:
            found.append(ShellInfo(shell_id, _LABELS[shell_id], (path, *extra), "\r"))

    add("cmd", _cmd(which, environ))
    add("powershell", _search(which, "powershell.exe", environ, True), "-NoLogo")
    add("pwsh", _search(which, "pwsh.exe", environ, True), "-NoLogo")
    add("wsl", _search(which, "wsl.exe", environ, True))
    add("gitbash", _git_bash(which, environ))
    return found


def _posix_preferred(environ: Mapping[str, str]) -> str:
    """La shell di sistema come in `terminal.default_shell()`."""
    return (environ.get("SHELL") or "").strip() or "/bin/bash"


def _posix(which: Which, environ: Mapping[str, str]) -> list[ShellInfo]:
    preferred = _posix_preferred(environ)
    preferred_id = posixpath.basename(preferred)
    found: list[ShellInfo] = []
    for shell_id in _POSIX_IDS:
        path = _checked(which, preferred, False) if shell_id == preferred_id else None
        path = path or _search(which, shell_id, environ, False)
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
    return _posix(which, _env(environ))


def _default_id(os_name: str | None, environ: Mapping[str, str]) -> str:
    if _is_windows(os_name):
        return "cmd"
    name = posixpath.basename(_posix_preferred(environ))
    return name if name in _POSIX_IDS else "bash"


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
    """La shell scelta per id; senza id (o vuoto) il default, se e' presente."""
    env = _env(environ)
    found = catalog(which, os_name=os_name, environ=env)
    if shell_id is None or (isinstance(shell_id, str) and not shell_id.strip()):
        wanted = _default_id(os_name, env)
        for shell in found:
            if shell.id == wanted:
                return shell
        raise ShellError(
            f"la shell predefinita ({wanted}) non e' presente su questo computer; "
            f"{_present_text(found)}"
        )
    if not isinstance(shell_id, str):
        raise ShellError("la shell va indicata con il suo nome, per esempio cmd o powershell")
    wanted = shell_id.strip().lower()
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
