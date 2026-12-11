"""Ambiente, argomenti ed eseguibile di una CLI esterna (S16a, spec plancia e squadra sez. 5 e 9).

Le difese per Claude Code, Codex, Gemini CLI e Copilot CLI, prima che partano:

- `environment`: ambiente esplicito e minimo. Passano solo le variabili di sistema della lista
  ammessa (la stessa dei ponti, `bridge_process.PASSED_ENVIRONMENT`, piu' poche cartelle di
  configurazione) e, in modo `api_key`, la sola variabile del segreto della CLI con il valore
  del vault: nessuna chiave altrui, nemmeno quella che il capo ha nel suo ambiente. Su Windows i
  nomi non distinguono le maiuscole: si confrontano e si scrivono in maiuscolo. Il PATH perde le
  cartelle relative e quelle dentro il worktree.
- `argv_problem`: il prompt va su stdin, mai negli argomenti; nessun segreto negli argomenti.
- `executable`: percorso assoluto dal PATH, mai dalla cartella corrente ne' dal worktree, dove
  un modello puo' aver scritto un `codex.bat` finto.
- `external_cli`: riconosce una delle quattro CLI in un comando (anche dietro `npx` o `node`).

Il driver (S16b, `external_agent_driver.py`) chiama queste funzioni prima di ogni avvio;
`providers._terminal` le usa per gli agenti `terminal` che lanciano una di queste CLI.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from . import enclosure
from .bridge_process import PASSED_ENVIRONMENT
from .contracts.external_agent import AccessMode, ExternalAgentRun, ExternalCli

__all__ = [
    "ALLOWED_VARIABLES",
    "Refused",
    "argv_problem",
    "environment",
    "executable",
    "external_cli",
    "minimal_environment",
]

Refused = enclosure.Refused

# Variabili di sistema e cartelle di configurazione delle CLI: nessuna contiene una chiave.
ALLOWED_VARIABLES: frozenset[str] = frozenset(
    {
        *PASSED_ENVIRONMENT,
        "HOMEDRIVE",
        "HOMEPATH",
        "USERNAME",
        "USER",
        "LOGNAME",
        "SHELL",
        "TERM",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "COMMONPROGRAMFILES",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "OS",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
        "XDG_RUNTIME_DIR",
        "CLAUDE_CONFIG_DIR",
        "CLAUDE_CODE_GIT_BASH_PATH",
        "CODEX_HOME",
        "GEMINI_CLI_HOME",
        "COPILOT_HOME",
        "NoDefaultCurrentDirectoryInExePath",
    }
)
_NO_CWD = "NoDefaultCurrentDirectoryInExePath"

# Il nome dell'eseguibile (senza cartella ne' estensione) -> la CLI.
_NAMES = {
    "claude": ExternalCli.CLAUDE_CODE,
    "codex": ExternalCli.CODEX,
    "gemini": ExternalCli.GEMINI_CLI,
    "copilot": ExternalCli.COPILOT_CLI,
}
# Pacchetti npm delle CLI, per i comandi lanciati da `npx`, `node` e simili.
_PACKAGES = (
    ("@anthropic-ai/claude-code", ExternalCli.CLAUDE_CODE),
    ("@openai/codex", ExternalCli.CODEX),
    ("@google/gemini-cli", ExternalCli.GEMINI_CLI),
    ("@github/copilot", ExternalCli.COPILOT_CLI),
)
_RUNNERS = {"npx", "node", "bunx", "bun", "pnpm", "pnpx", "yarn", "deno"}
_EXTENSIONS = (".exe", ".cmd", ".bat", ".com", ".ps1", ".js", ".mjs", ".cjs")

# Forme di chiave riconoscibili dal prefisso (`ryzhuk_os/schemas/secret-patterns.json`), con un
# confine a sinistra: `desk-organizer` non e' una chiave `sk-...`. Hash, date e percorsi passano.
_PATTERNS_FILE = Path(__file__).resolve().parent / "schemas" / "secret-patterns.json"
_MIN_SECRET = 8
_MIN_PROMPT_INSIDE = 16


def _key_patterns() -> tuple[re.Pattern[str], ...]:
    rows = json.loads(_PATTERNS_FILE.read_text(encoding="utf-8")).get("patterns") or []
    out = []
    for row in rows:
        flags = re.IGNORECASE if row.get("ignore_case") else 0
        out.append(re.compile(r"(?<![A-Za-z0-9_])(?:" + row["regex"] + ")", flags))
    return tuple(out)


_KEYS = _key_patterns()


def _stem(word: str) -> str:
    name = re.split(r"[\\/]", str(word or "").strip().strip('"'))[-1].casefold()
    for ext in _EXTENSIONS:
        if name.endswith(ext):
            return name[: -len(ext)]
    return name


def external_cli(parts: Sequence[str]) -> ExternalCli | None:
    """La CLI esterna lanciata dal comando, o None per un comando generico."""
    if not parts:
        return None
    first = _stem(parts[0])
    if first in _NAMES:
        return _NAMES[first]
    if first not in _RUNNERS:
        return None
    for arg in parts[1:]:
        text = str(arg).replace("\\", "/").casefold()
        for package, cli in _PACKAGES:
            if package in text:
                return cli
        if not text.startswith("-") and _stem(text.split("@")[0] or text) in _NAMES:
            return _NAMES[_stem(text.split("@")[0] or text)]
    return None


def _norm(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _inside(path: str, folders: Sequence[str]) -> bool:
    here = _norm(path)
    for folder in folders:
        if not str(folder or "").strip():
            continue
        root = _norm(folder)
        try:
            if os.path.commonpath([here, root]) == root:
                return True
        except ValueError:  # dischi diversi su Windows
            continue
    return False


def _clean_path(value: str, worktree: str) -> str:
    kept = []
    for folder in str(value or "").split(os.pathsep):
        folder = folder.strip().strip('"')
        if not folder or not os.path.isabs(folder):
            continue
        if _inside(folder, [worktree]):
            continue
        kept.append(folder)
    return os.pathsep.join(kept)


def minimal_environment(
    worktree: str = "",
    secret_variable: str = "",
    secret: str = "",
    base: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Le sole variabili ammesse dell'ambiente `base` (di solito `os.environ`) piu' il segreto."""
    source = os.environ if base is None else base
    windows = enclosure._windows()
    # Windows: `Path`, `PATH` e `path` sono la stessa variabile; vale la prima trovata
    allowed = {name.upper(): name.upper() for name in ALLOWED_VARIABLES} if windows else None
    env: dict[str, str] = {}
    for name, value in source.items():
        key = allowed.get(name.upper(), "") if allowed is not None else name
        if not key or (allowed is None and key not in ALLOWED_VARIABLES):
            continue
        if key.upper() == _NO_CWD.upper():
            continue
        env.setdefault(key, str(value))
    if "PATH" in env:
        env["PATH"] = _clean_path(env["PATH"], worktree)
    env[_NO_CWD] = "1"
    if secret_variable:
        env[secret_variable] = secret
    return env


def environment(
    run: ExternalAgentRun, secret: str | None = "", base: Mapping[str, str] | None = None
) -> dict[str, str]:
    """L'ambiente della CLI per la corsa: in `api_key` la sola chiave attesa, in abbonamento nessuna."""
    secret = str(secret or "").strip()
    if run.access_mode is AccessMode.SUBSCRIPTION:
        if secret:
            raise Refused("in abbonamento la CLI non riceve chiavi: togli il segreto dalla corsa")
        return minimal_environment(run.worktree, base=base)
    if not secret:
        raise Refused("modo chiave API senza chiave: collega una credenziale all'agente")
    return minimal_environment(run.worktree, run.secret_variable(), secret, base=base)


def argv_problem(argv: Sequence[str], prompt: str = "", secrets: Sequence[str] = ()) -> str:
    """Il motivo per cui gli argomenti non possono partire, o "" se vanno bene."""
    prompt = str(prompt or "").strip()
    values = [str(s).strip() for s in secrets if len(str(s or "").strip()) >= _MIN_SECRET]
    for arg in argv:
        text = str(arg)
        if prompt and (
            text.strip() == prompt or (len(prompt) >= _MIN_PROMPT_INSIDE and prompt in text)
        ):
            return "il prompt negli argomenti: arriva solo su stdin"
        if any(value in text for value in values):
            return "un segreto negli argomenti: passa solo dall'ambiente della CLI"
        if any(pattern.search(text) for pattern in _KEYS):
            return "una chiave negli argomenti: passa solo dall'ambiente della CLI"
    return ""


def executable(name: str, worktree: str) -> str:
    """Il percorso assoluto della CLI, mai dalla cartella corrente ne' dal worktree."""
    text = str(name or "").strip()
    if text and os.path.isabs(text) and _inside(text, [worktree]):
        raise Refused("eseguibile dentro il worktree dell'agente: usa quello installato nel PATH")
    return enclosure.resolve_executable(text, exclude=(worktree,))
