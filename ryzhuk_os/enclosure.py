"""Recinto degli agenti (PG0a, spec progetti 7.1 e 7.4, A2b e B11).

Gli agenti `terminal` e il terminale degli agenti girano con l'utente del capo:
una cartella di lavoro vuota non basta, un percorso assoluto arriva comunque a
`data/fernet.key`. Qui stanno le tre difese, in ordine di forza:

- **barriera vera:** i comandi scelti da un modello girano in Docker
  (`sandbox.wrap`), con montata solo la cartella di lavoro e mai `data/`;
- **gate:** con Docker spento ogni comando passa da `gate.check` sul permesso
  `fuori_recinto` (di base «chiede»): mai esecuzione libera, mai rifiuto muto;
- **regole della CLI:** a Claude Code si passano con `--settings` i deny su
  `data/` e sulla radice della plancia (limite: un sottoprocesso li aggira).

La cartella di lavoro non e' mai dentro la plancia, un suo genitore o un
percorso di rete; se manca, e' una cartella vuota per agente nella cartella
temporanea dell'utente. Un modello lavora solo nella cartella del progetto o
nella sua cartella vuota.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from . import sandbox

ROOT = Path(__file__).resolve().parents[1]
OUTSIDE_KEY = "fuori_recinto"
# Oltre questo la richiesta di approvazione non si legge per intero: il comando
# si rifiuta, mai tagliato (una coda nascosta e' un comando non approvato).
DETAIL_MAX = 2000
CLAUDE_NAMES = {"claude", "claude.exe", "claude.cmd", "claude.bat"}

# Agganci registrati da `Hub.__init__`: il gate per «fuori dal recinto» e la
# cartella del progetto scelta dal capo. Senza gate il recinto fallisce chiuso.
_guard: Callable[[dict, str, str], None] | None = None
_project: Callable[[], str] | None = None
# S16a: il freno (`Gate.brake`), letto subito prima di avviare un processo.
_brake: Callable[[dict], str] | None = None
_local = threading.local()


class Refused(RuntimeError):
    """Il recinto non lascia partire il comando: il motivo e' per il capo."""


def install(
    guard: Callable[[dict, str, str], None] | None = None,
    project: Callable[[], str] | None = None,
    brake: Callable[[dict], str] | None = None,
) -> None:
    global _guard, _project, _brake
    _guard = guard
    _project = project
    _brake = brake


@contextmanager
def braking(brake: Callable[[dict], str] | None) -> Iterator[None]:
    """Il freno di chi sta lavorando in questo thread, prima di quello registrato.

    `install` e' uno solo per processo: con piu' plance (la suite, un'istanza di prova)
    l'ultima registrata vincerebbe. Il lavoro dell'hub gira dentro `braking(gate.brake)`
    e legge cosi' il freno della sua plancia. Con `None` resta quello registrato.
    """
    previous = getattr(_local, "brake", None)
    _local.brake = brake if brake is not None else previous
    try:
        yield
    finally:
        _local.brake = previous


def halted(agent: dict) -> str:
    """Il motivo del fermo (freno generale o pausa dell'agente) o "" se si puo' partire.

    Vale il freno del thread (`braking`), poi quello registrato da `install`.
    Senza aggancio (test, script) non c'e' freno da leggere: il controllo
    vero resta `Gate.may_start`, che la plancia chiede prima del lavoro.
    """
    brake = getattr(_local, "brake", None) or _brake
    if brake is None:
        return ""
    return str(brake(agent or {}) or "")


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _within(child: str, parent: str) -> bool:
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:  # drive diversi su Windows
        return False


def _network(path: str) -> bool:
    """Percorso di rete o di dispositivo (`\\\\server\\x`, `\\\\?\\C:`, `//server/x`).

    `realpath` non riconduce un alias UNC (`\\\\localhost\\c$\\...`) al disco
    locale: il confronto con la plancia non vale, quindi si rifiuta.
    """
    return path.strip().replace("/", "\\").startswith("\\\\")


def cwd_problem(cwd: str | Path) -> str:
    """Il motivo per cui la cartella non e' ammessa, o "" se va bene."""
    if not str(cwd or "").strip():
        return "cartella vuota"
    if _network(str(cwd)) or _network(os.path.realpath(str(cwd))):
        return "e' un percorso di rete o di dispositivo"
    here, root = _norm(cwd), _norm(ROOT)
    if here == root:
        return "e' la radice della plancia"
    if _within(root, here):
        return "contiene la radice della plancia"
    if _within(here, _norm(Path(ROOT) / "data")):
        return "e' dentro data/ della plancia"
    if _within(here, root):
        return "e' dentro la plancia (il contenitore potrebbe riscriverne il codice)"
    return ""


def _base() -> Path:
    """La cartella temporanea del recinto, una per utente."""
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - senza nome utente si ripiega
        user = ""
    user = re.sub(r"[^A-Za-z0-9_-]", "_", user or "")[:32] or "utente"
    return Path(tempfile.gettempdir()) / f"ryzhuk-recinto-{user}"


def _workdir_path(agent_id: str) -> Path:
    name = re.sub(r"[^A-Za-z0-9_-]", "_", str(agent_id or ""))[:64] or "agente"
    return _base() / name


def empty_workdir(agent_id: str) -> str:
    """Una cartella vuota per agente, fuori dalla plancia."""
    path = _workdir_path(agent_id)
    problem = cwd_problem(path)
    if problem:
        raise Refused(f"cartella temporanea non ammessa: {problem}")
    try:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError:
        raise Refused(f"impossibile creare la cartella di lavoro {path}") from None
    return str(path)


def model_chosen(agent: dict) -> bool:
    """Comando e cartella li ha scelti un modello (agente creato da una missione)."""
    return bool(((agent or {}).get("params") or {}).get("createdBy"))


def project_dir() -> str:
    """La cartella del progetto, se scelta, esistente e ammessa; altrimenti ""."""
    wanted = ""
    if _project is not None:
        try:
            wanted = str(_project() or "").strip()
        except Exception:
            wanted = ""
    if wanted and os.path.isdir(wanted) and not cwd_problem(wanted):
        return wanted
    return ""


def _model_home(agent: dict, wanted: str) -> bool:
    """La cartella chiesta da un modello sta nel progetto o nella sua cartella vuota."""
    here = _norm(wanted)
    homes = [_workdir_path((agent or {}).get("id") or "")]
    chosen = project_dir()
    if chosen:
        homes.append(Path(chosen))
    return any(_within(here, _norm(home)) for home in homes)


def choose_cwd(agent: dict, wanted: str | None, project: bool = True) -> str:
    """La cartella di lavoro dell'agente: chiesta e controllata, o il ripiego.

    Il ripiego e' la cartella del progetto (solo se `project`), altrimenti una
    cartella vuota per agente. Una cartella chiesta e non ammessa alza Refused.
    """
    wanted = str(wanted or "").strip()
    if wanted:
        problem = cwd_problem(wanted)
        if not problem and model_chosen(agent) and not _model_home(agent, wanted):
            problem = (
                "un modello lavora solo nella cartella del progetto o nella sua cartella vuota"
            )
        if problem:
            raise Refused(f"cartella di lavoro «{wanted}» non ammessa: {problem}")
        return wanted
    if project:
        chosen = project_dir()
        if chosen:
            return chosen
    return empty_workdir((agent or {}).get("id") or "")


def outside(agent: dict, detail: str) -> None:
    """Un comando fuori dal recinto passa solo dal gate `fuori_recinto`."""
    if _guard is None:
        raise Refused("fuori dal recinto: Docker e' spento e nessun gate puo' approvare il comando")
    from .gate import Denied

    text = f"fuori dal recinto (Docker spento): {detail}"
    if len(text) > DETAIL_MAX:
        raise Refused(
            f"fuori dal recinto: comando troppo lungo per un'approvazione "
            f"(oltre {DETAIL_MAX} caratteri), non si approva a meta'"
        )
    try:
        _guard(agent, OUTSIDE_KEY, text)
    except Denied as denied:
        raise Refused(f"fuori dal recinto: {denied}") from denied


def is_claude_code(parts: list[str]) -> bool:
    return bool(parts) and Path(parts[0]).name.lower() in CLAUDE_NAMES


def _rule_path(path: str | Path) -> str:
    """Il percorso assoluto nella sintassi delle regole di Claude Code.

    Fonte: https://code.claude.com/docs/en/permissions.md (Read and Edit):
    `//path` e' assoluto dalla radice; su Windows `C:\\Users\\a` diventa
    `//c/Users/a`. La sintassi e' quella di gitignore: `*`, `?` e `[` si
    proteggono con la barra rovescia.
    """
    posix = Path(os.path.realpath(str(path))).as_posix()
    drive = re.match(r"^([A-Za-z]):/?(.*)$", posix)
    if drive:
        posix = f"/{drive.group(1).lower()}/{drive.group(2)}"
    posix = re.sub(r"([*?\[\]])", r"\\\1", posix.rstrip("/"))
    return "/" + posix


def claude_settings(cwd: str) -> dict:
    """I deny per Claude Code: `data/` della plancia e, se fuori, la radice."""
    targets = [Path(ROOT) / "data"]
    if not _within(_norm(cwd), _norm(ROOT)):
        targets.append(Path(ROOT))
    deny = []
    for target in targets:
        rule = _rule_path(target) + "/**"
        deny += [f"Read({rule})", f"Edit({rule})"]
    return {"permissions": {"deny": deny}}


def with_claude_deny(parts: list[str], cwd: str) -> list[str]:
    """`claude ...` con `--settings <file>` che nega `data/` e la plancia.

    Fonte: https://code.claude.com/docs/en/cli-reference.md (`--settings`
    accetta il percorso di un file JSON; le liste si sommano alle altre fonti).
    Il file sta nella cartella temporanea: il JSON in linea dentro `cmd /c` e'
    fragile.
    """
    if not is_claude_code(parts):
        return list(parts)
    body = json.dumps(claude_settings(cwd), ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:8]
    target = _base() / f"claude-settings-{digest}.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.write_text(body, encoding="utf-8")
    except OSError:
        raise Refused(f"impossibile scrivere le regole di Claude Code in {target}") from None
    # `--setting-sources user` (cli-reference): niente `.claude/settings.json`
    # del progetto, dove un modello puo' aver scritto hook che girano sull'host.
    # `--strict-mcp-config`: solo i server MCP passati con `--mcp-config`, mai
    # quelli di `.mcp.json` del progetto (il capo puo' aggiungere i suoi).
    strict = [] if "--strict-mcp-config" in parts else ["--strict-mcp-config"]
    return [
        parts[0],
        "--settings",
        str(target),
        "--setting-sources",
        "user",
        *strict,
        *parts[1:],
    ]


# Caratteri che cmd interpreta anche dentro le virgolette di `list2cmdline`
# (che protegge `"` con `\\"`, forma che cmd non conosce).
CMD_SPECIAL = set('&|<>^%"\r\n')
CMD_NAMES = {"cmd", "cmd.exe"}


def _windows() -> bool:
    """Le regole di Windows (PATHEXT, cmd); separato per provarle ovunque."""
    return os.name == "nt"


def host_env() -> dict:
    """L'ambiente per un comando sull'host: cmd non cerca nella cartella corrente."""
    return {**os.environ, "NoDefaultCurrentDirectoryInExePath": "1"}


def _skipped_folders(exclude: tuple[str, ...]) -> tuple[str, list[str]]:
    """La cartella corrente del processo e le cartelle escluse, normalizzate."""
    try:
        here = _norm(os.getcwd())
    except OSError:  # cartella corrente cancellata
        here = ""
    return here, [_norm(e) for e in exclude if str(e or "").strip()]


def resolve_executable(name: str, exclude: tuple[str, ...] = ()) -> str:
    """L'eseguibile assoluto, cercato solo nelle cartelle assolute del PATH.

    Mai nella cartella di lavoro: li' un modello puo' aver scritto un
    `claude.bat` finto. `shutil.which` su Python 3.10 per Windows mette la
    cartella corrente in testa alla ricerca, quindi qui la ricerca e' a mano.
    Si saltano anche le voci del PATH uguali alla cartella corrente del
    processo e quelle dentro le cartelle `exclude` (cartella dell'agente,
    worktree), anche se scritte in forma assoluta o con maiuscole diverse.
    """
    name = str(name or "").strip()
    if not name:
        raise Refused("comando vuoto")
    if os.path.isabs(name):
        return name
    if "/" in name or "\\" in name:
        raise Refused(
            f"comando «{name}» con percorso relativo: usa un percorso assoluto o un nome nel PATH"
        )
    exts = [""]
    if _windows():
        known = [
            e.lower() for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e
        ]
        exts = [""] if os.path.splitext(name)[1].lower() in known else known
    here, skipped = _skipped_folders(exclude)
    hidden = False
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip().strip('"')
        if not folder or not os.path.isabs(folder):
            continue
        real = _norm(folder)
        ignored = real == here or any(_within(real, s) for s in skipped)
        for ext in exts:
            candidate = os.path.join(folder, name + ext)
            if os.path.isfile(candidate) and (_windows() or os.access(candidate, os.X_OK)):
                if not ignored:
                    return candidate
                hidden = True
    if hidden:
        raise Refused(
            f"comando «{name}» non trovato nel PATH: c'e' solo nella cartella di lavoro o in "
            "quella corrente, dove non si cerca mai (installalo fuori da quelle cartelle)"
        )
    raise Refused(f"comando «{name}» non trovato nel PATH")


def _cmd_exe() -> str:
    return os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "cmd.exe")


def host_argv(
    parts: list[str], prompt_in_args: bool = False, exclude: tuple[str, ...] = ()
) -> list[str] | str:
    """Il comando per l'host: eseguibile risolto, argomenti diretti, cmd solo se serve.

    Su Windows un `.bat`/`.cmd` (o `cmd` scritto dal capo) passa da cmd, che
    rilegge `& | < > ^ %` e le virgolette: li' `{prompt}` e quei caratteri si
    rifiutano. Il resto parte senza shell, con l'argv cosi' com'e'.
    """
    if not parts:
        raise Refused("comando vuoto")
    exe = resolve_executable(parts[0], exclude)
    args = [str(a) for a in parts[1:]]
    if not _windows():
        return [exe, *args]
    batch = os.path.splitext(exe)[1].lower() in (".bat", ".cmd")
    if batch or os.path.basename(exe).lower() in CMD_NAMES:
        if prompt_in_args:
            raise Refused(
                "il comando passa da cmd: il prompt arriva solo su stdin, "
                "togli {prompt} dagli argomenti"
            )
        bad = next((a for a in [exe, *args] if CMD_SPECIAL & set(a)), None)
        if bad is not None:
            raise Refused(
                "argomento con caratteri speciali di cmd (& | < > ^ % virgolette o a capo): "
                f"«{bad[:80]}»"
            )
    if batch:
        # /d: niente AutoRun; /s /c "...": cmd toglie solo le virgolette esterne.
        inner = subprocess.list2cmdline([exe, *args])
        return f'"{_cmd_exe()}" /d /s /c "{inner}"'
    return [exe, *args]


def argv_text(parts: list[str] | str) -> str:
    """La riga di comando che parte davvero, come la legge il capo."""
    if isinstance(parts, str):
        return parts
    if os.name == "nt":
        return subprocess.list2cmdline(parts)
    return shlex.join(parts)


def prepare(
    agent: dict, parts: list[str], prompt_in_args: bool = False
) -> tuple[list[str] | str, str, bool]:
    """Comando finale, cartella e «dentro il contenitore» per un agente `terminal`.

    Agente scelto da un modello: Docker se c'e', altrimenti il gate
    `fuori_recinto` con il comando vero; in quel caso `{prompt}` negli
    argomenti si rifiuta, perche' il prompt cambierebbe il comando dopo
    l'approvazione. Ogni comando sull'host parte da `host_argv` (eseguibile dal
    PATH, mai dalla cartella; cmd solo per `.bat`/`.cmd`). Agente del capo:
    cartella del progetto e deny di Claude Code. Alza Refused con il motivo.
    """
    model = model_chosen(agent)
    params = (agent or {}).get("params") or {}
    cwd = choose_cwd(agent, params.get("cwd"), project=not model)
    if model:
        wrapped = sandbox.wrap(list(parts), cwd, interactive=True)
        if wrapped:
            return wrapped, cwd, True
        if prompt_in_args:
            raise Refused(
                "fuori dal recinto: con Docker spento il prompt arriva solo su stdin, "
                "togli {prompt} dagli argomenti del comando"
            )
    final = host_argv(with_claude_deny(list(parts), cwd), prompt_in_args, exclude=(cwd,))
    if model:
        outside(agent, f"{argv_text(final)} (cartella {cwd})")
    return final, cwd, False
