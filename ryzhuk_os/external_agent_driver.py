# Adattato in parte da claude-agent-sdk-python/src/claude_agent_sdk/_internal/transport/
# subprocess_cli.py (MIT, commit 57b4e4bec917aa2f040e0c4d904b121759abe55e): costruzione degli
# argomenti di `claude -p` in stream-json e lettura riga per riga. Senza il controllo della
# versione minima (riga 42) e senza la pulizia con SIGTERM all'uscita (righe 60-72): qui il
# processo e tutti i figli si uccidono subito (freno, riserva, tempo), su Windows e su Linux.
"""Il driver degli agenti esterni a riga di comando (S16b).

Prende il posto del ramo «CLI esterna» di `providers._terminal`: Claude Code, Codex, Gemini CLI
e Copilot CLI partono solo da qui (regola AST `EXTERNAL_CLI_DRIVER`). L'ordine di un avvio:

1. argomenti controllati (nessuna chiave, nessun prompt, nessun lanciatore);
2. freno e pausa dell'agente;
3. contratto della corsa (`ExternalAgentRun`) e riserva della porta dei costi in modo chiave API;
4. permesso `agenti_esterni` con la riga nel registro firmato (`Gate.check`);
5. copia del progetto in una cartella nuova: la CLI lavora li', il checkout non cambia;
6. eseguibile dal PATH, mai dalla cartella corrente ne' dalla copia;
7. Claude Code: `-p`, stream-json, `--permission-prompt-tool mcp__ryzhuk__approve`,
   `--max-budget-usd` in modo chiave API, `--resume` se chiesto;
8. una sentinella rilegge freno, annullo, tempo e spesa: uno solo basta a uccidere l'albero.

Lo strumento `approve` (in `mcp_server.py`) trova la corsa dal gettone scritto nella
configurazione MCP della CLI (`bind`): il gettone vale solo per la corsa e solo finche' dura.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import cost_governor, enclosure, external_agent_env, sandbox, worktree
from .contracts.common import ContractValidationError
from .contracts.external_agent import (
    AccessMode,
    CostCounter,
    ExternalAgentRun,
    ExternalCli,
)
from .external_agent_stream import StreamReader
from .gate import Denied, Gate
from .tools import split_command

START_KEY = "agenti_esterni"
TOOL_KEY = "agenti_esterni_strumenti"
APPROVE_TOOL = "mcp__ryzhuk__approve"
RUN_HEADER = "X-Ryzhuk-Run"
DEFAULT_TIMEOUT = 1800.0
TICK = 0.2
DETAIL_MAX = 600

KEYS_HINT = (
    " (la CLI parte senza le chiavi dell'ambiente, come *_API_KEY o ANTHROPIC_BASE_URL: "
    "accedi con l'abbonamento della CLI oppure usa un agente esterno in modo chiave API)"
)

_PROVIDERS = {
    ExternalCli.CLAUDE_CODE: "anthropic",
    ExternalCli.CODEX: "openai",
    ExternalCli.GEMINI_CLI: "google",
    ExternalCli.COPILOT_CLI: "github",
}
_RESUME = re.compile(r"^[A-Za-z0-9-]{1,128}$")
# Elenco chiuso delle opzioni di Claude Code che il capo puo' scrivere, con quanti valori
# prendono (-1: piu' valori, fino alla prossima opzione). Tutto il resto (permessi, MCP,
# impostazioni, cartelle aggiunte, ripresa, plugin) lo decide la plancia o salterebbe `approve`.
_CLAUDE_ALLOWED = {
    "-p": 0,
    "--print": 0,
    "--verbose": 0,
    "--output-format": 1,
    "--model": 1,
    "--fallback-model": 1,
    "--append-system-prompt": 1,
    "--system-prompt": 1,
    "--max-turns": 1,
    "--disallowedTools": -1,
    "--disallowed-tools": -1,
}
# le mette il driver: se il capo le scrive uguali non si ripetono
_CLAUDE_DRIVER_SET = {"--output-format": "stream-json", "--verbose": ""}


class DriverError(RuntimeError):
    """Una corsa che non parte o che e' stata fermata, con il motivo per il capo."""


# -- aggancio alla plancia -------------------------------------------------

_settings: dict = {"gate": None, "approvals_url": ""}
_local = threading.local()


def install(gate=None, approvals_url: str | None = None) -> None:
    """Il pannello dei permessi (dall'hub) e l'indirizzo di `approve` (dal server)."""
    if gate is not None:
        _settings["gate"] = gate
    if approvals_url is not None:
        _settings["approvals_url"] = str(approvals_url or "")


@contextmanager
def working(gate, reservation=None) -> Iterator[None]:
    """Il pannello e la riserva di chi lavora in questo thread (l'hub, `_metered_run`)."""
    previous = (getattr(_local, "gate", None), getattr(_local, "reservation", None))
    _local.gate = gate if gate is not None else previous[0]
    _local.reservation = reservation
    try:
        yield
    finally:
        _local.gate, _local.reservation = previous


def halted(gate, agent: dict) -> str:
    """Il motivo del freno (pannello o pausa dell'agente, poi recinto), "" se si puo' andare."""
    return gate.brake(agent) or enclosure.halted(agent)


def _gate():
    return getattr(_local, "gate", None) or _settings["gate"]


# -- gettoni per `approve` -------------------------------------------------


@dataclass(frozen=True)
class Binding:
    """La corsa a cui risponde `approve`: agente, pannello e segreti da togliere dal registro."""

    agent: dict
    gate: Gate
    run_id: str
    secrets: tuple[str, ...] = ()


_bindings: dict[str, Binding] = {}
_bindings_lock = threading.Lock()


def bind(agent: dict, gate, run_id: str, secret_values: Sequence[str] = ()) -> str:
    token = secrets.token_urlsafe(32)
    clean = tuple(str(s) for s in secret_values if str(s or "").strip())
    with _bindings_lock:
        _bindings[token] = Binding(dict(agent or {}), gate, str(run_id), clean)
    return token


def unbind(token: str) -> None:
    with _bindings_lock:
        _bindings.pop(str(token or ""), None)


def binding(token: str) -> Binding | None:
    """La corsa del gettone, confrontato a tempo costante; None se sconosciuto o finito."""
    wanted = str(token or "").encode("utf-8")
    if not wanted:
        return None
    with _bindings_lock:
        items = list(_bindings.items())
    found = None
    for known, value in items:
        if hmac.compare_digest(known.encode("utf-8"), wanted):
            found = value
    return found


# -- contratto e costi -----------------------------------------------------


def _parts(agent: dict) -> list[str]:
    command = ((agent or {}).get("params") or {}).get("command") or ""
    if isinstance(command, str):
        return split_command(command)
    return [str(p) for p in command]


def is_external(agent: dict) -> bool:
    """Un agente `terminal` che lancia Claude Code, Codex, Gemini CLI o Copilot CLI."""
    if (agent or {}).get("kind") != "terminal":
        return False
    return external_agent_env.external_cli(_parts(agent)) is not None


def _options(agent: dict) -> dict:
    value = ((agent or {}).get("params") or {}).get("external")
    return value if isinstance(value, dict) else {}


def contract(agent: dict, cli: ExternalCli, run_id: str, folder: str) -> ExternalAgentRun:
    """La corsa come contratto: modo d'accesso, fornitore, contatore, budget, esclusioni."""
    options = _options(agent)
    extra: dict = {}
    if options.get("exclusions"):
        extra["exclusions"] = tuple(options["exclusions"])
    try:
        return ExternalAgentRun(
            run_id=run_id,
            cli=cli,
            access_mode=options.get("accessMode") or AccessMode.SUBSCRIPTION,
            provider=options.get("provider") or _PROVIDERS[cli],
            worktree=folder,
            cost_counter=options.get("costCounter") or CostCounter.NONE,
            budget_usd=options.get("budgetUsd") or 0,
            permission_tool=APPROVE_TOOL if cli is ExternalCli.CLAUDE_CODE else "",
            **extra,
        )
    except ContractValidationError as error:
        raise DriverError(f"agente esterno non configurato bene: {error}") from None


def reserve(store, agent: dict, mission_spent_usd: float = 0.0):
    """La riserva della porta dei costi per una corsa in modo chiave API; None in abbonamento.

    La tiene l'hub (`_metered_run`) e la chiude una volta sola con `settle`: il driver ne legge
    solo il tetto. Con il budget della corsa la stima e' tutto il budget.
    """
    cli = external_agent_env.external_cli(_parts(agent))
    if cli is None:
        return None
    run = contract(agent, cli, "riserva", "(da preparare)")
    if run.access_mode is AccessMode.SUBSCRIPTION:
        return None
    return cost_governor.guard(
        store,
        cost_governor.GovernorRequest(
            provider=run.provider,
            model=str(agent.get("model") or cli.value),
            budget_usd=run.budget_usd or None,
            mission_spent_usd=mission_spent_usd,
            detail=f"agente esterno {cli.value}",
        ),
        agent=agent,
        purpose="agente esterno",
    )


# S17: contatori di spesa in tempo reale, verificati per ciascuna CLI. Claude Code conta dal suo
# stream-json e ha `--max-budget-usd`. Per Codex, Gemini CLI e Copilot CLI nessuno: ccusage
# (`ccusage_bridge.py`) legge i loro registri a posteriori e non ferma una corsa a meta'.
REALTIME_COUNTERS: dict[ExternalCli, frozenset[CostCounter]] = {
    ExternalCli.CLAUDE_CODE: frozenset(CostCounter),
    ExternalCli.CODEX: frozenset(),
    ExternalCli.GEMINI_CLI: frozenset(),
    ExternalCli.COPILOT_CLI: frozenset(),
}
# Scelta del capo sull'agente: senza contatore, chiedere ogni volta e pagare tutta la riserva.
PESSIMISTIC_OPTION = "pessimisticCharge"
REALTIME = "tempo-reale"
PESSIMISTIC = "pessimistico"


def counter_rule(run: ExternalAgentRun, options: dict) -> str:
    """Come si conta la spesa della corsa: "" in abbonamento, `REALTIME` o `PESSIMISTIC`.

    In modo chiave API una CLI senza contatore in tempo reale e' bloccata (`DriverError`),
    a meno che il capo abbia scelto l'addebito pessimistico per quell'agente. Nel dubbio: bloccata.
    """
    if run.access_mode is AccessMode.SUBSCRIPTION:
        return ""
    if run.cost_counter in REALTIME_COUNTERS.get(run.cli, frozenset()):
        return REALTIME
    if options.get(PESSIMISTIC_OPTION) is True:
        return PESSIMISTIC
    raise DriverError(
        f"in modo chiave API {run.cli.value} parte solo con un contatore in tempo reale, e "
        "non ne ha uno (ccusage legge i registri a corsa finita): usa l'abbonamento della CLI "
        "oppure scegli l'addebito pessimistico, che chiede ogni volta e paga tutta la riserva"
    )


def _cap(run: ExternalAgentRun, rule: str) -> float:
    """Il tetto della corsa in dollari; 0 = nessun tetto (abbonamento)."""
    if not rule:
        return 0.0
    reservation = getattr(_local, "reservation", None)
    if reservation is None or getattr(reservation, "decision", "") != "allow":
        raise DriverError(
            "in modo chiave API l'agente esterno parte solo con una riserva della porta dei costi"
        )
    estimate = float(getattr(reservation, "estimated_cost_usd", 0) or 0)
    if rule == PESSIMISTIC:
        cap = estimate  # tutta la riserva: nessuno conta la spesa durante la corsa
    else:
        cap = min(run.budget_usd, estimate) if run.budget_usd > 0 and estimate > 0 else estimate
    if cap <= 0:
        raise DriverError("la riserva della porta dei costi non ha un tetto: la CLI non parte")
    return cap


def _release() -> None:
    """La CLI non e' partita: la riserva si chiude senza spesa (il saldo dell'hub la salta)."""
    reservation = getattr(_local, "reservation", None)
    if reservation is not None and getattr(reservation, "decision", "") == "allow":
        cost_governor.release(reservation)


def _ask_pessimistic(gate, agent: dict, run: ExternalAgentRun, cap: float, shown: str) -> None:
    """Addebito pessimistico: il capo dice si' ogni volta, il silenzio e' un no."""
    detail = (
        f"{run.cli.value} in modo chiave API senza contatore in tempo reale: addebito "
        f"pessimistico di tutta la riserva ({cap:.4f}$). {shown}"
    )[:DETAIL_MAX]
    if not gate.ask(agent, START_KEY, detail, tag=run.run_id):
        gate.store.note_action(START_KEY, "negato", agent, detail, "nessuna approvazione")
        _release()
        raise DriverError(
            f"addebito pessimistico non approvato dal capo: {run.cli.value} non parte"
        )
    gate.store.note_action(START_KEY, "approvato", agent, detail)


# -- argomenti di Claude Code ----------------------------------------------


def claude_argv(
    parts: Sequence[str],
    *,
    cap_usd: float = 0.0,
    mcp_config: str = "",
    resume: str = "",
) -> list[str]:
    """`claude -p` in stream-json, con `approve`, il tetto di spesa e la ripresa di sessione."""
    given = [str(p) for p in parts]
    out = [given[0]] if given else ["claude"]
    out.extend(_claude_options(given[1:]))
    if not any(arg in ("-p", "--print") for arg in out[1:]):
        out.insert(1, "-p")
    out += ["--output-format", "stream-json", "--verbose"]
    if mcp_config:
        out += [
            "--mcp-config",
            mcp_config,
            "--strict-mcp-config",
            "--permission-prompt-tool",
            APPROVE_TOOL,
        ]
    if cap_usd > 0:
        out += ["--max-budget-usd", f"{cap_usd:.4f}"]
    resume = str(resume or "").strip()
    if resume:
        if not _RESUME.match(resume):
            raise DriverError("sessione da riprendere non valida: solo lettere, cifre e trattini")
        out += ["--resume", resume]
    return out


def _refuse(name: str) -> DriverError:
    return DriverError(
        f"l'opzione «{name[:60]}» di Claude Code non e' fra quelle ammesse: la decide la "
        "plancia, toglila (il compito va nel prompt, non negli argomenti)"
    )


def _claude_options(args: Sequence[str]) -> list[str]:
    """Le opzioni scritte dal capo, controllate contro l'elenco chiuso `_CLAUDE_ALLOWED`."""
    kept: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        name, has_value, inline = arg.partition("=")
        arity = _CLAUDE_ALLOWED.get(name)
        if arity is None or (has_value and arity == 0):
            raise _refuse(name)
        values: list[str] = [inline] if has_value else []
        index += 1
        if arity == 1 and not has_value:
            if index >= len(args) or args[index].startswith("-"):
                raise _refuse(name)
            values.append(args[index])
            index += 1
        elif arity == -1 and not has_value:
            while index < len(args) and not args[index].startswith("-"):
                values.append(args[index])
                index += 1
            if not values:
                raise _refuse(name)
        if name in _CLAUDE_DRIVER_SET:
            if values and values != [_CLAUDE_DRIVER_SET[name]]:
                raise _refuse(f"{name} {' '.join(values)}")
            continue  # la mette il driver
        kept.extend([arg] if has_value else [arg, *values])
    return kept


def _write_mcp_config(path: Path, url: str, token: str) -> None:
    config = {
        "mcpServers": {"ryzhuk": {"type": "http", "url": url, "headers": {RUN_HEADER: token}}}
    }
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(config, handle)


# -- processo ----------------------------------------------------------------


def kill_tree(process) -> None:
    """Uccide il processo e tutti i suoi figli (gruppo su Linux, `taskkill /T` su Windows)."""
    if sys.platform.startswith("win"):
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        process.kill()
    except OSError:
        pass


def _kill(process) -> None:
    """`kill_tree` che non si rompe: se fallisce resta almeno l'uccisione del processo."""
    try:
        kill_tree(process)
    except Exception:  # noqa: BLE001 - fermare la CLI conta piu' del motivo del guasto
        try:
            process.kill()
        except Exception:  # noqa: BLE001, S110 - processo gia' finito
            pass


def _run_secrets(env, *extra: str) -> list[str]:
    """I segreti della corsa: le chiavi nell'ambiente della CLI e quelle date a parte."""
    found = [str(v) for k, v in (env or {}).items() if k.endswith(("_API_KEY", "_TOKEN"))]
    return found + [str(e) for e in extra if e]


def _group_options() -> dict:
    if sys.platform.startswith("win"):
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    return {"start_new_session": True}


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _folders(agent: dict, run_id: str) -> tuple[Path, Path, Path]:
    """Progetto, cartella dell'agente e copia di lavoro (dentro la cartella dell'agente)."""
    params = (agent or {}).get("params") or {}
    model = enclosure.model_chosen(agent)
    try:
        source = enclosure.choose_cwd(agent, params.get("cwd"), project=not model)
        home = enclosure.empty_workdir(str((agent or {}).get("id") or ""))
    except enclosure.Refused as refused:
        raise DriverError(str(refused)) from None
    return Path(source), Path(home), Path(home) / f"esterno-{run_id}"


def _copy(agent: dict, gate, source: Path, home: Path, target: Path, run) -> None:
    """La copia del progetto dove lavora la CLI: il checkout non cambia prima dell'ok."""
    if _same(str(source), str(home)):
        target.mkdir(mode=0o700)  # nessun progetto: una cartella vuota
        return
    try:
        worktree.snapshot_for_external_agent(
            source, target, lambda: halted(gate, agent), exclusions=run.exclusions
        )
    except worktree.SnapshotRefused as refused:
        raise DriverError(f"copia del progetto non riuscita: {refused}") from None


def _fingerprint(folder: Path) -> dict[str, tuple[int, int]] | None:
    """Percorso -> (dimensione, ora di modifica) di tutto cio' che c'e' nella copia."""
    if not folder.is_dir():
        return None
    seen: dict[str, tuple[int, int]] = {}
    for root, dirs, files in os.walk(folder):
        for name in dirs + files:
            path = os.path.join(root, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            seen[os.path.relpath(path, folder)] = (info.st_size, info.st_mtime_ns)
    return seen


def _tidy_copy(target: Path, before: dict[str, tuple[int, int]] | None) -> None:
    """Toglie la copia se la CLI non ha cambiato niente (o non e' partita); se no resta per il capo."""
    if not target.exists():
        return
    if before is not None and _fingerprint(target) != before:
        return  # modifiche che il capo deve ancora vedere
    shutil.rmtree(target, ignore_errors=True)


# una coda di fine corsa da almeno tanti caratteri, che puo' essere l'inizio di un segreto,
# esce coperta; piu' corta esce com'e' (come il minimo di `external_agent_env`)
_TAIL_COVERED = 8


class _Masked:
    """L'uscita verso la chat con i valori dei segreti della corsa coperti (S16b).

    Una chiave puo' arrivare spezzata fra due pezzi: la coda di un pezzo che potrebbe essere
    l'inizio di un segreto si tiene da parte e si unisce al pezzo dopo, sullo stesso canale.
    """

    def __init__(self, emit, secrets: Sequence[str]) -> None:
        self._emit = emit
        self._secrets = external_agent_env.known_secrets(secrets)
        self._tails: dict[tuple, str] = {}

    def __call__(self, text, *channel) -> None:
        if not self._secrets:
            self._emit(text, *channel)
            return
        buffer = external_agent_env.mask_known(
            self._tails.pop(channel, "") + str(text or ""), self._secrets
        )
        hold = self._held(buffer)
        if hold:
            self._tails[channel] = buffer[-hold:]
            buffer = buffer[:-hold]
        if buffer:
            self._emit(buffer, *channel)

    def _held(self, buffer: str) -> int:
        best = 0
        for secret in self._secrets:
            for size in range(min(len(secret) - 1, len(buffer)), best, -1):
                if buffer.endswith(secret[:size]):
                    best = size
                    break
        return best

    def flush(self) -> None:
        """A fine corsa: una coda lunga che sembra l'inizio di una chiave non esce."""
        tails, self._tails = self._tails, {}
        for channel, tail in tails.items():
            shown = external_agent_env.REMOVED if len(tail) >= _TAIL_COVERED else tail
            self._emit(shown, *channel)


@dataclass
class _Outcome:
    reason: str = ""
    kind: str = ""


def run_cli(
    agent: dict,
    secret: str,
    prompt: str,
    parts: Sequence[str],
    on_chunk,
    cancelled: Callable[[], bool] = lambda: False,
    register: Callable[[object], None] = lambda _p: None,
) -> dict:
    """Una corsa di una CLI esterna: l'uso torna come da `providers.run`, l'errore come DriverError."""
    gate = _gate()
    if gate is None:
        raise DriverError(
            "l'agente esterno parte solo dalla plancia: manca il pannello dei permessi"
        )
    parts = [str(p) for p in parts]
    cli = external_agent_env.external_cli(parts)
    if cli is None:
        raise DriverError("questo comando non e' una CLI di agente esterno")
    problem = external_agent_env.argv_problem(parts, prompt, (secret,))
    if problem:
        raise DriverError(problem)
    runner = external_agent_env.launcher(parts)
    if runner:
        raise DriverError(
            f"la CLI dell'agente esterno parte dal suo eseguibile installato nel PATH, non "
            f"dal lanciatore «{runner}»: un lanciatore puo' prendere il pacchetto da "
            "node_modules del progetto"
        )
    stopped = halted(gate, agent)
    if stopped:
        raise DriverError(stopped)

    run_id = uuid.uuid4().hex[:12]
    source, home, target = _folders(agent, run_id)
    run = contract(agent, cli, run_id, str(target))
    try:
        rule = counter_rule(run, _options(agent))
    except DriverError:
        _release()
        raise
    cap = _cap(run, rule)
    key = str(secret or "") if run.access_mode is AccessMode.API_KEY else ""
    if not (enclosure.model_chosen(agent) and sandbox.available()):
        # dal PATH, mai dal progetto ne' dalla cartella dell'agente (dove finisce la copia)
        try:
            found = external_agent_env.executable(parts[0], str(source))
            parts = [external_agent_env.executable(found, str(home)), *parts[1:]]
        except enclosure.Refused as refused:
            raise DriverError(str(refused)) from None
    shown = external_agent_env.redact(
        f"{enclosure.argv_text(parts)} (progetto {source}, copia {target})", (secret,)
    )
    try:
        gate.check(agent, START_KEY, shown[:DETAIL_MAX])
    except Denied as denied:
        raise DriverError(str(denied)) from None
    if rule == PESSIMISTIC:
        _ask_pessimistic(gate, agent, run, cap, shown)

    token, config = "", home / f"esterno-{run_id}.mcp.json"
    before: dict[str, tuple[int, int]] | None = None
    try:
        _copy(agent, gate, source, home, target, run)
        before = _fingerprint(target)
        if cli is ExternalCli.CLAUDE_CODE:
            url = str(_settings["approvals_url"] or "")
            if url:
                token = bind(agent, gate, run_id, (key,))
                _write_mcp_config(config, url, token)
            parts = claude_argv(
                parts,
                cap_usd=cap,
                mcp_config=str(config) if url else "",
                resume=str(_options(agent).get("resume") or ""),
            )
        inside = dict(agent, params={**((agent or {}).get("params") or {}), "cwd": str(target)})
        final, cwd, _confined = enclosure.prepare(inside, parts, False)
        env = external_agent_env.environment(run, key)
        # solo Claude Code parla stream-json; le altre CLI passano riga per riga come testo
        reader = (
            StreamReader(run.provider, _run_secrets(env, key))
            if cli is ExternalCli.CLAUDE_CODE
            else None
        )
        call = (final, cwd, env, prompt, cap)
        usage = _drive(agent, gate, call, reader, on_chunk, cancelled, register)
        if rule == PESSIMISTIC:
            # nessun contatore: si paga tutta la riserva, anche se la CLI ha speso meno
            usage["costUsd"] = round(cap, 6)
            usage["costDeclared"] = True
        return usage
    except enclosure.Refused as refused:
        raise DriverError(str(refused)) from None
    finally:
        unbind(token)
        gate.withdraw(run_id)  # una richiesta rimasta in attesa vale un no
        try:
            config.unlink()
        except OSError:
            pass
        _tidy_copy(target, before)


def _drive(agent, gate, call, structured, on_chunk, cancelled, register) -> dict:
    final, cwd, env, prompt, cap = call
    params = (agent or {}).get("params") or {}
    limit = float(params.get("timeoutSeconds") or DEFAULT_TIMEOUT)
    reader = structured if structured is not None else StreamReader()
    outcome = _Outcome()
    done = threading.Event()
    errors: list[str] = []
    # la chiave della corsa non arriva alla chat, neanche spezzata fra due righe
    masked = _Masked(on_chunk, _run_secrets(env))

    def stop(kind: str, reason: str, process) -> None:
        if not outcome.kind:
            outcome.kind, outcome.reason = kind, reason
        _kill(process)

    # fra la copia e l'avvio il capo puo' aver tirato il freno
    braked = halted(gate, agent)
    if braked:
        raise DriverError(f"{braked}: la CLI non e' partita")
    with subprocess.Popen(
        final,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
        env=env,
        **_group_options(),
    ) as process:
        register(process)
        assert process.stdin is not None and process.stdout is not None
        assert process.stderr is not None
        deadline = time.monotonic() + limit

        def watch() -> None:
            try:
                while not done.wait(TICK):
                    braked = halted(gate, agent)
                    if braked:
                        stop("freno", braked, process)
                    elif cancelled():
                        stop("annullato", "", process)
                    elif cap > 0 and reader.spent_usd() >= cap:
                        stop("spesa", f"{reader.spent_usd():.4f}$ su {cap:.4f}$", process)
                    elif time.monotonic() > deadline:
                        stop("tempo", f"non ha finito entro {int(limit)}s", process)
                    if outcome.kind:
                        return
            except Exception:  # noqa: BLE001 - senza sorveglianza la corsa non continua
                stop("guasto", "la sorveglianza della corsa si e' interrotta", process)

        def drain() -> None:
            text = process.stderr.read() if process.stderr else ""
            errors.append(text or "")

        sentinel = threading.Thread(target=watch, name="esterno-sentinella", daemon=True)
        reader_thread = threading.Thread(target=drain, name="esterno-stderr", daemon=True)
        sentinel.start()
        reader_thread.start()
        try:
            try:
                process.stdin.write(prompt)
                process.stdin.close()
            except OSError:
                pass  # la CLI puo' non leggere stdin: conta l'uscita
            for line in process.stdout:
                if structured is None:
                    masked(line)
                    continue
                reader.feed_line(line, masked)
                if cap > 0 and reader.spent_usd() >= cap:
                    stop("spesa", f"{reader.spent_usd():.4f}$ su {cap:.4f}$", process)
                if outcome.kind:
                    break
            masked.flush()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _kill(process)
                process.wait(timeout=5)
        except BaseException:
            _kill(process)  # un guasto qui non lascia la CLI viva ne' l'uscita appesa
            raise
        finally:
            done.set()
            sentinel.join(timeout=2)
        reader_thread.join(timeout=2)
        code = process.returncode
    return _result(outcome, reader, code, "".join(errors), cap, env)


def _result(outcome: _Outcome, reader: StreamReader, code, stderr: str, cap: float, env) -> dict:
    secret_values = _run_secrets(env)
    if outcome.kind == "spesa":
        raise DriverError(f"riserva esaurita ({outcome.reason}): la CLI e' stata fermata")
    if outcome.kind == "freno":
        raise DriverError(f"{outcome.reason}: la CLI e' stata fermata")
    if outcome.kind == "tempo":
        raise DriverError(f"la CLI {outcome.reason}: fermata")
    if outcome.kind == "guasto":
        raise DriverError(f"{outcome.reason}: la CLI e' stata fermata")
    usage = reader.usage()
    if cap > 0:
        usage["costUsd"] = round(reader.spent_usd(), 6)
    if outcome.kind == "annullato":
        return usage
    if reader.result_error:
        raise DriverError(external_agent_env.redact(reader.result_error, secret_values))
    if code not in (0, None):
        # prima si copre, poi si taglia: una chiave tagliata non la riconosce piu' nessuno
        reason = external_agent_env.redact(stderr.strip(), secret_values)[:400]
        raise DriverError((reason or f"la CLI e' uscita con {code}") + KEYS_HINT)
    return usage
