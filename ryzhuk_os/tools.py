"""Comandi che un agente puo' far girare, dentro un recinto deciso dall'operatore.

Un agente che sa solo scrivere puo' solo consigliare. Uno che puo' lanciare un
comando legge un file, compila, lancia i test e dice cosa e' successo davvero
invece di cosa immagina che sarebbe successo. E' tutta li' la differenza fra un
consulente e un collega di lavoro.

E' anche la parte piu' pericolosa del programma, e non finge il contrario. Il
comando lo scrive un modello che prima ha letto qualcosa - una pagina, un file,
la battuta di un altro agente - quindi non e' sempre farina del suo sacco: del
testo che arriva da fuori puo' provare a guidarlo. Nessuno qui sa distinguere
un comando buono da uno cattivo, percio' le difese sono quelle noiose, che
valgono a prescindere dalle intenzioni:

    acceso a mano      solo per gli agenti su cui l'operatore ha messo `shell`
    dentro una cartella   `shellCwd` obbligatoria: senza, non parte niente
    solo cio' che e' in elenco   `shellAllow`: prefissi consentiti, decisi da te
    mai per sempre     un tempo massimo per comando, pochi comandi per risposta
    tutto scritto      comando e output finiscono nel filo, leggibili dopo

Il recinto non e' un ripiego in attesa di qualcosa di meglio: un agente che
compila e testa dentro la cartella di un progetto fa il novanta per cento del
lavoro utile, e la parte che gli resta preclusa - cancellare mezzo disco,
scaricare ed eseguire uno script, mandare in giro le chiavi - e' esattamente
quella che non vuoi che un modello faccia di sua iniziativa.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys

from . import sandbox
from .terminal_input_adapter import InvalidTerminalCommand, validate_terminal_command

FENCE = re.compile(r"```(?:shell|bash|sh|cmd|console)\s*\n(.*?)```", re.S)
CALL_FENCE = re.compile(r"```(?:strumento|tool)\s*\n(.*?)```", re.S)

TIMEOUT = 120.0  # secondi concessi a un comando
OUTPUT_LIMIT = 4000  # caratteri di output riportati all'agente
MAX_PER_REPLY = 4  # comandi eseguibili in una singola risposta
MAX_ROUNDS = 3  # quante volte un agente puo' vedere un esito e riprovare
MAX_CALLS_PER_REPLY = 4  # chiamate a strumenti in una singola risposta
CATALOG_LIMIT = 40  # strumenti descritti nel prompt: oltre, non li legge

TOOLS_PROTOCOL = """Hai degli strumenti. Per usarne uno scrivi:

```strumento
{{"connettore": "<nome>", "strumento": "<nome>", "argomenti": {{}}}}
```

Il risultato ti viene riportato: leggilo prima di dire com'e' andata. Puoi
chiamarne al massimo {max} per risposta. Usa solo quelli elencati qui sotto,
con gli argomenti che dichiarano: uno strumento inventato non viene chiamato.

STRUMENTI DISPONIBILI
{catalogo}"""

PROTOCOL = """Puoi far girare comandi, dentro limiti che non decidi tu.

Per eseguire, scrivi il comando cosi':

```shell
{esempio}
```

L'esito ti viene riportato: leggilo prima di dire com'e' andata, e non dare
per fatto cio' che non hai verificato.

Cartella di lavoro: {cwd}
Comandi permessi: {consentiti}
Un comando fuori da questo elenco viene rifiutato, non eseguito: se ti serve
altro, chiedilo all'operatore a parole invece di tentare.
Al massimo {max} comandi per risposta, {timeout} secondi ciascuno."""


def enabled(agent: dict) -> bool:
    """Un agente esegue comandi solo se l'operatore lo ha deciso per lui."""
    params = agent.get("params") or {}
    return bool(params.get("shell")) and bool(str(params.get("shellCwd") or "").strip())


def workdir(agent: dict) -> str:
    return str((agent.get("params") or {}).get("shellCwd") or "").strip()


def allowed(agent: dict) -> list[str]:
    """I prefissi consentiti. Una lista vuota vuol dire: niente."""
    raw = (agent.get("params") or {}).get("shellAllow") or []
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",")]
    return [str(item).strip() for item in raw if str(item).strip()]


def protocol(agent: dict) -> str:
    consentiti = allowed(agent)
    return PROTOCOL.format(
        esempio=(consentiti[0] if consentiti else "comando"),
        cwd=workdir(agent),
        consentiti=", ".join(consentiti) or "nessuno",
        max=MAX_PER_REPLY,
        timeout=int(TIMEOUT),
    )


def wanted_connectors(agent: dict) -> list[str]:
    """I connettori che l'operatore ha dato a questo agente."""
    raw = (
        (agent.get("params") or {}).get("connettori")
        or (agent.get("params") or {}).get("connectors")
        or []
    )
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",")]
    return [str(item).strip() for item in raw if str(item).strip()]


def describe(tool: dict) -> str:
    """Uno strumento in una riga: nome, cosa fa, cosa vuole."""
    schema = tool.get("inputSchema") or {}
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    arguments = ", ".join(
        (name + ("*" if name in required else "")) for name in list(properties)[:8]
    )
    description = (tool.get("description") or tool.get("title") or "").strip()
    description = " ".join(description.split())[:180]
    return f"- {tool['name']}({arguments}): {description}"


def catalog(available: list[tuple[str, list[dict]]]) -> str:
    """L'elenco come lo legge l'agente, raggruppato per connettore."""
    lines, counted = [], 0
    for name, tools in available:
        if not tools:
            continue
        lines.append(f"[{name}]")
        for tool in tools:
            if counted >= CATALOG_LIMIT:
                lines.append("  (elenco troncato)")
                break
            lines.append("  " + describe(tool))
            counted += 1
    return "\n".join(lines)


def _native_name(server: str, tool: str) -> str:
    """Un nome di funzione valido per ogni provider: lettere, cifre, _ e -."""
    cleaned = re.sub(r"[^0-9A-Za-z_-]", "_", f"{server}__{tool}")
    return cleaned[:64]


def native_schemas(
    available, provider: str
) -> tuple[list[dict], dict[str, tuple[str, str]]]:
    """Gli strumenti nella forma che un provider accetta come «tools».

    Restituisce gli schemi (Anthropic `input_schema`, OpenAI `parameters`) e una
    mappa che dal nome nativo risale a (connettore, strumento), per eseguire la
    chiamata quando il modello la fa davvero.
    """
    schemas = []
    by_name: dict[str, tuple[str, str]] = {}
    for server, tools in available:
        for tool in tools:
            name = _native_name(server, tool["name"])
            description = " ".join(
                (tool.get("description") or tool.get("title") or "").split()
            )
            input_schema = dict(tool.get("inputSchema") or {})
            input_schema.setdefault("type", "object")
            if provider == "anthropic":
                schemas.append(
                    {
                        "name": name,
                        "description": description,
                        "input_schema": input_schema,
                    }
                )
            else:
                schemas.append(
                    {
                        "type": "function",
                        "function": {
                            "name": name,
                            "description": description,
                            "parameters": input_schema,
                        },
                    }
                )
            by_name[name] = (server, tool["name"])
    return schemas, by_name


def parse_calls(text: str) -> list[dict]:
    """Le chiamate a strumenti scritte in una risposta."""
    found = []
    for match in CALL_FENCE.finditer(text or ""):
        body = match.group(1).strip()
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            continue
        for item in parsed if isinstance(parsed, list) else [parsed]:
            if isinstance(item, dict) and (item.get("strumento") or item.get("tool")):
                found.append(item)
    return found[:MAX_CALLS_PER_REPLY]


def parse(text: str) -> list[str]:
    """I comandi scritti in una risposta, nell'ordine in cui compaiono."""
    found = []
    for match in FENCE.finditer(text or ""):
        for line in match.group(1).strip().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                found.append(line)
    return found[:MAX_PER_REPLY]


def split_command(command: str) -> list[str]:
    """Una riga di comando nelle sue parole, uguale su Windows e su POSIX.

    `shlex` con `posix=False` conserva le virgolette attorno agli argomenti
    (e `posix=True` mangia le barre dei percorsi Windows), quindi da solo non
    va bene ne' in un senso ne' nell'altro. Si divide con `posix=False` e si
    tolgono le virgolette che quello lascia attorno agli argomenti quotati.
    """
    parts = shlex.split(command, posix=not sys.platform.startswith("win"))
    if sys.platform.startswith("win"):
        parts = [
            p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p
            for p in parts
        ]
    return parts


def permitted(command: str, allow: list[str]) -> tuple[bool, str]:
    """Il comando e' fra quelli consentiti, ed e' uno solo?

    Concatenare (`&&`, `;`, `|`) o ridirigere permetterebbe di far passare un
    comando vietato in coda a uno permesso, quindi la riga deve contenere un
    comando e basta. Il confronto e' sui primi token, cosi' `git` consente
    `git status` ma non `gitosi-qualunque-cosa`.
    """
    try:
        command = validate_terminal_command(command).strip()
    except InvalidTerminalCommand as error:
        return False, f"input terminale non valido: {error}"
    if not allow:
        return False, "nessun comando e' stato consentito a questo agente"
    for symbol in ("&&", "||", ";", "|", ">", "<", "`", "$(", "\n"):
        if symbol in command:
            return False, (
                f"il comando contiene «{symbol}»: si esegue un solo"
                " comando per riga, senza concatenazioni ne'"
                " ridirezioni"
            )
    try:
        parts = split_command(command)
    except ValueError as error:
        return False, f"comando illeggibile: {error}"
    if not parts:
        return False, "comando vuoto"
    for prefix in allow:
        wanted = split_command(prefix)
        if wanted and parts[: len(wanted)] == wanted:
            return True, ""
    return False, (f"«{
        parts[0]}» non e' fra i comandi consentiti ({
        ', '.join(allow)})")


def run(
    command: str, cwd: str, timeout: float = TIMEOUT, sandboxed: bool = False
) -> dict:
    """Esegue un comando gia' autorizzato e riporta cosa e' successo.

    Niente shell di sistema: il comando viene passato come lista di argomenti,
    cosi' quello che e' stato autorizzato e' esattamente quello che parte.
    Se e' chiesto il recinto Docker e Docker c'e', il comando gira dentro un
    contenitore usa-e-getta senza rete; altrimenti si resta nel recinto di prima.
    """
    parts = split_command(command)
    argv = parts
    if sandboxed:
        argv = sandbox.wrap(parts, cwd, strict=True) if sandboxed else parts
    try:
        done = subprocess.run(
            argv,
            cwd=cwd,
            timeout=timeout,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )
        output = (done.stdout or "").strip()
        return {
            "command": command,
            "code": done.returncode,
            "output": output[:OUTPUT_LIMIT],
            "truncated": len(output) > OUTPUT_LIMIT,
        }
    except subprocess.TimeoutExpired:
        return {
            "command": command,
            "code": None,
            "output": f"fermato: non ha finito entro {int(timeout)}s",
            "truncated": False,
        }
    except (OSError, ValueError) as error:
        return {
            "command": command,
            "code": None,
            "output": f"non eseguito: {error}",
            "truncated": False,
        }


def execute(agent: dict, commands: list[str]) -> list[dict]:
    """Passa al vaglio e poi esegue. Un rifiuto e' un esito come un altro."""
    allow = allowed(agent)
    cwd = workdir(agent)
    sandboxed = bool((agent.get("params") or {}).get("sandbox"))
    results = []
    for command in commands:
        ok, why = permitted(command, allow)
        if not ok:
            results.append(
                {
                    "command": command,
                    "code": None,
                    "output": "rifiutato: " + why,
                    "truncated": False,
                    "refused": True,
                }
            )
            continue
        results.append(run(command, cwd, sandboxed=sandboxed))
    return results


def report(results: list[dict]) -> str:
    """L'esito come lo legge l'agente: piano, completo, senza sconti."""
    parts = []
    for result in results:
        if result.get("refused"):
            head = "RIFIUTATO"
        elif result["code"] is None:
            head = "non concluso"
        else:
            head = "uscito con " + str(result["code"])
        body = result["output"] or "(nessun output)"
        if result.get("truncated"):
            body += f"\n[...output troncato a {OUTPUT_LIMIT} caratteri]"
        parts.append(f"$ {result['command']}\n[{head}]\n{body}")
    return "\n\n".join(parts)
