"""An agent that directs the others: it picks them, configures them, makes
them work, reads what came out and decides what to do next.

The director talks in plain text and acts through one fenced block of JSON.
That choice is deliberate: native tool calling would tie this to the two or
three services that implement it, while every agent here - an API, a command
line, a logged-in browser tab - can write a block of JSON. The protocol is the
same for all of them, so the chair can be given to whoever deserves it.

What it may do is not what it asks for, it is what this module allows. A
director that assembles its own team must not also hold the shell: agents of
kind `terminal` and `browser` are refused unless the operator turned them on
for that mission, credentials can be attached but never read or created, and
nothing is ever deleted - an agent is switched off, so the operator can see
what happened and turn it back on. Every action taken, and every refusal, is
written into the mission's own thread where it can be read afterwards.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid

from . import alerts, cost_governor, permissions, providers, router
from . import files as project_files
from .hub import (
    AUTO_MAX_TURNS,
    COMPACT_SYSTEM,
    CONTEXT_BUDGET,
    compose_identity,
    estimate_tokens,
    fit_to_budget,
)
from .mission_contracts import update_from_mission_result, work_order_for_mission
from .native_edit import EditConflict, NativeEditError, NativeEditor

# 0 vuol dire «nessun tetto»: la missione va avanti finche' l'obiettivo non e'
# raggiunto o l'operatore non la ferma. Un tetto esiste solo se viene impostato
# in modo esplicito dall'operatore, mai per scelta nostra.
MAX_ROUNDS = 0  # 0 = mosse illimitate
MAX_AGENTS = 0  # 0 = agenti illimitati
MAX_ROOM_ROUNDS = 0  # 0 = giri di stanza illimitati per mossa
SHELL_PARAMS = {"shell", "shellCwd", "shellAllow", "sandbox"}

ALLOWED_PARAMS = {
    # api
    "temperature",
    "maxTokens",
    "contextBudget",
    "cache",
    "memory",
    "summarizer",
    "connettori",
    # comandi, solo quando la missione li consente
    *SHELL_PARAMS,
    # terminal
    "command",
    "cwd",
    "promptOnStdin",
    "streamJson",
    "timeoutSeconds",
    # browser
    "url",
    "inputSelector",
    "replySelector",
    "profileDir",
    "headless",
    "waitTicks",
}

REPLY_EXCERPT = 1200  # caratteri di risposta riportati al capo

ACTIVE: set[str] = set()  # missioni in corso, per la pagina
MAX_RESUME_LOG = 20  # quante mosse passate rilegge chi riprende
ACTIVE_LOCK = threading.Lock()
LIVE: dict[str, "Mission"] = {}  # le missioni che girano, per poterle fermare

BLOCK = re.compile(r"```(?:hub|json)?\s*(\[.*?\]|\{.*?\})\s*```", re.S)

PROTOCOL = """Dirigi una squadra di agenti per portare a termine un obiettivo.

Ragiona in italiano, brevemente. Quando vuoi agire, scrivi UN SOLO blocco cosi':

```hub
[{"azione": "...", ...}]
```

Azioni disponibili:

- {"azione": "crea_agente", "nome": "...", "tipo": "api", "provider": "<uno di quelli attivi>", "modello": "...", "chiave": "<id credenziale>", "ruolo": "...", "capacita": ["..."], "istruzioni": "...", "parametri": {}}
- {"azione": "configura", "agente": "<nome>", "ruolo": "...", "istruzioni": "...", "modello": "..."}
- {"azione": "spegni_agente", "agente": "<nome>"}
- {"azione": "crea_stanza", "nome": "...", "argomento": "...", "membri": ["<nome>", "<nome>"]}
- {"azione": "fai_parlare", "stanza": "<nome>", "messaggio": "...", "giri": 1}
- {"azione": "chiedi", "agente": "<nome>", "messaggio": "..."}
- {"azione": "richiedi", "cosa": "..."}
- {"azione": "leggi_file", "percorso": "..."}
- {"azione": "scrivi_file", "percorso": "...", "testo": "...", "sha256_atteso": "<SHA-256 restituito da leggi_file>"}
- {"azione": "scrivi_file", "percorso": "nuovo.py", "testo": "...", "nuovo": true}  (solo creazione; mai sovrascrittura)
- {"azione": "affida", "agente": "<nome>", "obiettivo": "..."}
- {"azione": "instrada", "messaggio": "..."}
- {"azione": "fine", "motivo": "..."}

Regole che non puoi aggirare:
- Usa solo le credenziali dell'elenco, indicandone l'id. Non puoi crearne ne' leggerle.
- Scegli provider e modello fra quelli elencati come attivi, usando i dati accanto a ogni modello (prezzo, fascia, Elo): un modello economico per il lavoro ripetitivo, uno forte per il giudizio e la sintesi finale. Mischiare servizi diversi nella stessa squadra e' normale e spesso e' la scelta giusta.
- I tipi di agente che puoi creare sono elencati sotto LIMITI: se ne chiedi uno non consentito ti viene rifiutato.
- Riusa un agente che c'e' gia' invece di crearne un doppione.
- Dai a ogni agente un ruolo stretto e capacita' esplicite: un agente generico non serve a niente.
- Lavora sui file del progetto con leggi_file e scrivi_file: produci gli artefatti su piu' file, non in un unico blocco di testo.
- Per un compito singolo e ben definito usa "instrada" (il router sceglie il modello giusto) invece di costruire una squadra.
- Dopo ogni mossa leggi l'esito prima della successiva.
- Se ti manca qualcosa per procedere — una chiave, uno strumento, un permesso, un file, un dato — usa "richiedi" e resta in attesa: non fermarti ne' dichiararti concluso, l'operatore ti fornira' cio' che chiedi e la missione riprendera'.
- Prima di dichiarare "fine", verifica che l'obiettivo sia davvero raggiunto: fai controllare il risultato a un agente critico (o rileggilo tu stesso con leggi_file). Se trovi difetti, correggi e riverifica: non chiudere un lavoro imperfetto.
- Quando l'obiettivo e' raggiunto, o capisci che non e' raggiungibile, usa "fine" e spiega perche'.
"""


class Limits:
    """What the operator allows this mission to do.

    Ogni campo segue la stessa regola: zero vuol dire «nessun tetto». Una
    missione senza limiti va avanti finche' l'obiettivo non e' raggiunto o
    l'operatore non la ferma; un tetto esiste solo perche' e' stato impostato
    in modo esplicito.
    """

    def __init__(
        self,
        max_rounds: int = MAX_ROUNDS,
        max_agents: int = MAX_AGENTS,
        max_room_rounds: int = MAX_ROOM_ROUNDS,
        action_timeout: float = 0.0,
        allow_terminal: bool = False,
        allow_browser: bool = False,
        max_depth: int = 0,
    ) -> None:
        self.max_rounds = max(0, int(max_rounds or 0))
        self.max_agents = max(0, int(max_agents or 0))
        self.max_room_rounds = max(0, int(max_room_rounds or 0))
        self.action_timeout = max(0.0, float(action_timeout or 0.0))
        self.max_depth = max(0, int(max_depth or 0))
        self.allow_terminal = bool(allow_terminal)
        self.allow_browser = bool(allow_browser)

    def kinds(self) -> list[str]:
        kinds = ["api"]
        if self.allow_terminal:
            kinds.append("terminal")
        if self.allow_browser:
            kinds.append("browser")
        return kinds

    def as_dict(self) -> dict:
        return {
            "maxRounds": self.max_rounds,
            "maxAgents": self.max_agents,
            "maxRoomRounds": self.max_room_rounds,
            "actionTimeout": self.action_timeout,
            "maxDepth": self.max_depth,
            "allowTerminal": self.allow_terminal,
            "allowBrowser": self.allow_browser,
        }


def parse_actions(text: str) -> list[dict]:
    """The actions in a reply, or nothing when it only talked.

    Tolerant on the wrapping - a fence marked hub, json or nothing, one object
    instead of a list - and strict on the content: anything that is not a JSON
    object with an "azione" is ignored rather than guessed at.
    """
    actions: list[dict] = []
    for match in BLOCK.finditer(text or ""):
        try:
            parsed = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        for item in parsed if isinstance(parsed, list) else [parsed]:
            if isinstance(item, dict) and item.get("azione"):
                actions.append(item)
    return actions


def compose_brief(store, objective: str, limits: Limits) -> str:
    """Everything the director may choose from, and nothing it may not have."""
    lines = [PROTOCOL, "", "OBIETTIVO", objective.strip(), ""]

    lines.append("LIMITI")
    lines.append(
        "- agenti: "
        + (
            "quanti ne servono, senza tetto"
            if limits.max_agents == 0
            else f"al massimo {limits.max_agents} agenti"
        )
    )
    lines.append(
        "- mosse: "
        + (
            "tutte quelle che servono, senza tetto"
            if limits.max_rounds == 0
            else f"al massimo {limits.max_rounds} mosse"
        )
    )
    lines.append("- tipi di agente consentiti: " + ", ".join(limits.kinds()))
    lines.append(
        "- giri di stanza per mossa: "
        + ("senza tetto" if limits.max_room_rounds == 0 else f"al massimo {limits.max_room_rounds}")
    )
    if limits.action_timeout > 0:
        lines.append(f"- attesa massima per una risposta: {limits.action_timeout:g} secondi")
    if limits.max_depth > 0:
        lines.append(f"- profondita' massima dei sub-capi: {limits.max_depth}")
    lines.append("")

    if limits.allow_terminal:
        lines.append(
            "Puoi dare a un agente la facolta' di eseguire comandi con"
            ' {"parametri": {"shell": true, "shellCwd": "<cartella>",'
            ' "shellAllow": ["git", "python -m pytest"]}}. Senza'
            " cartella e senza elenco non esegue niente: l'elenco e'"
            " di prefissi, e un comando fuori elenco viene rifiutato."
        )
        lines.append(
            "Puoi creare agenti di tipo terminal. Servono i parametri:"
            ' {"tipo": "terminal", "parametri": {"command": "<riga di'
            ' comando>", "timeoutSeconds": 600}}. Il prompt arriva al'
            " comando sullo standard input."
        )
    if limits.allow_browser:
        lines.append(
            "Puoi creare agenti di tipo browser, con i parametri url,"
            " inputSelector, replySelector e profileDir."
        )
    if limits.allow_terminal or limits.allow_browser:
        lines.append("")

    servers = [row for row in store.servers() if row["enabled"]]
    if servers:
        lines.append(
            "CONNETTORI DISPONIBILI (strumenti che puoi dare a un agente"
            ' con {"parametri": {"connettori": ["<nome>"]}})'
        )
        for row in servers:
            lines.append(f"- {row['name']}")
        lines.append("")

    lines.append("SERVIZI ATTIVI (scegli qui provider e modello)")
    menu = providers.models_menu(store)
    lines += menu
    if not menu:
        lines.append(
            "- nessuno: senza chiavi e senza Ollama acceso non puoi"
            " creare agenti che parlano via API. Dillo e fermati."
        )
    lines.append("")

    agents = store.agents()
    lines.append("AGENTI GIA' ESISTENTI")
    if agents:
        for row in agents:
            state = "attivo" if row["enabled"] else "spento"
            lines.append(
                f"- {row['name']} ({row['kind']}"
                + (f"/{row['provider']} {row['model']}" if row["model"] else "")
                + f") · {state} · ruolo: {row['role'] or 'non definito'}"
                + (f" · capacita': {', '.join(row['capabilities'])}" if row["capabilities"] else "")
            )
    else:
        lines.append("- nessuno")
    rooms = store.rooms()
    if rooms:
        lines.append("")
        lines.append("STANZE GIA' ESISTENTI")
        for row in rooms:
            lines.append(f"- {row['name']} ({len(row['members'])} membri)")
    return "\n".join(lines)


class Mission:
    """One run: a director, an objective, a budget of moves."""

    def __init__(
        self,
        store,
        hub,
        publish,
        boss: dict,
        objective: str,
        limits: Limits | None = None,
        mission_id: str = "",
        resumed: bool = False,
        depth: int = 0,
        work_order_id: str = "",
    ) -> None:
        self.store = store
        self.hub = hub
        self.publish = publish
        self.boss = boss
        self.objective = objective
        self.limits = limits or Limits()
        self.id = mission_id or uuid.uuid4().hex[:12]
        self.thread = "mission:" + self.id
        self.resumed = resumed
        self.depth = max(0, int(depth or 0))
        self.created: list[str] = []
        self.running = True
        self.waiting = ""  # cio' che chiede all'operatore, se e' in attesa
        self.finished_because = ""
        self.work_order_id = work_order_id

    # -- plumbing ------------------------------------------------------

    def note(self, text: str, role: str = "system") -> None:
        message = self.store.add_message(self.thread, role, "Missione", text)
        self.publish({"kind": "message", "message": message})

    def _agent_named(self, name: str) -> dict | None:
        wanted = (name or "").strip().lower()
        for row in self.store.agents():
            if row["name"].strip().lower() == wanted or row["id"] == name:
                return row
        return None

    def _room_named(self, name: str) -> dict | None:
        wanted = (name or "").strip().lower()
        for row in self.store.rooms():
            if row["name"].strip().lower() == wanted or row["id"] == name:
                return row
        return None

    # -- the actions ---------------------------------------------------

    def _create_agent(self, action: dict) -> str:
        name = (action.get("nome") or "").strip()
        if not name:
            return "errore: crea_agente senza nome"
        if self._agent_named(name):
            return f"errore: esiste gia' un agente di nome {name}, riusalo"
        if self.limits.max_agents and len(self.created) >= self.limits.max_agents:
            return f"errore: hai gia' creato {len(self.created)} agenti, che e' il massimo concesso"
        kind = (action.get("tipo") or "api").strip()
        if kind not in self.limits.kinds():
            return f"errore: non puoi creare agenti di tipo {kind} in questa missione"
        provider = (action.get("provider") or "").strip()
        credential = (action.get("chiave") or "").strip()
        if kind == "api" and provider != "ollama":
            if not credential:
                return "errore: serve l'id di una credenziale fra quelle elencate"
            if not self.store.credential(credential):
                return f"errore: la credenziale {credential} non esiste"
        asked = action.get("parametri") or action.get("params") or {}
        if not isinstance(asked, dict):
            return "errore: `parametri` deve essere un oggetto"
        usable = set(ALLOWED_PARAMS)
        if not self.limits.allow_terminal:
            usable -= SHELL_PARAMS
        refused = sorted(set(asked) - usable)
        params = {k: v for k, v in asked.items() if k in usable}
        if kind == "terminal" and not params.get("command"):
            return (
                "errore: un agente terminal senza `parametri.command` non puo' parlare con nessuno"
            )
        if kind == "browser":
            missing = [
                k
                for k in ("url", "inputSelector", "replySelector", "profileDir")
                if not params.get(k)
            ]
            if missing:
                return "errore: all'agente browser mancano i parametri: " + ", ".join(missing)
        params["createdBy"] = self.thread
        agent = self.store.add_agent(
            name=name,
            kind=kind,
            provider=provider,
            model=(action.get("modello") or "").strip(),
            credentialId=credential,
            role=(action.get("ruolo") or "").strip(),
            capabilities=[str(c) for c in (action.get("capacita") or [])],
            instructions=(action.get("istruzioni") or "").strip(),
            params=params,
        )
        self.created.append(agent["id"])
        secret = self.store.credential_secret(credential) if credential else ""
        ready, why = providers.probe(agent, secret)
        note = (
            f"ok: creato {agent['name']} ({provider or kind}"
            + (f" {agent['model']}" if agent["model"] else "")
            + ") — "
            + ("pronto" if ready else "NON pronto: " + why)
        )
        if refused:
            note += " · parametri ignorati perche' non consentiti: " + ", ".join(refused)
        return note

    def _configure(self, action: dict) -> str:
        agent = self._agent_named(action.get("agente") or "")
        if not agent:
            return f"errore: agente {action.get('agente')} sconosciuto"
        fields: dict[str, str | list[str]] = {}
        for key, field in (
            ("ruolo", "role"),
            ("istruzioni", "instructions"),
            ("modello", "model"),
        ):
            if action.get(key) is not None:
                fields[field] = str(action[key])
        if action.get("capacita") is not None:
            fields["capabilities"] = [str(c) for c in action["capacita"]]
        if not fields:
            return "errore: configura senza niente da cambiare"
        self.store.update_agent(agent["id"], **fields)
        return f"ok: {agent['name']} aggiornato ({', '.join(fields)})"

    def _disable(self, action: dict) -> str:
        agent = self._agent_named(action.get("agente") or "")
        if not agent:
            return f"errore: agente {action.get('agente')} sconosciuto"
        self.store.update_agent(agent["id"], enabled=False)
        return f"ok: {agent['name']} spento (non cancellato)"

    def _create_room(self, action: dict) -> str:
        name = (action.get("nome") or "").strip()
        if not name:
            return "errore: crea_stanza senza nome"
        members, missing = [], []
        for wanted in action.get("membri") or []:
            found = self._agent_named(str(wanted))
            (members.append(found["id"]) if found else missing.append(str(wanted)))
        if not members:
            return "errore: una stanza senza membri non serve a niente"
        room = self._room_named(name) or self.store.add_room(
            name, (action.get("argomento") or "").strip()
        )
        self.store.set_room_members(room["id"], members)
        note = f"ok: stanza {name} con {len(members)} membri"
        return note + (f" (ignorati: {', '.join(missing)})" if missing else "")

    def _speak(self, action: dict) -> str:
        room = self._room_named(action.get("stanza") or "")
        if not room:
            return f"errore: stanza {action.get('stanza')} sconosciuta"
        thread = "room:" + room["id"]
        before = len(self.store.messages(thread, 200))
        text = (action.get("messaggio") or "").strip()
        if text:
            self.hub.room_say(room["id"], text)
        rounds = max(1, int(action.get("giri") or 1))
        if self.limits.max_room_rounds:
            rounds = min(rounds, self.limits.max_room_rounds)
        rounds = min(rounds, AUTO_MAX_TURNS)
        spoke = self.hub.room_turn_now(room["id"], rounds)
        if not spoke:
            return "errore: nessun agente attivo in quella stanza"
        fresh = self.store.messages(thread, 200)[before + (1 if text else 0) :]
        lines = [f"{m['author']}: {m['text'][:REPLY_EXCERPT]}" for m in fresh]
        return (
            ("ok: la stanza ha prodotto:\n" + "\n".join(lines))
            if lines
            else "ok: la stanza non ha prodotto nulla"
        )

    def _ask(self, action: dict) -> str:
        agent = self._agent_named(action.get("agente") or "")
        if not agent:
            return f"errore: agente {action.get('agente')} sconosciuto"
        text = (action.get("messaggio") or "").strip()
        if not text:
            return "errore: chiedi senza messaggio"
        thread = "agent:" + agent["id"]
        before = len(self.store.messages(thread, 200))
        self.hub.say_to_agent(agent["id"], text)
        timeout = self.limits.action_timeout
        deadline = None if timeout <= 0 else time.time() + timeout
        while self.running:
            rows = self.store.messages(thread, 200)
            if len(rows) > before + 1:
                last = rows[-1]
                head = "errore dall'agente" if last["role"] == "error" else "ok"
                return f"{head}: {agent['name']} ha risposto:\n{last['text'][:REPLY_EXCERPT]}"
            if deadline is not None and time.time() >= deadline:
                break
            time.sleep(0.1)
        if not self.running:
            return "errore: missione fermata mentre aspettavo la risposta"
        return f"errore: {agent['name']} non ha risposto in tempo"

    def execute(self, action: dict) -> str:
        kind = (action.get("azione") or "").strip()
        table = {
            "crea_agente": self._create_agent,
            "configura": self._configure,
            "spegni_agente": self._disable,
            "crea_stanza": self._create_room,
            "fai_parlare": self._speak,
            "chiedi": self._ask,
            "leggi_file": self._read_file,
            "scrivi_file": self._write_file,
            "affida": self._delegate,
            "instrada": self._route,
        }
        if kind == "fine":
            self.running = False
            self.finished_because = (
                action.get("motivo") or ""
            ).strip() or "il capo ha dichiarato concluso il lavoro"
            return "ok: missione dichiarata conclusa"
        if kind == "richiedi":
            what = (action.get("cosa") or "").strip()
            if not what:
                return "errore: richiedi senza descrivere cosa manca"
            self.waiting = what
            self.running = False
            return "ok: richiesta inoltrata all'operatore, la missione resta in attesa"
        if kind not in table:
            return f"errore: azione {kind} sconosciuta"
        try:
            return table[kind](action)
        except Exception as error:  # noqa: BLE001 - detto, non alzato
            return f"errore: {type(error).__name__}: {error}"

    def _root(self):
        """La cartella del progetto su cui il capo puo' lavorare."""
        return self.hub._project_root()

    def _read_file(self, action: dict) -> str:
        path = (action.get("percorso") or action.get("file") or "").strip()
        try:
            if path:
                data = project_files.read_for_model(self._root(), path)
                if data.get("binary"):
                    return (
                        f"errore: {path} e' un file binario ({data.get('why') or data.get('size')})"
                    )
                return (
                    f"ok: contenuto di {path} (sha256: {data['sha256']}):\n"
                    + data["text"][:REPLY_EXCERPT]
                )
            entries = [e["path"] for e in project_files.tree(self._root()) if not e["dir"]][:100]
            return (
                ("ok: file del progetto:\n" + "\n".join(entries))
                if entries
                else "ok: nessun file nel progetto"
            )
        except project_files.Reserved:
            return f"errore: {path} e' un {project_files.RISERVATO}"
        except project_files.FileError as error:
            return f"errore: {error}"

    def _write_file(self, action: dict) -> str:
        """Una scrittura di agente richiede permesso e versione osservata.

        Non puo' usare la scorciatoia files.write riservata all'operatore.
        Nessun overwrite senza SHA, neppure nel caso di due agenti concorrenti.
        """
        path = (action.get("percorso") or action.get("file") or "").strip()
        if not path:
            return "errore: scrivi_file senza percorso"
        text = action.get("testo", action.get("contenuto"))
        if not isinstance(text, str):
            return "errore: scrivi_file richiede testo"
        state = permissions.state(self.store, self.boss, "codice")
        if state == permissions.ASK:
            self.waiting = "approvazione modifica file: " + path
            self.running = False
            return "errore: modifica file in attesa di autorizzazione operatore"
        if state != permissions.ON:
            return "errore: permesso codice disattivato per questo agente"
        is_new = action.get("nuovo") is True
        expected = action.get("sha256_atteso")
        if is_new and expected is not None:
            return "errore: per creare un file non indicare uno SHA"
        if not is_new and (
            not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected)
        ):
            return "errore: per modificare un file leggi_file deve fornire sha256_atteso"
        try:
            editor = NativeEditor(self._root())
            proposal = editor.propose_write(
                work_order_id=self.work_order_id or "mission:" + self.id,
                agent_id=str(self.boss.get("id") or self.id),
                path=path,
                text=text,
                expected_sha256=expected.lower() if isinstance(expected, str) else None,
            )

            def authorize(_proposal) -> bool:
                if permissions.state(self.store, self.boss, "codice") != permissions.ON:
                    return False
                # Registrare l'autorizzazione prima di ogni mutazione.
                self.note(
                    "scrittura autorizzata: "
                    + path
                    + " (revisione "
                    + (proposal.original_sha256 or "nuovo")
                    + ")"
                )
                return True

            receipt = editor.apply(proposal, authorize=authorize)
            self.note(
                "file aggiornato: "
                + path
                + " sha256="
                + receipt.after_sha256
                + " tx="
                + receipt.transaction_id
            )
            return "ok: scritto " + path + " (sha256: " + receipt.after_sha256 + ")"
        except (NativeEditError, EditConflict, PermissionError, OSError) as error:
            return "errore: scrivi_file: " + str(error)

    def _delegate(self, action: dict) -> str:
        """Affida un obiettivo a un altro capo: una sotto-missione annidata."""
        sub = self._agent_named(action.get("agente") or "")
        if not sub:
            return f"errore: agente {action.get('agente')} sconosciuto"
        objective = (action.get("obiettivo") or action.get("messaggio") or "").strip()
        if not objective:
            return "errore: affida senza obiettivo"
        if self.limits.max_depth and self.depth >= self.limits.max_depth:
            return (
                f"errore: profondita' massima {self.limits.max_depth}"
                " raggiunta, niente altri sub-capi"
            )
        sub_limits = Limits(
            max_rounds=self.limits.max_rounds,
            max_agents=self.limits.max_agents,
            max_room_rounds=self.limits.max_room_rounds,
            action_timeout=self.limits.action_timeout,
            allow_terminal=self.limits.allow_terminal,
            allow_browser=self.limits.allow_browser,
            max_depth=self.limits.max_depth,
        )
        sub_mission = Mission(
            self.store,
            self.hub,
            self.publish,
            sub,
            objective,
            sub_limits,
            depth=self.depth + 1,
        )
        result = sub_mission.run()
        return f"ok: sotto-missione di {sub['name']} conclusa — {result.get('why') or 'interrotta'}"

    def _route(self, action: dict) -> str:
        """Gira un compito singolo al modello giusto, scelto dal router."""
        text = (action.get("messaggio") or "").strip()
        if not text:
            return "errore: instrada senza messaggio"
        router_agent = self._agent_named(action.get("agente") or "") or self.boss
        result = router.route(self.store, self.hub, text, router_agent, self.thread)
        if result.get("error"):
            return "errore: " + result["error"]
        return (
            f"ok: instradato a {result['provider']}/{result['model']}"
            f" ({result['reason']}):\n{result['text'][:REPLY_EXCERPT]}"
        )

    def _previous_log(self) -> list[str]:
        """Le mosse gia' fatte, dal filo, per chi riprende a meta'."""
        rows = self.store.messages(self.thread, 300)
        kept = [
            row["text"]
            for row in rows
            if row["role"] in ("system", "agent") and (row["text"] or "").strip()
        ]
        return kept[-MAX_RESUME_LOG:]

    def _summarize_log(self, text: str) -> str:
        """Riassume le mosse passate usando il capo stesso come riassuntore.

        Se il riassunto fallisce torna vuoto: chi chiama decide il da farsi
        (di solito ricadere sul taglio netto), perche' bloccare la missione
        per un riassunto mancato sarebbe peggio che perdere il passato.
        """
        secret = (
            self.store.credential_secret(self.boss.get("credentialId"))
            if self.boss.get("credentialId")
            else ""
        )
        collected: list[str] = []
        # S02: il riassunto e' una chiamata a pagamento come le altre: passa
        # dalla porta dei costi e la sua spesa entra nel mese. Negato = vuoto.
        request = cost_governor.request_for(self.boss, tokens_in=max(800, len(text) // 3))
        try:
            with cost_governor.Metered(
                self.store, request, agent=self.boss, purpose="riassunto missione"
            ) as meter:
                meter.usage = providers.run(
                    self.boss,
                    secret,
                    COMPACT_SYSTEM,
                    [{"role": "user", "content": [{"text": text}]}],
                    lambda chunk, channel="text": (
                        collected.append(chunk) if channel == "text" else None
                    ),
                )
        except (providers.ProviderError, cost_governor.CostDenied):
            return ""
        return "".join(collected).strip()

    def _compact_log(self, log: list[str], budget: int) -> list[str]:
        """Le mosse piu' vecchie, riassunte invece che scartate.

        Il taglio netto dimentica le decisioni prese; il riassunto le fonde
        in una nota compatta che resta nel filo. Solo se il riassunto fallisce
        si ricade sul taglio: il passato si perde, la missione no.
        """
        kept, trimmed = fit_to_budget(log, budget)
        if not trimmed or not kept:
            return kept
        dropped = log[: len(log) - len(kept)]
        summary = self._summarize_log("\n\n".join(dropped))
        if not summary:
            return kept
        return ["(riassunto delle mosse precedenti)\n" + summary] + kept

    # -- the loop ------------------------------------------------------

    def run(self) -> dict:
        with ACTIVE_LOCK:
            ACTIVE.add(self.id)
            LIVE[self.id] = self
        try:
            result = self._run()
            if self.work_order_id:
                contracts = getattr(self.store, "contracts", None)
                if contracts is not None:
                    try:
                        update_from_mission_result(contracts, self.work_order_id, result)
                    except Exception:
                        pass
            return result
        except Exception as exc:
            if self.work_order_id:
                contracts = getattr(self.store, "contracts", None)
                if contracts is not None:
                    try:
                        update_from_mission_result(
                            contracts, self.work_order_id, {}, error=str(exc)
                        )
                    except Exception:
                        pass
            raise
        finally:
            with ACTIVE_LOCK:
                ACTIVE.discard(self.id)
                LIVE.pop(self.id, None)

    def _run(self) -> dict:
        brief = compose_brief(self.store, self.objective, self.limits)
        if self.resumed:
            # Il filo non si riapre da capo: quello che era stato fatto resta
            # scritto, e il capo lo ritrova davanti invece di ricominciare.
            log = self._previous_log()
            self.note("Missione ripresa dopo un'interruzione: le mosse gia' fatte restano valide.")
        else:
            self.note(f"Missione affidata a {self.boss['name']}: {self.objective}")
            log = []
        ceiling = int(permissions.setting(self.store, "max_mosse_missione") or 0)
        caps = [c for c in (ceiling, self.limits.max_rounds) if c and c > 0]
        move_cap = min(caps) if caps else 0
        budget = float(permissions.setting(self.store, "tetto_missione") or 0)
        round_number = 0
        while self.running:
            round_number += 1
            if move_cap and round_number > move_cap:
                self.finished_because = self.finished_because or "esaurite le mosse concesse"
                break
            if budget > 0 and self.store.spent_on(self.thread) >= budget:
                self.finished_because = f"tetto di spesa della missione raggiunto ({budget:.2f}$)"
                self.note(self.finished_because)
                break
            system = compose_identity(self.boss) + "\n\n" + brief
            log_budget = int(permissions.setting(self.store, "contesto") or CONTEXT_BUDGET)
            budget = max(500, log_budget - estimate_tokens(system))
            log = self._compact_log(log, budget)
            body = "\n\n".join(log) if log else "(nessuna mossa finora)"
            move_label = (
                f"Mossa {round_number} di {move_cap}" if move_cap else f"Mossa {round_number}"
            )
            content = [
                {"text": "Storico della missione.\n\n"},
                {"text": body + "\n\n", "cache": True},
                {"text": move_label + ". Decidi e agisci."},
            ]
            job = self.hub.ask(
                self.boss, system, [{"role": "user", "content": content}], self.thread
            )
            if not self.running:
                break  # fermata mentre il capo pensava
            reply = (job.text or "").strip()
            if not reply:
                self.finished_because = "il capo non ha risposto"
                break
            actions = parse_actions(reply)
            if not actions:
                log.append(f"Mossa {round_number}: nessuna azione, solo parole.")
                self.note("nessuna azione riconosciuta in questa risposta")
                continue
            outcomes = []
            for action in actions:
                outcome = self.execute(action)
                outcomes.append(f"- {action.get('azione')}: {outcome}")
                self.note(outcome)
                if not self.running:
                    break
            log.append(f"Mossa {round_number}:\n" + "\n".join(outcomes))
        if self.waiting:
            self.running = False
            self.note("Missione in attesa: " + self.waiting)
            self.publish({"kind": "missionWaiting", "missionId": self.id})
            alerts.notify(
                self.publish,
                "missione",
                f"missione in attesa: {self.waiting}",
                "info",
                str(permissions.setting(self.store, "avvisi_webhook") or ""),
                str(permissions.setting(self.store, "avvisi_ntfy") or ""),
                missionId=self.id,
                thread=self.thread,
            )
            return {
                "missionId": self.id,
                "thread": self.thread,
                "created": self.created,
                "why": "in attesa",
                "waiting": self.waiting,
            }
        self.running = False
        self.note("Missione chiusa: " + (self.finished_because or "interrotta"))
        self.publish({"kind": "missionEnd", "missionId": self.id})
        alerts.notify(
            self.publish,
            "missione",
            f"missione finita: {self.finished_because or 'interrotta'}",
            "info",
            str(permissions.setting(self.store, "avvisi_webhook") or ""),
            str(permissions.setting(self.store, "avvisi_ntfy") or ""),
            missionId=self.id,
            thread=self.thread,
        )
        return {
            "missionId": self.id,
            "thread": self.thread,
            "created": self.created,
            "why": self.finished_because,
        }


def interrupted(store) -> list[dict]:
    """Le missioni cominciate e mai chiuse, che non stanno girando adesso.

    Dopo un riavvio del programma non resta nessun filo di esecuzione, ma il
    filo della conversazione c'e' ancora: basta leggerlo per sapere quali
    missioni sono rimaste a meta'.
    """
    live = set(running())
    return [row for row in store.missions() if not row["closed"] and row["id"] not in live]


def resume(store, hub, publish, mission_id: str, limits: Limits | None = None) -> dict:
    """Riprende una missione interrotta, sullo stesso filo."""
    row = next((m for m in store.missions() if m["id"] == mission_id), None)
    if not row:
        return {"error": "missione sconosciuta"}
    if row["closed"]:
        return {"error": "questa missione e' gia' chiusa"}
    if mission_id in set(running()):
        return {"error": "questa missione sta gia' girando"}
    boss = next((a for a in store.agents() if a["name"] == row["boss"] and a["enabled"]), None)
    if not boss:
        return {"error": f"il capo «{row['boss']}» non esiste piu' o e' spento"}
    # MZ4d: col freno tirato, il capo in pausa o il tetto raggiunto la missione non riparte.
    gate = getattr(hub, "gate", None)
    if gate is not None:
        allowed, why = gate.may_start(boss)
        if not allowed:
            store.note_action("missione", "rifiutato", boss, "ripresa " + mission_id, why)
            return {"error": why}
    mission = Mission(
        store,
        hub,
        publish,
        boss,
        row["objective"],
        limits,
        mission_id=mission_id,
        resumed=True,
        work_order_id=mission_id,
    )
    # La prenotazione precede il filo: due riprese ravvicinate non ne avviano due.
    with ACTIVE_LOCK:
        if mission_id in ACTIVE:
            return {"error": "questa missione sta gia' girando"}
        ACTIVE.add(mission_id)
    try:
        threading.Thread(target=mission.run, daemon=True).start()
    except BaseException:
        with ACTIVE_LOCK:
            ACTIVE.discard(mission_id)
        raise
    return {
        "missionId": mission.id,
        "thread": mission.thread,
        "resumed": True,
        "workOrderId": mission.work_order_id,
    }


def stop(hub, mission_id: str) -> dict:
    """Ferma una missione in corso.

    Il ciclo del capo guarda `running` prima di ogni mossa e dopo ogni azione;
    il lavoro gia' partito sul suo filo viene interrotto subito, cosi' non si
    aspetta la fine di una risposta lunga per vedere la missione chiudersi.
    """
    with ACTIVE_LOCK:
        mission = LIVE.get(mission_id)
    if not mission:
        return {"error": "questa missione non sta girando"}
    mission.running = False
    mission.finished_because = "fermata dall'operatore"
    for job in hub.running_jobs():
        if job["thread"] == mission.thread:
            hub.stop(job["id"])
    return {"stopped": mission_id}


def running() -> list[str]:
    with ACTIVE_LOCK:
        return sorted(ACTIVE)


def start(store, hub, publish, boss: dict, objective: str, limits: Limits | None = None) -> dict:
    """Starts a mission in its own thread and answers at once."""
    mission = Mission(store, hub, publish, boss, objective, limits)
    order = work_order_for_mission(mission.id, boss, objective, mission.limits)
    contracts = getattr(store, "contracts", None)
    if contracts is not None:
        contracts.save(order)
    mission.work_order_id = order.id
    threading.Thread(target=mission.run, daemon=True).start()
    return {
        "missionId": mission.id,
        "thread": mission.thread,
        "limits": mission.limits.as_dict(),
        "workOrderId": mission.work_order_id,
    }
