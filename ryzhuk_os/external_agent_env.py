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
- `external_cli`: riconosce una delle quattro CLI in posizione di comando, anche dietro un
  lanciatore (`npx`, `cmd /c`, `wsl`, `bash -lc`...) o dentro una stringa di shell;
- `launcher`: il lanciatore davanti alla CLI, che `providers` rifiuta (prende il pacchetto
  da `node_modules` del progetto o da una shell, non dall'eseguibile installato).

Il driver (S16b, `external_agent_driver.py`) chiama queste funzioni prima di ogni avvio;
`providers._terminal` le usa per gli agenti `terminal` che lanciano una di queste CLI.
"""

from __future__ import annotations

import json
import ntpath
import os
import posixpath
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from . import enclosure, guardrails
from .bridge_process import PASSED_ENVIRONMENT
from .contracts.external_agent import AccessMode, ExternalAgentRun, ExternalCli

__all__ = [
    "ALLOWED_VARIABLES",
    "Refused",
    "argv_problem",
    "environment",
    "executable",
    "external_cli",
    "launcher",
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
_RUNNERS = {"npx", "node", "bunx", "bun", "pnpm", "pnpx", "yarn", "deno", "npm"}
# Dopo questi la parola seguente e' ancora un comando: lanciatori di pacchetti, shell e
# programmi che ne avviano un altro. Per le quattro CLI sono rifiutati (`launcher`): un
# lanciatore prende il pacchetto da `node_modules/.bin` del progetto, scrivibile da un modello.
_LAUNCHERS = _RUNNERS | {
    "exec",
    "x",
    "dlx",
    "run",
    "cmd",
    "wsl",
    "powershell",
    "pwsh",
    "bash",
    "sh",
    "zsh",
    "dash",
    "fish",
    "env",
    "start",
    "call",
    "sudo",
    "nohup",
    "nice",
    "time",
    "timeout",
    "command",
    "winpty",
}
_EXTENSIONS = (".exe", ".cmd", ".bat", ".com", ".ps1", ".js", ".mjs", ".cjs")
# Parole di una stringa di shell: i separatori (`&&`, `;`, `|`, parentesi) a parte.
# Un tratto tra virgolette resta nella parola (`"C:\Program Files\x\claude.cmd"` e' una parola).
_WORD = re.compile(r"[;&|()`{}\n]+|(?:\"[^\"]*\"|'[^']*'|[^\s;&|()`{}<>'\"])+")
_QUOTES = "\"'"
_SEPARATOR = re.compile(r"[;&|()`{}\n]+")
_SHELL_TEXT = re.compile(r"[\s;&|()`{}<>'\"]")
_CMD_SWITCH = re.compile(r"/[A-Za-z?]{1,2}")
# Shell e opzioni che le fanno eseguire il testo dell'argomento seguente.
_SHELLS = {"cmd", "powershell", "pwsh", "bash", "sh", "zsh", "dash", "fish"}
_SHELL_SWITCH = re.compile(r"-[a-z]*c|/[ck]|-command", re.IGNORECASE)
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
_NUMBER = re.compile(r"\d+(?:\.\d+)?[smhd]?")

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


def _unquote(text: str) -> str:
    """Il testo senza la coppia di virgolette che lo racchiude tutto (una sola coppia)."""
    if len(text) >= 2 and text[0] == text[-1] and text[0] in _QUOTES:
        if text[0] not in text[1:-1]:
            return text[1:-1]
    return text


def _words(text: str) -> list[str]:
    """Le parole di una riga di shell, senza virgolette: un percorso con spazi resta intero."""
    return [w.replace('"', "").replace("'", "") for w in _WORD.findall(text)]


def _tokens(parts: Sequence[str]) -> list[str]:
    """Le parole del comando.

    Si apre in parole solo il testo che una shell esegue: l'argomento di `-c`/`/c`/`-Command`
    dopo una shell (preceduto da un separatore: e' un comando nuovo) o un primo elemento che
    e' gia' una riga di shell. Il testo di altri argomenti (`git commit -m "fix (codex)"`) resta
    una parola sola. Un tratto tra virgolette resta nella sua parola: `"C:\\Program
    Files\\nodejs\\claude.cmd" -p` dopo `cmd /c` e' Claude Code.
    """
    out: list[str] = []
    shell, script = False, False
    for part in parts:
        raw = str(part or "").strip()
        text = _unquote(raw)
        if not text:
            continue
        stem = _stem(text)
        if script or (
            not out and stem not in _NAMES and stem not in _LAUNCHERS and _SHELL_TEXT.search(text)
        ):
            if script:
                out.append(";")
            out.extend(_words(text))
            if script and raw[0] == raw[-1] == '"' and len(raw) >= 2 and text == raw:
                # `cmd /s /c ""C:\x y\claude.cmd" -p"`: cmd toglie la prima e l'ultima virgoletta
                out.append(";")
                out.extend(_words(raw[1:-1]))
            shell, script = False, False
            continue
        out.append(text)
        if stem in _SHELLS:
            shell = True
        elif shell and _SHELL_SWITCH.fullmatch(text):
            script = True
        elif not text.startswith(("-", "/")):
            shell = False
    return out


def _cli_of(token: str) -> ExternalCli | None:
    text = token.replace("\\", "/").casefold()
    for package, cli in _PACKAGES:
        if package in text:
            return cli
    return _NAMES.get(_stem(text.split("@", 1)[0] if not text.startswith("@") else text))


def _skippable(token: str) -> bool:
    """Opzioni, assegnazioni e numeri: dopo un lanciatore il comando viene ancora."""
    return bool(
        token.startswith("-")
        or _CMD_SWITCH.fullmatch(token)
        or _ASSIGNMENT.match(token)
        or _NUMBER.fullmatch(token)
    )


def _find(parts: Sequence[str]) -> tuple[ExternalCli | None, bool]:
    """La CLI lanciata e se parte da sola (`True`) o dietro un lanciatore o una shell."""
    # Dopo un lanciatore anche la parola che segue un'opzione conta: puo' essere il suo
    # valore (`sudo -u u claude`, `wsl -d Ubuntu codex`, `timeout -s KILL 5 codex`).
    command_position, first, option_value = True, True, False
    for token in _tokens(parts):
        if _SEPARATOR.fullmatch(token):
            command_position, first, option_value = True, False, False
            continue
        if not command_position:
            first = False
            continue
        if _skippable(token):
            first = False
            option_value = token.startswith("-") and "=" not in token
            continue
        cli = _cli_of(token)
        if cli is not None:
            return cli, first
        first = False
        command_position = _stem(token) in _LAUNCHERS or option_value
        option_value = False
    return None, False


def external_cli(parts: Sequence[str]) -> ExternalCli | None:
    """La CLI esterna lanciata dal comando, o None per un comando generico.

    Conta solo la posizione di comando: in testa, dopo un lanciatore (`npx`, `cmd /c`,
    `wsl`, `bash -lc`...) o dopo un separatore di shell (`&&`, `;`, `|`), anche dentro una
    stringa passata alla shell. Il nome di una CLI in un percorso o in un testo non conta.
    """
    return _find(parts or [])[0]


def launcher(parts: Sequence[str]) -> str:
    """Il lanciatore davanti alla CLI esterna (`npx`, `cmd`...), o "" se la CLI parte da sola."""
    cli, direct = _find(parts or [])
    if cli is None or direct:
        return ""
    return _stem(_tokens(parts)[0])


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


def _clean_path(value: str, worktree: str, windows: bool) -> str:
    """Il PATH senza cartelle relative o dentro il worktree, con le regole del sistema scelto."""
    flavour = ntpath if windows else posixpath
    kept = []
    for folder in str(value or "").split(flavour.pathsep):
        folder = folder.strip().strip('"')
        if not folder or not flavour.isabs(folder):
            continue
        if _inside(folder, [worktree]):
            continue
        kept.append(folder)
    return flavour.pathsep.join(kept)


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
        env["PATH"] = _clean_path(env["PATH"], worktree, windows)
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


_REMOVED = "CHIAVE-RIMOSSA"
REMOVED = _REMOVED  # cio' che prende il posto di un segreto, per chi copre altrove
# Dopo un prefisso riconosciuto la chiave continua fino alla fine della parola.
_KEY_TAIL = re.compile(r"[A-Za-z0-9_\-/+=.]*")
_PRIVATE_KEY_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY-----")


def known_secrets(secrets: Sequence[str | None]) -> list[str]:
    """I valori da coprire: almeno 8 caratteri, i piu' lunghi per primi, senza doppioni."""
    values = {str(s).strip() for s in secrets if len(str(s or "").strip()) >= _MIN_SECRET}
    return sorted(values, key=len, reverse=True)


def mask_known(text: str | None, secrets: Sequence[str | None] = ()) -> str:
    """Copre solo i valori esatti dei segreti noti: il resto del testo resta intero (S16b).

    E' il testo che il capo vede prima di approvare: deve vedere tutto cio' che approva,
    quindi niente tagli per forma (`token=`, chiavi private), che toglierebbero anche cio'
    che segue. Per registro e webhook vale `redact`.
    """
    out = str(text or "")
    for value in known_secrets(secrets):
        out = out.replace(value, _REMOVED)
    return out


def redact(text: str | None, secrets: Sequence[str | None] = ()) -> str:
    """Il testo per registro, eventi e webhook, senza chiavi ne' segreti (S16b).

    Toglie i valori esatti dei segreti (almeno 8 caratteri), le chiavi riconoscibili dal
    prefisso fino alla fine della parola, il corpo di una chiave privata e i `Bearer`.
    Hash, SHA di git, date e percorsi restano come sono.
    """
    out = guardrails.redact_credentials(mask_known(text, secrets))
    for pattern in _KEYS:
        pieces: list[str] = []
        position = 0
        for match in pattern.finditer(out):
            if match.start() < position:
                continue
            tail = _KEY_TAIL.match(out, match.end())
            end = tail.end() if tail else match.end()
            if "PRIVATE KEY" in match.group(0):
                closing = _PRIVATE_KEY_END.search(out, match.end())
                end = closing.end() if closing else len(out)
            pieces.append(out[position : match.start()])
            pieces.append(_REMOVED)
            position = end
        pieces.append(out[position:])
        out = "".join(pieces)
    return out


def executable(name: str, worktree: str) -> str:
    """Il percorso assoluto della CLI, mai dalla cartella corrente ne' dal worktree."""
    text = str(name or "").strip()
    if text and os.path.isabs(text) and _inside(text, [worktree]):
        raise Refused("eseguibile dentro il worktree dell'agente: usa quello installato nel PATH")
    return enclosure.resolve_executable(text, exclude=(worktree,))
