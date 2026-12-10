"""The part that decides who speaks, with what identity, and about what.

Two conversations exist. A private one per agent, where the operator talks to it
alone; and rooms, where several agents share one transcript and answer in turn.
The difference is not the transport - it is the prompt: in private the agent
gets a normal exchange, in a room it gets the transcript with everyone's names
and the instruction to speak only for itself.

Every reply runs in its own thread and streams while it is written. A room turn
is a sequence of those, one agent at a time, so the second agent sees what the
first has just said - which is the whole point of putting them in one room.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Iterable

from . import (
    alerts,
    behavior_profile,
    behavior_profiles,
    code_index,
    cognitive_service,
    connectors,
    contracts,
    cost_governor,
    desktop,
    enclosure,
    events,
    guardrails,
    mentions,
    permissions,
    pricing,
    providers,
    router,
    rules,
    sandbox,
    selfedit,
    skills,
    tasks,
    templates,
    terminal,
    todos,
    tools,
)
from . import gate as gates
from . import memory as memories
from .owner_inbox import InboxItem
from .providers import ProviderError

RULES_FILE = Path(__file__).resolve().parents[1] / "data" / "regole.md"
RULES_LIMIT = 4000


def _rules_text() -> str:
    """Le regole di progetto condivise da tutti gli agenti, se esistono."""
    try:
        return RULES_FILE.read_text(encoding="utf-8").strip()[:RULES_LIMIT]
    except OSError:
        return ""


TOOL_ARGS_MAX = 300  # caratteri di argomenti mostrati al capo nel gate dei connettori


RESERVED = "[riservato]"
MASK_DEPTH_MAX = 32  # oltre, il valore si nasconde intero: niente ricorsione infinita
_SENSITIVE_NAMES = frozenset(
    {
        "password",
        "passwd",
        "passphrase",
        "pwd",
        "pass",
        "pin",
        "token",
        "secret",
        "segret",
        "segreto",
        "key",
        "apikey",
        "auth",
        "authorization",
        "credential",
        "cookie",
        "jwt",
        "bearer",
        "session",
        "private",
        "signature",
        "oauth",
        "authentication",
    }
)
# Radici lunghe cercate come prefisso o suffisso dei nomi composti senza
# separatori (`accesstoken`, `clientsecret`, `xapikey`); quelle corte (`key`,
# `auth`, `pass`) no, altrimenti `keyword`, `author` e `passaggio` sparirebbero.
_SENSITIVE_ROOTS = (
    "token",
    "secret",
    "password",
    "passwd",
    "credential",
    "cookie",
    "apikey",
    "privatekey",
    "accesskey",
    "passphrase",
)
# Un nome che finisce in `key` (`encryptionkey`, `sshkey`) e' sensibile, salvo
# queste parole innocue; `keyword` e `keyboard` restano visibili (prefisso).
_HARMLESS_KEY_WORDS = frozenset({"monkey", "turkey", "donkey", "hockey", "jockey", "whiskey"})
_NAME_PARTS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


def _sensitive_part(part: str) -> bool:
    for word in (part, part.rstrip("s")):
        if word in _SENSITIVE_NAMES:
            return True
        if any(word.startswith(root) or word.endswith(root) for root in _SENSITIVE_ROOTS):
            return True
        if word.endswith("key") and word not in _HARMLESS_KEY_WORDS:
            return True
    return False


def _sensitive_name(name: str) -> bool:
    """Vero se il nome intero o una sua parte e' sensibile.

    Parti: separate da `_`, `-`, `.`, spazi e camelCase (`apiKey`, `X-Auth-Token`),
    in minuscolo; un plurale in `s` conta come il singolare. I composti senza
    separatori si prendono con le radici lunghe. `author` o `keyword` non lo sono.
    """
    parts = [name.lower()] + [p.lower() for p in _NAME_PARTS.findall(name)]
    return any(_sensitive_part(p) for p in parts)


def _mask_arguments(value, secrets: tuple[str, ...], depth: int = 0):
    """Copia degli argomenti con i valori riservati nascosti, a ogni livello."""
    if depth > MASK_DEPTH_MAX and isinstance(value, (dict, list, tuple)):
        return RESERVED
    if isinstance(value, dict):
        out = {}
        for name, inner in value.items():
            label = _mask_arguments(str(name), secrets)
            if _sensitive_name(str(name)):
                out[label] = RESERVED
            else:
                out[label] = _mask_arguments(inner, secrets, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_mask_arguments(inner, secrets, depth + 1) for inner in value]
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, RESERVED)
    return value


def tool_call_detail(server: str, tool: str, arguments: dict, secrets: Iterable = ()) -> str:
    """Il dettaglio del gate «connettori»: strumento e argomenti (PG0b, B1).

    L'ok vale per lo strumento, non per l'argomento: il capo vede almeno cosa
    parte. Prima si nascondono i valori delle chiavi dal nome sensibile e i
    valori custoditi (`secrets`, con la soglia di `guardrails.leaked_secrets`:
    almeno 8 caratteri), poi `redact`, poi il taglio: cosi' un dato personale
    non resta visibile a meta'.
    """
    head = f"{server}/{tool}"
    if not arguments:
        return head + " (nessun argomento)"
    known = set()
    for secret in secrets:
        if isinstance(secret, str) and len(secret.strip()) >= 8:
            known.update({secret, secret.strip()})
    masked = _mask_arguments(arguments, tuple(sorted(known, key=len, reverse=True)))
    text = guardrails.redact(json.dumps(masked, ensure_ascii=False, sort_keys=True, default=str))
    if len(text) > TOOL_ARGS_MAX:
        text = text[:TOOL_ARGS_MAX] + " [...argomenti troncati]"
    return f"{head} argomenti: {text}"


HISTORY_LIMIT = 30  # scambi passati passati a un agente in privato
ROOM_TRANSCRIPT_LIMIT = 40  # righe di stanza date come contesto
AUTO_MAX_TURNS = 12  # tetto duro: una catena automatica finisce sempre
CONTEXT_BUDGET = 24000  # token stimati concessi al contesto di un turno
CHARS_PER_TOKEN = 3.5  # fallback quando tiktoken non e' installato
TRIM_TARGET = 0.6  # quando si taglia, si scende qui: si taglia raro, non sempre
OMITTED = "(le parti piu' vecchie della conversazione sono state omesse)"
MENTION = re.compile(r"@([\w'\-]{2,40})")
DONE_MARK = "FINE"  # una riga cosi' e la stanza si ferma

COMPACT_ABOVE = 14000  # token stimati oltre i quali si riassume
KEEP_VERBATIM = 10  # ultimi messaggi che non vengono mai riassunti

COMPACT_SYSTEM = """Riassumi una conversazione di lavoro perche' possa continuare
senza rileggerla.

Tieni: le decisioni prese e il loro motivo, i vincoli, le questioni ancora
aperte, i dati e i nomi precisi (file, numeri, versioni), chi ha sostenuto cosa
quando il disaccordo conta ancora.
Togli: convenevoli, ripetizioni, ragionamenti gia' conclusi, output lunghi di
cui resta valida solo la conclusione.

Scrivi in italiano, in forma di appunti, senza preamboli. Meglio venti righe
dense che tre righe vaghe: quello che togli non torna piu'."""


_ENCODER: object | None = None  # l'encoding cl100k_base, caricato una volta sola


def _encoding():
    """L'encoder tiktoken, o None se non e' installato. Caricato una volta sola."""
    global _ENCODER
    if _ENCODER is None:
        try:
            import tiktoken  # dipendenza dichiarata, caricata lazy

            _ENCODER = tiktoken.get_encoding("cl100k_base")
        except Exception:  # noqa: BLE001 - manca tiktoken: si usa il rapporto
            _ENCODER = False
    return _ENCODER or None


def estimate_tokens(text: str) -> int:
    """Token di un testo: tiktoken se c'e', altrimenti un rapporto prudente.

    Contarli esattamente significherebbe un giro di rete per turno (ogni
    servizio ha il suo endpoint) solo per tagliare una trascrizione. tiktoken
    e' locale e veloce; quando manca, il rapporto caratteri-per-token costa
    niente e sbaglia nel senso di mandare di meno.
    """
    encoder = _encoding()
    if encoder is not None:
        return max(1, len(encoder.encode(text or "")))
    return int(len(text or "") / CHARS_PER_TOKEN) + 1


def fit_to_budget(pieces: list[str], budget: int) -> tuple[list[str], bool]:
    """Keeps the newest pieces that fit. Returns them in order, oldest first.

    Two rules, and the second one is not obvious. The last piece is always
    kept, even alone and even if it is over budget: an agent with no prompt at
    all is worse than an agent with a long one. And when something has to go,
    it goes down to TRIM_TARGET of the budget rather than to the brim - because
    a conversation that is trimmed on every single turn changes its opening
    bytes on every single turn, and that is exactly what makes a cached prompt
    unusable. Cutting rarely and deeply is cheaper than cutting always and
    barely.
    """
    if sum(estimate_tokens(piece) for piece in pieces) <= budget:
        return list(pieces), False
    ceiling = max(1, int(budget * TRIM_TARGET))
    kept: list[str] = []
    spent = 0
    for piece in reversed(pieces):
        cost = estimate_tokens(piece)
        if kept and spent + cost > ceiling:
            break
        kept.append(piece)
        spent += cost
    return list(reversed(kept)), True


def budget_of(agent: dict, store=None) -> int:
    params = agent.get("params") or {}
    fallback = CONTEXT_BUDGET
    if store is not None:
        try:
            fallback = int(permissions.setting(store, "contesto") or CONTEXT_BUDGET)
        except (TypeError, ValueError):
            fallback = CONTEXT_BUDGET
    try:
        return max(500, int(params.get("contextBudget") or fallback))
    except (TypeError, ValueError):
        return fallback


def compose_identity(agent: dict) -> str:
    """The system prompt: who the agent is, before anything it is asked to do."""
    parts = []
    name = agent.get("name") or "agente"
    role = templates.render((agent.get("role") or "").strip(), {"AGENT_NAME": name})
    parts.append(f"Ti chiami {name}." + (f" Il tuo ruolo: {role}." if role else ""))
    capabilities = agent.get("capabilities") or []
    if capabilities:
        parts.append("Le tue capacita' dichiarate: " + ", ".join(capabilities) + ".")
        parts.append(
            "Se ti viene chiesto qualcosa fuori da queste capacita', dillo invece di improvvisare."
        )
    instructions = templates.render((agent.get("instructions") or "").strip(), {"AGENT_NAME": name})
    if instructions:
        parts.append(instructions)
    return "\n".join(parts)


def compose_room_context(room: dict, members: list[dict], speaker: dict) -> str:
    """What an agent needs to know to take part in a group conversation."""
    others = [m for m in members if m["id"] != speaker["id"]]
    lines = [
        f"Sei in una conversazione di gruppo chiamata «{room['name']}».",
    ]
    if room.get("topic"):
        lines.append("Argomento della stanza: " + room["topic"])
    if others:
        lines.append(
            "Partecipano anche: "
            + "; ".join(
                f"{m['name']}" + (f" ({m['role']})" if m.get("role") else "") for m in others
            )
            + "."
        )
    lines += [
        "C'e' anche l'operatore umano, che compare come «Operatore».",
        "Rispondi solo per te: non scrivere le battute degli altri e non ripetere"
        " quello che hanno gia' detto.",
        "Sii breve: una risposta di gruppo lunga blocca gli altri.",
    ]
    if (room.get("mode") or "manual") == "auto":
        lines += [
            "Chi parla dopo lo decidi tu: se ti rivolgi a qualcuno con @nome,"
            " tocchera' a lui. Se non nomini nessuno, si prosegue in ordine.",
            f"Quando il lavoro e' concluso scrivi {DONE_MARK} su una riga da"
            " sola: la stanza si ferma.",
        ]
    else:
        lines.append("Puoi rivolgerti a un altro partecipante citandolo con @nome.")
    return "\n".join(lines)


def addressed_to(text: str, members: list[dict], speaker: dict | None) -> dict | None:
    """The member a message hands the floor to, if it hands it to anyone.

    The mention was always in the instructions; until now nothing acted on it,
    so an agent could call a colleague by name and the colleague would not be
    the one to answer. This is what makes the promise true.
    """
    for name in MENTION.findall(text or ""):
        wanted = name.strip("'-").lower()
        for member in members:
            if member["name"].lower() == wanted and (not speaker or member["id"] != speaker["id"]):
                return member
    return None


def is_done(text: str) -> bool:
    return any(line.strip().upper().rstrip(".!") == DONE_MARK for line in (text or "").splitlines())


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _between(before: float, after: float) -> float:
    """A timestamp that sits between two messages, whoever wrote them.

    Two inserts can land in the same fraction of a second, so subtracting a
    fixed epsilon from the newer one can push the summary behind messages it
    was supposed to follow. Halfway between the two cannot.
    """
    return before + (after - before) / 2 if after > before else after


def memory_for(store, agent: dict, question: str) -> str:
    """What this agent remembers that bears on what was just asked."""
    if permissions.state(store, agent, "memoria") == permissions.OFF:
        return ""
    if (agent.get("params") or {}).get("memory") is False:
        return ""
    core = store.memory.core(agent["id"])
    recalled = store.memory.search(agent["id"], memories.keywords(question))
    body = memories.compose(core, recalled)
    return (memories.PROTOCOL + "\n" + body) if body else memories.PROTOCOL


class _CostStop(ProviderError):
    """La porta dei costi ha detto no (o chiede all'operatore): niente chiamata.

    E' un `ProviderError` cosi' il job finisce con il suo messaggio d'errore
    come prima, ma non conta come guasto del modello (niente ritentativi,
    niente riserva, niente allarme sul tasso d'errore).
    """


class Job:
    """One reply being produced, visible while it happens."""

    def __init__(self, thread: str, agent: dict) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.thread = thread
        self.agent_id = agent["id"]
        self.agent_name = agent["name"]
        self.started = time.time()
        self.text = ""
        self.trace = ""
        self.cancelled = False
        self.process = None
        self.done = False


class Hub:
    """Agents, rooms, and the turns between them."""

    def __init__(self, store, publish) -> None:
        self.store = store
        self.publish = publish
        self.gate = gates.Gate(store, publish)
        self.latency = alerts.LatencyGuard()
        self.errors = alerts.ErrorRateGuard()
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._room_runs: dict[str, bool] = {}
        self._terminals: dict[str, terminal.Terminal] = {}
        # PG0a: True when the agent's terminal runs inside the Docker enclosure.
        self._terminal_confined: dict[str, bool] = {}
        self.code_index = code_index.CodeIndex()
        enclosure.install(
            guard=self.gate.check,
            project=lambda: permissions.setting(self.store, "cartella_progetto") or "",
        )
        # S01: le riserve di spesa aperte dal thread della chiamata in corso.
        self._reservations = threading.local()

    def _held(self) -> list[dict]:
        """Le riserve aperte dal thread corrente: una per ogni chiamata al modello."""
        held = getattr(self._reservations, "open", None)
        if held is None:
            held = self._reservations.open = []
        return held

    def _hold_reservation(self, agent_id: str, reservation) -> None:
        # `usage` resta None finche' la chiamata non risponde.
        self._held().append({"owner": agent_id, "reservation": reservation, "usage": None})

    def _settle_held(
        self,
        entries: list[dict],
        message_id: str = "",
        details: dict | None = None,
        audit: Callable[[float], str] | None = None,
    ) -> dict | None:
        """Chiude quelle riserve con `settle`, mai con `release` (S02).

        Una chiamata che ha risposto paga il suo uso; una fallita o interrotta
        paga la stima, perche' il fornitore puo' aver gia' addebitato. La
        prima voce scritta prende l'id del messaggio (`add_message` allora
        non ne scrive una seconda), le altre `<id>-2`, `<id>-3`... Ritorna la
        somma e l'origine da mostrare sul messaggio, None se non c'era niente.
        `details` sono i campi della voce (ruolo, profilo, fascia di prezzo,
        riserva...) che prima scriveva `add_message`; `audit`, se c'e', riceve
        la spesa totale e da' l'audit del profilo, scritto sulla prima voce.
        """
        if not entries:
            return None
        held = self._held()
        held[:] = [entry for entry in held if all(entry is not done for done in entries)]
        total, sources, written = 0.0, [], 0
        # Prima le chiamate che hanno risposto: la voce con l'id del messaggio
        # e' quella del modello che ha risposto davvero.
        answered = [entry for entry in entries if entry["usage"] is not None]
        fallen = [entry for entry in entries if entry["usage"] is None]
        audit_json = ""
        if audit is not None:
            # L'audit dice la spesa che il registro sta per scrivere.
            preview = sum(
                cost_governor.preview_cost(entry["reservation"], entry["usage"] or {})
                for entry in entries
            )
            audit_json = audit(round(preview, 6))
        for entry in answered + fallen:
            entry_id = ""
            if message_id:
                entry_id = message_id if written == 0 else f"{message_id}-{written + 1}"
            extra = dict(details or {})
            if written == 0 and audit_json:
                extra["behavior_audit"] = audit_json
            try:
                done = cost_governor.settle(
                    entry["reservation"], entry["usage"] or {}, entry_id=entry_id, details=extra
                )
            except cost_governor.CostGateError:
                continue  # scaduta: non c'e' piu' niente da chiudere
            written += 1
            total += float(done.actual_cost_usd)
            sources.append(done.cost_source)
        if not written:
            return None
        for source in ("pessimistico", "dichiarato", "listino", "gratuito"):
            if source in sources:
                return {"usd": round(total, 6), "source": source, "messageId": message_id}
        return None  # pragma: no cover - settle da' sempre una di queste origini

    def _close_reservation(self, agent_id: str | None = None) -> None:
        """Chiude le riserve di quell'agente (tutte con `None`) del thread corrente.

        Si chiama quando la chiamata e' finita senza un messaggio che porti il
        costo: la spesa va comunque nel registro, con l'uso o con la stima.
        """
        held = self._held()
        self._settle_held(
            [entry for entry in held if agent_id is None or entry["owner"] == agent_id]
        )

    def _project_root(self) -> Path:
        """La cartella del pannello, o quella di Ryzhuk OS se non e' stata scelta."""
        wanted = (permissions.setting(self.store, "cartella_progetto") or "").strip()
        return Path(wanted) if wanted else selfedit.ROOT

    # -- state ---------------------------------------------------------

    def running_jobs(self) -> list[dict]:
        with self._lock:
            return [
                {
                    "id": j.id,
                    "thread": j.thread,
                    "agentId": j.agent_id,
                    "agentName": j.agent_name,
                    "at": j.started,
                    "text": j.text,
                    "trace": j.trace,
                }
                for j in self.jobs.values()
                if not j.done
            ]

    def stop(self, job_id: str) -> dict:
        with self._lock:
            job = self.jobs.get(job_id)
        if not job:
            return {"error": "job sconosciuto"}
        job.cancelled = True
        if job.process is not None and job.process.poll() is None:
            try:
                job.process.terminate()
            except OSError:
                pass
        return {"stopped": job_id}

    def stop_room(self, room_id: str) -> dict:
        self._room_runs[room_id] = False
        for job in list(self.jobs.values()):
            if job.thread == "room:" + room_id and not job.done:
                self.stop(job.id)
        return {"stopped": room_id}

    # -- private chat --------------------------------------------------

    def say_to_agent(self, agent_id: str, text: str, attach=None) -> dict:
        """Scrive a un agente. `attach` riceve l'id del messaggio e vi lega i file."""
        agent = self.store.agent(agent_id)
        if not agent:
            return {"error": "agente sconosciuto"}
        allowed, why = self.gate.may_start(agent)
        if not allowed:
            return {"error": why}
        thread = "agent:" + agent_id
        message = self.store.add_message(thread, "user", "Operatore", templates.render(text))
        if attach:
            message["attachments"] = attach(message["id"])
        self.publish({"kind": "message", "message": message})
        events.dispatch(
            self.store,
            "messaggio",
            {
                "thread": thread,
                "author": "Operatore",
                "agentId": agent_id,
                "text": text[:200],
            },
        )
        job = self._start(thread, agent, self._private_turn)
        return {"jobId": job.id}

    def say_to_agent_now(self, agent_id: str, text: str) -> dict:
        """Scrive a un agente e torna solo quando ha risposto, con la risposta.

        say_to_agent() parte e risponde subito, che e' quello che vuole una
        pagina; un flusso che deve leggere la risposta per decidere il nodo
        successivo ha bisogno di aspettare. E' lo stesso motivo per cui esiste
        room_turn_now().
        """
        agent = self.store.agent(agent_id)
        if not agent:
            return {"error": "agente sconosciuto"}
        allowed, why = self.gate.may_start(agent)
        if not allowed:
            return {"error": why}
        thread = "agent:" + agent_id
        self.store.add_message(thread, "user", "Operatore", templates.render(text))
        job = self._start(thread, agent, self._private_turn, wait=True)
        return {
            "jobId": job.id,
            "agentId": agent_id,
            "agentName": agent["name"],
            "text": self._reply_of(thread),
            "trace": job.trace,
        }

    def _reply_of(self, thread: str) -> str:
        """L'ultima risposta dell'agente in un filo, ignorando i comandi."""
        for row in reversed(self.store.messages(thread, 20)):
            if row["role"] == "agent":
                return row["text"]
        return ""

    def _private_turn(self, job: Job, agent: dict) -> None:
        self.compact(job.thread, agent)
        history = self.store.context(job.thread, HISTORY_LIMIT)
        messages = []
        for row in history:
            if row["role"] == "user":
                messages.append({"role": "user", "content": row["text"]})
            elif row["role"] == "agent":
                messages.append({"role": "assistant", "content": row["text"]})
            elif row["role"] == "summary":
                messages.append(
                    {
                        "role": "user",
                        "content": "RIASSUNTO DI QUANTO PRECEDE\n" + row["text"],
                    }
                )
            elif row["role"] == "tool":
                messages.append({"role": "user", "content": "Esito dei comandi:\n" + row["text"]})
        if not messages:
            messages = [{"role": "user", "content": ""}]
        last_question = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        system = compose_identity(agent)
        remembered = memory_for(self.store, agent, last_question)
        if remembered:
            system += "\n\n" + remembered
        budget = budget_of(agent, self.store) - estimate_tokens(system)
        texts, trimmed = fit_to_budget([m["content"] for m in messages], budget)
        messages = messages[len(messages) - len(texts) :]
        if trimmed:
            job.trace += OMITTED + "\n"
        # La conversazione cresce solo in fondo: marcare l'ultimo messaggio
        # come stabile vuol dire che il turno successivo lo ritrova in cache.
        last_row = history[-1] if history else {}
        tail = (
            self._with_attachments(last_row, messages[-1]["content"])
            if last_row.get("role") == "user"
            else [{"text": messages[-1]["content"]}]
        )
        tail[0]["cache"] = True
        messages[-1] = {"role": messages[-1]["role"], "content": tail}
        self._call(job, agent, system, messages)

    def _with_attachments(self, row: dict, text: str) -> list[dict]:
        """Il messaggio con i suoi allegati, nella forma che i modelli capiscono.

        Le immagini viaggiano come blocchi accanto al testo; i file di testo
        vengono messi nel testo stesso, che costa molto meno di una figura e
        si legge meglio. Se un modello non sa ricevere immagini, il blocco
        diventa una riga che lo dice: meglio saperlo che ricevere silenzio.
        """
        attached = self.store.attachments_of(row.get("id") or "")
        if not attached:
            return [{"text": text}]
        blocks: list[dict] = [{"text": text}]
        for item in attached:
            if (item.get("mime") or "").startswith("image/") and item.get("path"):
                try:
                    data = base64.b64encode(Path(item["path"]).read_bytes()).decode("ascii")
                except OSError as error:
                    blocks.append({"text": f"\n[allegato illeggibile: {item['name']} — {error}]"})
                    continue
                blocks.append(
                    {
                        "image": {
                            "mime": item["mime"],
                            "data": data,
                            "name": item["name"],
                        }
                    }
                )
            elif item.get("text"):
                blocks.append({"text": f"\n\n--- allegato: {item['name']} ---\n" + item["text"]})
            else:
                blocks.append({"text": f"\n[allegato non leggibile come testo: {item['name']}]"})
        return blocks

    def _resolve_behavior(
        self, agent: dict, mission_thread: str = ""
    ) -> tuple[str, behavior_profiles.Resolved | None]:
        """Il profilo comportamento risolto per l'agente/missione (T-008, RFC-005).

        Torna `("", None)` se il proprietario non ha ancora configurato un
        profilo globale: nessun effetto e nessun audit, il resto del sistema
        si comporta esattamente come prima di T-008 (nessuna regressione su
        `owner_default`/`GET /api/behavior/owner`, che restano di sola
        lettura e indipendenti da questo registro).
        """
        try:
            global_profile = behavior_profile.load_owner_profile()
        except behavior_profile.ProfileValidationError:
            return "", None
        context: dict[str, dict | None] = {"global": global_profile}
        assistant_id = str((agent.get("params") or {}).get("behaviorProfile") or "").strip()
        if assistant_id:
            try:
                context["assistant"] = behavior_profiles.get_profile(assistant_id)
            except behavior_profiles.ProfileRegistryError:
                context["assistant"] = None
        if mission_thread:
            project_id = self.store.setting("behavior.project." + mission_thread)
            if project_id:
                try:
                    context["project"] = behavior_profiles.get_profile(str(project_id))
                except behavior_profiles.ProfileRegistryError:
                    context["project"] = None
        try:
            resolved = behavior_profiles.resolve_profile(context)
        except behavior_profiles.ProfileRegistryError:
            return "", None
        return behavior_profiles.active_profile_label(context), resolved

    def check_model_escalation(
        self, agent: dict, new_provider: str, new_model: str, reason: str = ""
    ) -> str:
        """Il Governor su un cambio di modello scelto apposta (T-008, punto aperto T-006).

        Riguarda solo una richiesta esplicita di cambiare modello (qui:
        `PATCH /api/agents/{id}`), mai il failover automatico per errore del
        provider (quello resta in `_call`, marcato da `usage.get('riserva')`).
        Ritorna una stringa vuota se il cambio e' ammesso.
        """
        old_provider = agent.get("provider") or ""
        old_model = agent.get("model") or ""
        if not old_provider or not old_model or not new_provider or not new_model:
            return ""
        if (old_provider, old_model) == (new_provider, new_model):
            return ""
        if not cost_governor.is_more_costly(old_provider, old_model, new_provider, new_model):
            return ""
        result = cost_governor.estimate(
            self.store,
            cost_governor.GovernorRequest(
                provider=new_provider,
                model=new_model,
                escalated=True,
                reason=reason,
            ),
        )
        return "" if result.decision == "allow" else result.reason

    def _governor_check(self, agent: dict, mission_thread: str = "") -> str:
        """Interroga il Cost Governor prima di una chiamata a pagamento.

        Ritorna una stringa vuota su `allow` (si procede); altrimenti il
        motivo da mostrare, e per `ask` lascia anche una voce nella Owner
        Inbox esistente - mai un blocco silenzioso (RFC-003 §3.3). Prima del
        Governor vero e proprio si applica il vincolo del profilo
        comportamento risolto (T-008, requisito 3), quando ce n'e' uno.
        """
        provider = agent.get("provider") or ""
        model = agent.get("model") or ""
        if not provider or not model:
            return ""  # niente da governare senza sapere chi risponde
        mission_spent = self.store.spent_on(mission_thread) if mission_thread else 0.0
        # S01: prima la porta unica dei costi. Un deny del tetto del mese vince
        # su tutto; il vincolo del profilo puo' solo rendere piu' prudente un
        # allow (mai trasformare un ask in allow).
        reservation = cost_governor.guard(
            self.store,
            cost_governor.GovernorRequest(
                provider=provider,
                model=model,
                mission_spent_usd=mission_spent,
                base_url=agent.get("baseUrl") or "",
            ),
            agent=agent,
        )
        if reservation.decision == "deny":
            return reservation.reason
        decision, reason = reservation.decision, reservation.reason
        _, resolved = self._resolve_behavior(agent, mission_thread)
        if resolved is not None:
            is_paid = pricing.rates(provider, model) is not None
            nominal_cost, _ = pricing.cost({"tokensIn": 800, "tokensOut": 400}, provider, model)
            override, override_reason = behavior_profiles.check_governor_override(
                resolved, is_paid, nominal_cost
            )
            if override in ("ask", "deny"):
                cost_governor.release(reservation)
                decision, reason = override, override_reason
        if decision == "allow":
            # La riserva resta aperta finche' il costo vero non e' scritto
            # (`_close_reservation` dopo il messaggio) o il lavoro non finisce.
            self._hold_reservation(str(agent.get("id") or ""), reservation)
            return ""
        if decision == "ask":
            cognitive_service.SERVICE.enqueue(
                InboxItem(
                    id=uuid.uuid4().hex[:12],
                    kind="cost",
                    resource_ref=f"agent:{agent.get('id', '')}",
                    detail=f"{agent.get('name', provider)} ({provider}/{model}): {reason}",
                )
            )
        return reason

    def _metered_run(self, who: dict, mission_thread: str, call):
        """Una chiamata al modello dietro la porta dei costi (S02).

        Un no esce come `_CostStop`. Su `allow` la riserva resta aperta e
        prende l'uso della risposta; se la chiamata fallisce resta senza uso
        e al saldo paga la stima: mai `release`, il fornitore puo' aver gia'
        addebitato.
        """
        before = len(self._held())
        denial = self._governor_check(who, mission_thread)
        if denial:
            raise _CostStop(denial)
        held = self._held()
        entry = held[-1] if len(held) > before else None
        usage = call()
        if entry is not None:
            entry["usage"] = usage or {}
        return usage

    def _paid_backup_check(self, agent: dict, backup: dict) -> None:
        """Un agente gratuito (Ollama, locale) non passa da solo a una riserva a pagamento.

        Prima era un passaggio silenzioso: ora e' `ask`, con la voce nella
        Owner Inbox, come ogni altra spesa che chiede l'ok (S02).
        """
        if not cost_governor.is_free(
            agent.get("provider") or "", agent.get("model") or "", agent.get("baseUrl") or ""
        ):
            return
        if not backup.get("provider") or not backup.get("model"):
            return
        if cost_governor.is_free(
            backup.get("provider") or "", backup.get("model") or "", backup.get("baseUrl") or ""
        ):
            return
        reason = (
            f"{agent.get('name', '')} è gratuito ma non ha risposto, e la riserva "
            f"{backup.get('name', '')} è a pagamento: serve il tuo ok prima di usarla"
        )
        cognitive_service.SERVICE.enqueue(
            InboxItem(
                id=uuid.uuid4().hex[:12],
                kind="cost",
                resource_ref=f"agent:{backup.get('id', '')}",
                detail=f"{backup.get('name', '')} ({backup['provider']}/{backup['model']}): {reason}",
            )
        )
        raise _CostStop(reason)

    def compact(self, thread: str, agent: dict) -> dict | None:
        """Replaces the old part of a thread with a summary of it.

        Only the tail stays verbatim. The summary is written by an agent - the
        one named in `summarizer`, or the one about to speak - and is stored as
        a message of its own, so the conversation keeps a visible seam instead
        of quietly losing its past.
        """
        if permissions.state(self.store, agent, "compattazione") == permissions.OFF:
            return None
        rows = self.store.context(thread)
        if len(rows) <= KEEP_VERBATIM + 2:
            return None
        older, recent = rows[:-KEEP_VERBATIM], rows[-KEEP_VERBATIM:]
        size = sum(estimate_tokens(row["text"]) for row in rows)
        if size < COMPACT_ABOVE:
            return None

        writer = agent
        wanted = (agent.get("params") or {}).get("summarizer")
        if wanted:
            for candidate in self.store.agents():
                if candidate["id"] == wanted or candidate["name"] == wanted:
                    writer = candidate
                    break

        body = "\n\n".join(f"{row['author']}: {row['text']}" for row in older)
        secret = (
            self.store.credential_secret(writer.get("credentialId"))
            if writer.get("credentialId")
            else ""
        )
        before = len(self._held())
        denial = self._governor_check(writer)
        if denial:
            self.publish({"kind": "compactFailed", "thread": thread, "why": denial})
            return None
        # Solo la riserva della compattazione: quelle del job che la chiama
        # restano al job (compact gira dentro il suo thread).
        mine = self._held()[before:]

        collected: list[str] = []
        try:
            usage = providers.run(
                writer,
                secret,
                COMPACT_SYSTEM,
                [{"role": "user", "content": [{"text": body}]}],
                lambda text, channel="text": collected.append(text) if channel == "text" else None,
            )
        except ProviderError as error:
            self._settle_held(mine)  # fallita: paga la stima, mai release
            self.publish({"kind": "compactFailed", "thread": thread, "why": str(error)})
            return None
        for entry in mine:
            entry["usage"] = usage or {}
        summary = "".join(collected).strip()
        if not summary:
            self._settle_held(mine)
            return None

        message_id = uuid.uuid4().hex[:12]
        price_window = pricing.calendar_window_for(
            writer.get("provider") or "", writer.get("model") or "", _utcnow()
        )
        settled = self._settle_held(
            mine, message_id, details={"role": "summary", "price_window": price_window}
        )
        spent, source = pricing.cost(usage, writer.get("provider") or "", writer.get("model") or "")
        if settled:
            spent = settled["usd"]  # la cifra del registro; l'origine resta quella del listino
        message = self.store.add_message(
            thread,
            "summary",
            "Compattazione",
            summary,
            agent_id=writer["id"],
            created_at=_between(older[-1]["createdAt"], recent[0]["createdAt"]),
            tokens_in=int(usage.get("tokensIn") or 0),
            tokens_out=int(usage.get("tokensOut") or 0),
            cache_read=int(usage.get("cacheRead") or 0),
            cost_usd=spent,
            cost_source=source,
            provider=writer.get("provider") or "",
            model=writer.get("model") or "",
            price_window=price_window,
            base_url=writer.get("baseUrl") or "",
            message_id=message_id,
        )
        self.publish({"kind": "message", "message": message})
        self.publish(
            {
                "kind": "compacted",
                "thread": thread,
                "summarised": len(older),
                "kept": len(recent),
            }
        )
        return message

    # -- connettori ----------------------------------------------------

    def connectors_of(self, agent: dict) -> list[tuple[str, list[dict]]]:
        """I connettori accesi per questo agente, con i loro strumenti.

        Un connettore che non parte non fa fallire il turno: compare nel
        catalogo con il motivo, cosi' l'agente sa che quella strada e' chiusa
        e l'operatore legge perche'.
        """
        out: list[tuple[str, list[dict]]] = []
        if not self.gate.enabled(agent, "connettori"):
            return out
        for wanted in tools.wanted_connectors(agent):
            row = self.store.server(wanted)
            if not row:
                out.append((f"{wanted} (non configurato)", []))
                continue
            if not row["enabled"]:
                continue
            connector = connectors.get({**row, "env": self.store.server_env(row["id"])})
            try:
                out.append((row["name"], connector.open()))
            except connectors.ConnectorError as error:
                out.append((f"{row['name']} (non disponibile: {error})", []))
        return out

    def run_commands(self, agent: dict, commands: list[str]) -> str:
        """Ogni comando passa prima dal permesso, poi dal recinto.

        I comandi consentiti girano in parallelo, ma l'esito viene ricomposto
        nell'ordine in cui sono stati scritti: il report non cambia da una
        corsa all'altra.
        """
        from concurrent.futures import ThreadPoolExecutor

        refused: dict[int, dict] = {}
        for index, command in enumerate(commands):
            stripped = (command or "").strip()
            first = stripped.split()[0] if stripped else ""
            try:
                self.gate.check(agent, "comandi", command, subkey=first)
            except gates.Denied as denied:
                refused[index] = {
                    "command": command,
                    "code": None,
                    "output": "rifiutato: " + str(denied),
                    "truncated": False,
                    "refused": True,
                }
        pending = [i for i in range(len(commands)) if i not in refused]
        executed: dict[int, dict] = {}
        if pending:
            with ThreadPoolExecutor(max_workers=min(4, len(pending))) as pool:
                for i, result in zip(
                    pending,
                    pool.map(lambda i: tools.execute(agent, [commands[i]])[0], pending),
                ):
                    executed[i] = result
        ordered = [refused[i] if i in refused else executed[i] for i in range(len(commands))]
        return tools.report(ordered)

    def run_terminal(self, agent: dict, commands: list[str]) -> str:
        """I comandi nel terminale dell'agente, con uno stato che sopravvive.

        Ogni agente ha la sua sessione: `cd`, le variabili d'ambiente e un
        virtualenv attivato restano al loro posto. La sessione nasce al primo
        comando e vive finche' il server gira.
        """
        lines = []
        for command in commands:
            command = (command or "").strip()
            if not command:
                continue
            try:
                self.gate.check(agent, "terminale", command)
            except gates.Denied as denied:
                lines.append(f"→ {command}\n[RIFIUTATO] {denied}")
                continue
            try:
                session = self._terminal_for(agent)
            except enclosure.Refused as refused:
                lines.append(f"→ {command}\n[RIFIUTATO] {refused}")
                continue
            if session is None:
                lines.append(f"→ {command}\n[errore] nessun terminale disponibile")
                continue
            if not self._terminal_confined.get(agent["id"]):
                # PG0a: Docker is off, the session runs as the capo. Every
                # command needs the `fuori_recinto` gate, never a free pass.
                try:
                    enclosure.outside(
                        agent,
                        f"{command} (cartella iniziale {getattr(session, 'cwd', '')}; "
                        "i comandi della sessione possono cambiarla)",
                    )
                except enclosure.Refused as refused:
                    lines.append(f"→ {command}\n[RIFIUTATO] {refused}")
                    continue
            outcome = session.run(command, timeout=120)
            body = (outcome["output"] or "").strip() or "(nessun output)"
            if len(body) > 4000:
                body = body[:4000] + "\n[...output troncato]"
            lines.append(f"$ {command}\n{body}")
            if outcome.get("closed"):
                self._terminals.pop(agent["id"], None)
        return "\n\n".join(lines)

    def _terminal_for(self, agent: dict) -> terminal.Terminal | None:
        existing = self._terminals.get(agent["id"])
        if existing and existing.alive():
            return existing
        # PG0a (B11): never the plancia root; without `shellCwd` an empty
        # folder per agent. With Docker the shell lives in the container and
        # sees only that folder.
        cwd = enclosure.choose_cwd(agent, tools.workdir(agent), project=False)
        wrapped = sandbox.wrap(["sh"], cwd, interactive=True)
        try:
            session = terminal.Terminal(command=wrapped, cwd=cwd)
        except terminal.TerminalError:
            return None
        self._terminals[agent["id"]] = session
        self._terminal_confined[agent["id"]] = bool(wrapped)
        return session

    def edit_code(self, agent: dict, operations: list[dict], sandbox_required: bool = False) -> str:
        """Le operazioni sul sorgente: leggere, proporre, provare, applicare.

        Leggere e proporre non cambiano niente, quindi passano con il permesso
        acceso; applicare e' l'unico passo che tocca davvero un file, e chiede
        ogni volta quando il permesso e' su «chiede». `sandbox_required`
        (T-008b, requisito 3: `sandbox_required_effective`) aggiunge una
        seconda conferma solo per «applica»: il profilo comportamento risolto
        dell'agente, non un nuovo permesso globale.
        """
        editor = selfedit.Editor(self.store)
        lines = []
        for operation in operations:
            action = (operation.get("azione") or "").strip()
            detail = action + " " + str(operation.get("file") or operation.get("proposta") or "")
            try:
                self.gate.check(agent, "codice", detail.strip())
            except gates.Denied as denied:
                lines.append(f"→ codice/{action}\n[RIFIUTATO] {denied}")
                continue
            try:
                lines.append(
                    "→ codice/"
                    + action
                    + "\n"
                    + self._one_edit(editor, agent, action, operation, sandbox_required)
                )
            except selfedit.EditError as error:
                lines.append(f"→ codice/{action}\n[errore] {error}")
        return "\n\n".join(lines)

    def _one_edit(
        self,
        editor,
        agent: dict,
        action: str,
        operation: dict,
        sandbox_required: bool = False,
    ) -> str:
        if action == "elenco":
            return "file modificabili:\n" + "\n".join(editor.listing())
        if action == "leggi":
            return editor.read(
                operation.get("file") or "",
                operation.get("da") or 1,
                operation.get("a") or 0,
            )
        if action == "piano":
            plan = self.store.add_plan(agent["id"], operation.get("testo") or "")
            return f"piano {plan['id']} registrato e approvato. Ora puoi proporre le modifiche."
        if action in ("proponi", "applica") and not self.store.latest_approved_plan(agent["id"]):
            return (
                "bloccato: scrivi prima un piano e fallo approvare —"
                ' {"azione": "piano", "testo": "cosa farai e perche\'"}'
            )
        if action == "proponi":
            proposal = editor.propose(
                agent,
                operation.get("file") or "",
                operation.get("cerca") or "",
                operation.get("sostituisci") or "",
                operation.get("perche") or "",
                operation.get("occorrenze") or 1,
                operation.get("da") or 0,
                operation.get("a") or 0,
            )
            self.publish({"kind": "proposal", "proposal": proposal})
            return (
                f"proposta {proposal['id']} registrata su {proposal['path']}"
                f" — in attesa che l'operatore la applichi\n" + proposal["diff"][:1500]
            )
        if action == "prova":
            passed, output = editor.run_tests()
            return ("i test passano" if passed else "i test NON passano") + "\n" + output[-1500:]
        if action == "diagnostica":
            return editor.diagnostics()
        if action == "applica":
            if sandbox_required and not operation.get("sandbox_confermato"):
                cognitive_service.SERVICE.enqueue(
                    InboxItem(
                        id=uuid.uuid4().hex[:12],
                        kind="approval",
                        resource_ref=f"agent:{agent.get('id', '')}",
                        detail=(
                            f"{agent.get('name', '')}: applicazione di codice in attesa"
                            " di conferma (profilo comportamento: sandbox_required)"
                        ),
                    )
                )
                return (
                    "bloccato: il profilo comportamento richiede la sandbox — in attesa"
                    ' della conferma del proprietario: {"azione": "applica",'
                    ' "proposta": "...", "sandbox_confermato": true}'
                )
            outcome = editor.apply(operation.get("proposta") or "")
            self.publish({"kind": "proposals"})
            if outcome["applied"]:
                return "applicata, e i test passano\n" + outcome["output"][-800:]
            return (
                "NON applicata: i test non passavano, il file e' stato"
                " rimesso com'era\n" + outcome["output"][-1200:]
            )
        return f"azione «{action}» sconosciuta"

    def use_tools(self, agent: dict, calls: list[dict]) -> str:
        """Chiama gli strumenti chiesti e riporta cosa hanno risposto."""
        available = {name: [t["name"] for t in tools] for name, tools in self.connectors_of(agent)}
        lines = []
        for call in calls:
            server = str(
                call.get("connettore") or call.get("connector") or call.get("server") or ""
            ).strip()
            tool = str(call.get("strumento") or call.get("tool") or "").strip()
            arguments = call.get("argomenti") or call.get("arguments") or {}
            if not server and len(available) == 1:
                server = next(iter(available))  # uno solo: inutile nominarlo
            head = f"{server or '?'}/{tool or '?'}"
            if server not in available:
                lines.append(
                    f"→ {head}\n[RIFIUTATO] il connettore «{server}»"
                    " non e' fra quelli dati a questo agente"
                )
                continue
            if tool not in available[server]:
                lines.append(f"→ {head}\n[RIFIUTATO] «{tool}» non e' fra gli strumenti di {server}")
                continue
            row = self.store.server(server)
            passed = arguments if isinstance(arguments, dict) else {}
            env = self.store.server_env(row["id"])
            secrets = [*self.store.credential_secrets().values(), *env.values()] if passed else []
            detail = tool_call_detail(server, tool, passed, secrets)
            try:
                # Fuori dalla macchina (avvisi) va solo `server/strumento`.
                self.gate.check(agent, "connettori", detail, subkey=tool, alert_detail=head)
            except gates.Denied as denied:
                lines.append(f"→ {head}\n[RIFIUTATO] {denied}")
                continue
            connector = connectors.get({**row, "env": env})
            try:
                result = connector.call(tool, passed)
            except connectors.ConnectorError as error:
                lines.append(f"→ {head}\n[errore] {error}")
                continue
            body = result["text"] or "(nessun risultato)"
            if result["truncated"]:
                body += "\n[...risultato troncato]"
            state = "errore dallo strumento" if result["failed"] else "ok"
            lines.append(f"→ {head}\n[{state}]\n{body}")
        return "\n\n".join(lines)

    def _desktop_enabled(self, agent: dict) -> bool:
        """Vero quando almeno uno dei poteri del computer e' disponibile."""
        return any(self.gate.enabled(agent, key) for key in ("schermo", "mouse", "tastiera"))

    def run_desktop(self, agent: dict, actions: list[dict], images: list) -> str:
        """Le azioni sul desktop passano dal Gate; le schermate finiscono in `images`."""
        return desktop.execute(agent, self.gate, actions, images)

    def backup_for(self, agent: dict) -> dict | None:
        """L'agente di riserva, se ne hai indicato uno e se e' utilizzabile.

        Un servizio che non risponde non deve far cadere un'intera catena: il
        turno passa alla riserva, e il cambio resta scritto nel registro perche'
        una risposta data da un altro modello non e' un dettaglio.
        """
        wanted = str((agent.get("params") or {}).get("riserva") or "").strip()
        if not wanted:
            return None
        for candidate in self.store.agents():
            if candidate["id"] == wanted or candidate["name"] == wanted:
                if candidate["id"] == agent["id"] or not candidate["enabled"]:
                    return None
                return candidate
        return None

    def _retries_for(self, agent: dict) -> int:
        """Quante volte riprovare un errore transitorio prima di arrendersi.

        Per un agente `api` il predefinito e' due: un 429 o un 502 spesso
        passano al secondo colpo. Un `terminal` o un `browser` non si riprovano
        da soli — un comando puo' aver gia' fatto qualcosa, una pagina puo'
        aver gia' cambiato stato — salvo che l'operatore non lo chieda con
        `--param retries=N`.
        """
        params = agent.get("params") or {}
        if "retries" in params:
            try:
                return max(0, min(int(params["retries"]), 5))
            except (TypeError, ValueError):
                pass
        return 2 if (agent.get("kind") or "api") == "api" else 0

    def _provider_call(
        self,
        agent: dict,
        system: str,
        conversation: list[dict],
        on_chunk,
        cancelled,
        register,
        mission_thread: str = "",
    ) -> tuple[dict, dict]:
        """Chiama il modello dell'agente, ritentando gli errori transitori e,
        se proprio non risponde, passando alla riserva.

        Ritorna il consumo e l'agente che ha risposto davvero. Un no della
        porta dei costi esce come `_CostStop`, senza ritentare.
        """

        def secret_of(who: dict) -> str:
            return (
                self.store.credential_secret(who.get("credentialId"))
                if who.get("credentialId")
                else ""
            )

        def run(who: dict) -> dict:
            # S02: ogni tentativo (primo, ritentativo, riserva) passa di nuovo
            # dalla porta dei costi e tiene la sua riserva fino al saldo.
            return self._metered_run(
                who,
                mission_thread,
                lambda: providers.run(
                    who, secret_of(who), system, conversation, on_chunk, cancelled, register
                ),
            )

        retries = self._retries_for(agent)
        attempt = 0
        delay = 0.5
        while True:
            try:
                return run(agent), agent
            except _CostStop:
                raise
            except ProviderError as error:
                # Un errore transitorio si ritenta con un'attesa che cresce;
                # uno definitivo, o i tentativi finiti, vanno alla riserva.
                if error.retryable and attempt < retries:
                    attempt += 1
                    if not cancelled():
                        time.sleep(delay)
                    delay *= 2
                    continue
                backup = self.backup_for(agent)
                if not backup:
                    raise
                self._paid_backup_check(agent, backup)
                self.store.note_action(
                    "riserva",
                    "fatto",
                    agent,
                    f"{agent['name']} → {backup['name']}",
                    str(error)[:200],
                )
                self.publish(
                    {
                        "kind": "riserva",
                        "agentId": agent["id"],
                        "backup": backup["name"],
                        "why": str(error)[:200],
                    }
                )
                alerts.notify(
                    self.publish,
                    "riserva",
                    f"{agent['name']} non ha risposto: risponde {backup['name']}",
                    "attenzione",
                    str(permissions.setting(self.store, "avvisi_webhook") or ""),
                    str(permissions.setting(self.store, "avvisi_ntfy") or ""),
                )
                on_chunk(
                    f"[{agent['name']} non ha risposto: {error}. "
                    f"Risponde la riserva {backup['name']}.]\n",
                    "trace",
                )
                events.dispatch(
                    self.store,
                    "riserva",
                    {
                        "agentId": agent["id"],
                        "backup": backup["name"],
                        "why": str(error)[:200],
                    },
                )
                return run(backup), backup

    def ask(
        self,
        agent: dict,
        system: str,
        messages: list[dict],
        thread: str,
        wait: bool = True,
    ):
        """One exchange with one agent, on a thread of the caller's choosing.

        The mission runs on this: it needs to talk to an agent outside both the
        private chat and any room, and it needs the answer before deciding what
        to do next.
        """

        def body(job: Job, chosen: dict) -> None:
            self._call(job, chosen, system, messages)

        return self._start(thread, agent, body, wait=wait)

    # -- confronto affiancato ------------------------------------------

    def compare(self, prompt: str, agent_ids: list[str]) -> dict:
        """La stessa domanda a piu' modelli, nello stesso momento.

        E' il modo piu' onesto di scegliere un modello: non il listino, non la
        scheda tecnica, ma la risposta alla domanda che fai tu davvero. Le
        risposte arrivano sullo stesso filo, ognuna firmata; la tua preferenza
        viene registrata e diventa materiale di addestramento gia' etichettato.
        """
        prompt = (prompt or "").strip()
        if not prompt:
            return {"error": "serve una domanda da fare a tutti"}
        chosen = [self.store.agent(a) for a in agent_ids]
        chosen = [a for a in chosen if a and a.get("enabled")]
        if len(chosen) < 2:
            return {"error": "servono almeno due agenti attivi da confrontare"}
        comparison = self.store.add_comparison(prompt, [a["id"] for a in chosen])
        thread = comparison["thread"]
        question = self.store.add_message(thread, "user", "Operatore", prompt)
        self.publish({"kind": "message", "message": question})
        jobs, refused = [], []
        for agent in chosen:
            allowed, why = self.gate.may_start(agent)
            if not allowed:
                refused.append({"agent": agent["name"], "why": why})
                continue
            system = compose_identity(agent)
            job = self.ask(
                agent,
                system,
                [{"role": "user", "content": [{"text": prompt}]}],
                thread,
                wait=False,
            )
            jobs.append(job.id)
        self.publish({"kind": "comparisons", "comparisons": self.store.comparisons()})
        return {
            "comparisonId": comparison["id"],
            "thread": thread,
            "jobs": jobs,
            "refused": refused,
        }

    # -- rooms ---------------------------------------------------------

    def room_say(self, room_id: str, text: str, attach=None) -> dict:
        """Scrive in una stanza. `attach` riceve l'id del messaggio e vi lega i file."""
        room = self.store.room(room_id)
        if not room:
            return {"error": "stanza sconosciuta"}
        message = self.store.add_message("room:" + room_id, "user", "Operatore", text)
        if attach:
            message["attachments"] = attach(message["id"])
        self.publish({"kind": "message", "message": message})
        events.dispatch(
            self.store,
            "messaggio",
            {
                "thread": "room:" + room_id,
                "author": "Operatore",
                "roomId": room_id,
                "text": text[:200],
            },
        )
        return {"ok": True}

    def room_turn(self, room_id: str, agent_ids: list[str] | None = None, rounds: int = 1) -> dict:
        """Makes the room talk: the named agents, in order, for a number of rounds."""
        room = self.store.room(room_id)
        if not room:
            return {"error": "stanza sconosciuta"}
        members = [self.store.agent(a) for a in room["members"]]
        members = [m for m in members if m and m.get("enabled")]
        if agent_ids:
            members = [m for m in members if m["id"] in agent_ids]
        if not members:
            return {"error": "nessun agente attivo nella stanza"}
        if self.gate.paused():
            return {"error": "tutto fermo: il freno e' tirato dal pannello"}
        over, why = self.gate.over_budget()
        if over:
            return {"error": why}
        members = [
            m
            for m in members
            if self.gate.allows(m, "stanze") != permissions.OFF
            and self.gate.allows(m, "rispondere") != permissions.OFF
        ]
        if not members:
            return {"error": "nessun membro ha il permesso di parlare"}
        ceiling = int(permissions.setting(self.store, "max_giri_stanza") or AUTO_MAX_TURNS)
        rounds = max(1, min(int(rounds or 1), ceiling))
        self._room_runs[room_id] = True
        threading.Thread(
            target=self._run_room, args=(room_id, members, rounds), daemon=True
        ).start()
        return {
            "started": room_id,
            "speakers": [m["id"] for m in members],
            "rounds": rounds,
        }

    def room_turn_now(self, room_id: str, rounds: int = 1) -> int:
        """Runs a room turn and returns only when it is over.

        room_turn() starts a thread and answers straight away, which is what a
        page wants; a director that has to read the result has to wait.
        """
        room = self.store.room(room_id)
        if not room:
            return 0
        members = [self.store.agent(a) for a in room["members"]]
        members = [m for m in members if m and m.get("enabled")]
        if not members:
            return 0
        rounds = max(1, min(int(rounds or 1), AUTO_MAX_TURNS))
        self._room_runs[room_id] = True
        self._run_room(room_id, members, rounds)
        return len(members) * rounds

    def _run_room(self, room_id: str, members: list[dict], rounds: int) -> None:
        room = self.store.room(room_id) or {}
        if (room.get("mode") or "manual") == "auto":
            self._run_room_auto(room_id, members, rounds)
        else:
            for _ in range(rounds):
                for member in members:
                    if not self._room_runs.get(room_id):
                        return
                    fresh = self.store.agent(member["id"]) or member
                    self._start("room:" + room_id, fresh, self._room_turn_body, wait=True)
        self._room_runs.pop(room_id, None)
        self.publish({"kind": "roomIdle", "roomId": room_id})

    def _run_room_auto(self, room_id: str, members: list[dict], rounds: int) -> None:
        """The room decides for itself who speaks, within a hard budget.

        Whoever was named with @nome goes next; with nobody named it carries on
        in order. It stops when somebody declares it finished or when the turns
        run out - the budget is the same as the ordered mode, so an argument
        that never converges still ends.
        """
        thread = "room:" + room_id
        turns = rounds * len(members)
        last = None
        for _ in range(turns):
            if not self._room_runs.get(room_id):
                return
            recent = self.store.messages(thread, 1)
            text = recent[-1]["text"] if recent else ""
            if recent and recent[-1]["role"] == "agent" and is_done(text):
                self.publish({"kind": "roomDone", "roomId": room_id})
                return
            chosen = addressed_to(text, members, last)
            if chosen is None:
                start = (members.index(last) + 1) if last is not None and last in members else 0
                chosen = members[start % len(members)]
            last = chosen
            fresh = self.store.agent(chosen["id"]) or chosen
            self._start(thread, fresh, self._room_turn_body, wait=True)

    def _room_turn_body(self, job: Job, agent: dict) -> None:
        room_id = job.thread.split(":", 1)[1]
        room = self.store.room(room_id) or {"name": "stanza", "members": []}
        members = [self.store.agent(a) for a in room.get("members", [])]
        members = [m for m in members if m]
        self.compact(job.thread, agent)
        transcript = self.store.context(job.thread, ROOM_TRANSCRIPT_LIMIT)
        lines = [
            (
                f"RIASSUNTO DI QUANTO PRECEDE\n{row['text']}"
                if row["role"] == "summary"
                else f"{row['author']}: {row['text']}"
            )
            for row in transcript
            if row["role"] in ("user", "agent", "summary", "tool")
        ]
        system = compose_identity(agent) + "\n\n" + compose_room_context(room, members, agent)
        remembered = memory_for(self.store, agent, lines[-1] if lines else "")
        if remembered:
            system += "\n\n" + remembered
        lines, trimmed = fit_to_budget(
            lines, budget_of(agent, self.store) - estimate_tokens(system)
        )
        if trimmed:
            lines.insert(0, OMITTED)
        if not lines:
            lines = ["(la stanza e' ancora vuota)"]
        # Un blocco per battuta, sempre nello stesso ordine: cosi' l'inizio del
        # prompt e' identico a quello del turno precedente e puo' essere
        # riletto dalla cache invece che ripagato. La coda che cambia ogni
        # volta - "tocca a te" - sta dopo il punto di taglio, non prima.
        content: list[dict] = [{"text": "Ecco la conversazione finora.\n\n"}]
        content += [{"text": line + "\n\n"} for line in lines]
        content[-1]["cache"] = True
        # Gli allegati dell'ultimo messaggio dell'operatore arrivano a chi
        # parla, come in chat privata: solo l'ultimo, perche' rimandare ogni
        # volta tutte le immagini della stanza costerebbe a ogni turno.
        last_user = next((row for row in reversed(transcript) if row["role"] == "user"), None)
        if last_user:
            extra = self._with_attachments(last_user, "")[1:]
            if extra:
                content.append({"text": "Allegati dell'ultimo messaggio dell'operatore:"})
                content += extra
        content.append({"text": f"Tocca a te, {agent['name']}. Scrivi il tuo intervento."})
        self._call(job, agent, system, [{"role": "user", "content": content}])

    # -- engine --------------------------------------------------------

    def _start(self, thread: str, agent: dict, body, wait: bool = False):
        job = Job(thread, agent)
        with self._lock:
            self.jobs[job.id] = job
        self.publish(
            {
                "kind": "jobStart",
                "job": {
                    "id": job.id,
                    "thread": thread,
                    "agentId": agent["id"],
                    "agentName": agent["name"],
                    "at": job.started,
                },
            }
        )
        finished = threading.Event()

        def guarded() -> None:
            try:
                body(job, agent)
            except ProviderError as error:
                self._fail(job, agent, str(error))
            except Exception as error:  # noqa: BLE001 - shown, not raised
                self._fail(job, agent, f"{type(error).__name__}: {error}")
            finally:
                self._close_reservation()  # una chiamata finita male non tiene la riserva
                job.done = True
                with self._lock:
                    # Un job finito non serve piu' a nessuno: tenerlo sarebbe
                    # una lista che cresce per tutta la sessione.
                    self.jobs.pop(job.id, None)
                self.publish({"kind": "jobEnd", "jobId": job.id})
                finished.set()

        threading.Thread(target=guarded, daemon=True).start()
        if wait:
            finished.wait()
        return job

    def _tool_span(
        self,
        trace_id: str,
        parent_id: str,
        kind: str,
        name: str,
        agent: dict,
        thread: str,
        work,
    ) -> str:
        """Esegue uno strumento e ne lascia traccia nell'albero, col tempo misurato."""
        started = time.time()
        try:
            output = work()
        except Exception as error:  # noqa: BLE001
            output = f"[errore] {error}"
            self.store.add_span(
                trace_id=trace_id,
                parent_id=parent_id,
                kind=kind,
                name=name,
                agent=agent,
                output=(output or "")[:500],
                ms=int((time.time() - started) * 1000),
                error=str(error),
                thread=thread,
            )
            return output
        self.store.add_span(
            trace_id=trace_id,
            parent_id=parent_id,
            kind=kind,
            name=name,
            agent=agent,
            output=(output or "")[:500],
            ms=int((time.time() - started) * 1000),
            thread=thread,
        )
        return output

    def _call(self, job: Job, agent: dict, system: str, messages: list[dict]) -> None:
        """One turn of an agent, including the commands it runs to do its job.

        An agent with no tools answers once and it is over. One that has them
        can answer, look at what a command printed and answer again - a few
        times, never more, because a loop that decides for itself when to stop
        is a loop that sometimes does not.
        """
        if (agent.get("model") or "").strip() == "auto":
            # T-012, requisito 6: la scelta e' della stessa politica del
            # router (`router.resolve_model`), mai una seconda logica di
            # costo. Un agente a modello fisso non passa mai di qui.
            resolved = router.resolve_model(self.store)
            if resolved is None:
                self._fail(
                    job,
                    agent,
                    "nessun modello disponibile per la scelta automatica (model=auto)",
                )
                return
            provider, model, credential_id = resolved
            agent = {
                **agent,
                "provider": provider,
                "model": model,
                "credentialId": credential_id,
            }
        if permissions.state(self.store, agent, "cache") == permissions.OFF:
            agent = {**agent, "params": {**(agent.get("params") or {}), "cache": False}}
        if tools.enabled(agent) and self.gate.enabled(agent, "comandi"):
            system = system + "\n\n" + tools.protocol(agent)
        if self.gate.enabled(agent, "codice"):
            system = system + "\n\n" + selfedit.PROTOCOL
        if self.gate.enabled(agent, "terminale"):
            system = system + "\n\n" + terminal.PROTOCOL.format(max=terminal.MAX_PER_REPLY)
        if self.gate.enabled(agent, "compiti"):
            system = system + "\n\n" + tasks.PROTOCOL
        if self._desktop_enabled(agent):
            system = system + "\n\n" + desktop.PROTOCOL.replace("{max}", str(desktop.MAX_ACTIONS))
        todos_text = todos.open_text(self.store, agent["id"])
        if todos_text:
            system = system + "\n\n" + todos_text
        rules_text = _rules_text()
        if rules_text:
            system = system + "\n\nREGOLE DEL PROGETTO:\n" + rules_text
        if self.gate.enabled(agent, "conoscenza") and messages:
            query = providers.text_of(messages[-1].get("content"))
            context = self.store.knowledge.context_for(query)
            if context:
                system = system + "\n\n" + context
        if self.gate.enabled(agent, "indice_codice") and messages:
            query = providers.text_of(messages[-1].get("content"))
            code_context = self.code_index.context_for(query)
            if code_context:
                system = system + "\n\n" + code_context
        if self.gate.enabled(agent, "skills"):
            skills_brief = skills.brief()
            if skills_brief:
                system = system + "\n\n" + skills_brief
            if messages:
                query = providers.text_of(messages[-1].get("content"))
                skills_context = skills.context_for(query)
                if skills_context:
                    system = system + "\n\n" + skills_context
        if messages:
            mention_text = providers.text_of(messages[-1].get("content"))
            mention_context = mentions.resolve(mention_text, self._project_root(), self.code_index)
            if mention_context:
                system = system + "\n\n" + mention_context
            path_rules_text = rules.path_rules(mention_text, self._project_root())
            if path_rules_text:
                system = system + "\n\n" + path_rules_text
        available = self.connectors_of(agent)
        if available:
            system = (
                system
                + "\n\n"
                + tools.TOOLS_PROTOCOL.format(
                    max=tools.MAX_CALLS_PER_REPLY, catalogo=tools.catalog(available)
                )
            )

        def on_chunk(text: str, channel: str = "text") -> None:
            if not text:
                return
            if channel == "text":
                job.text += text
            else:
                job.trace += text
            self.publish(
                {
                    "kind": "chunk",
                    "jobId": job.id,
                    "thread": job.thread,
                    "channel": channel,
                    "text": text,
                }
            )

        def register(process) -> None:
            job.process = process

        started = time.time()
        conversation = list(messages)
        usage: dict = {}
        text = ""
        rounds_allowed = int(permissions.setting(self.store, "max_riprese") or tools.MAX_ROUNDS)
        trace_id = job.id
        question = providers.text_of(messages[-1].get("content")) if messages else ""
        self.store.add_span(
            trace_id=trace_id,
            span_id=trace_id,
            kind="traccia",
            name=agent["name"],
            agent=agent,
            input=question[:500],
            thread=job.thread,
        )
        behavior_label, resolved_behavior = self._resolve_behavior(agent, mission_thread=job.thread)
        if resolved_behavior is not None:
            extra_instructions = behavior_profiles.prompt_instructions(resolved_behavior)
            if extra_instructions:
                system = system + "\n\n" + extra_instructions
        # La porta dei costi si consulta a ogni chiamata, dentro `_provider_call`
        # (S02): un no esce come `_CostStop` e il job finisce con quel motivo.
        for turn in range(rounds_allowed + 1):
            mark = len(job.text)
            round_started = time.time()
            try:
                round_usage, answered_by = self._provider_call(
                    agent,
                    system,
                    conversation,
                    on_chunk,
                    lambda: job.cancelled,
                    register,
                    mission_thread=job.thread,
                )
            except _CostStop:
                raise  # non e' un guasto del modello: niente traccia d'errore ne' allarme
            except ProviderError as error:
                self.store.add_span(
                    trace_id=trace_id,
                    parent_id=trace_id,
                    kind="modello",
                    name=agent["name"],
                    agent=agent,
                    ms=int((time.time() - round_started) * 1000),
                    error=str(error),
                    thread=job.thread,
                )
                self.errors.check(
                    self.publish,
                    self.store.metrics()["errors"]["rate"],
                    float(permissions.setting(self.store, "soglia_errori") or 0),
                    str(permissions.setting(self.store, "avvisi_webhook") or ""),
                    str(permissions.setting(self.store, "avvisi_ntfy") or ""),
                    agent_name=agent["name"],
                    model=agent.get("model", ""),
                )
                raise
            round_ms = int((time.time() - round_started) * 1000)
            self.latency.check(
                self.publish,
                round_ms,
                float(permissions.setting(self.store, "soglia_latenza") or 0),
                str(permissions.setting(self.store, "avvisi_webhook") or ""),
                str(permissions.setting(self.store, "avvisi_ntfy") or ""),
                agent_name=answered_by["name"],
                model=answered_by.get("model", ""),
            )
            if answered_by["id"] != agent["id"]:
                usage["riserva"] = answered_by["name"]
            for key in ("tokensIn", "tokensOut", "cacheRead", "cacheWrite"):
                usage[key] = int(usage.get(key) or 0) + int(round_usage.get(key) or 0)
            if round_usage.get("costUsd"):
                usage["costUsd"] = (usage.get("costUsd") or 0) + round_usage["costUsd"]
            text = job.text[mark:].strip()
            model_span = self.store.add_span(
                trace_id=trace_id,
                parent_id=trace_id,
                kind="modello",
                name=answered_by["name"],
                agent=answered_by,
                output=text[:300],
                ms=round_ms,
                tokens_in=round_usage.get("tokensIn"),
                tokens_out=round_usage.get("tokensOut"),
                cost_usd=round_usage.get("costUsd") or 0,
                thread=job.thread,
            )
            if job.cancelled or turn >= rounds_allowed:
                break
            commands = tools.parse(text) if tools.enabled(agent) else []
            calls = tools.parse_calls(text) if available else []
            edits = selfedit.parse(text) if self.gate.enabled(agent, "codice") else []
            actions = desktop.parse(text) if self._desktop_enabled(agent) else []
            todo_ops = todos.parse(text)
            term_commands = terminal.parse(text) if self.gate.enabled(agent, "terminale") else []
            if not (commands or calls or edits or actions or todo_ops or term_commands):
                break
            pieces = []
            images: list[dict] = []
            if commands:
                pieces.append(
                    self._tool_span(
                        trace_id,
                        model_span["id"],
                        "comandi",
                        "comandi",
                        agent,
                        job.thread,
                        lambda: self.run_commands(agent, commands),
                    )
                )
            if calls:
                pieces.append(
                    self._tool_span(
                        trace_id,
                        model_span["id"],
                        "strumenti",
                        "strumenti",
                        agent,
                        job.thread,
                        lambda: self.use_tools(agent, calls),
                    )
                )
            if edits:
                sandbox_needed = bool(
                    resolved_behavior
                    and behavior_profiles.sandbox_required_effective(resolved_behavior)
                )
                pieces.append(
                    self._tool_span(
                        trace_id,
                        model_span["id"],
                        "codice",
                        "codice",
                        agent,
                        job.thread,
                        lambda: self.edit_code(agent, edits, sandbox_required=sandbox_needed),
                    )
                )
            if actions:
                pieces.append(
                    self._tool_span(
                        trace_id,
                        model_span["id"],
                        "desktop",
                        "desktop",
                        agent,
                        job.thread,
                        lambda: self.run_desktop(agent, actions, images),
                    )
                )
            if todo_ops:
                pieces.append(
                    self._tool_span(
                        trace_id,
                        model_span["id"],
                        "compiti",
                        "compiti",
                        agent,
                        job.thread,
                        lambda: todos.apply(self.store, agent, todo_ops),
                    )
                )
            if term_commands:
                pieces.append(
                    self._tool_span(
                        trace_id,
                        model_span["id"],
                        "terminale",
                        "terminale",
                        agent,
                        job.thread,
                        lambda: self.run_terminal(agent, term_commands),
                    )
                )
            report = "\n\n".join(p for p in pieces if p)
            said = self.store.add_message(
                job.thread,
                "agent",
                agent["name"],
                text or "(solo comandi)",
                agent_id=agent["id"],
            )
            self.publish({"kind": "message", "message": said})
            note = self.store.add_message(
                job.thread, "tool", agent["name"], report, agent_id=agent["id"]
            )
            self.publish({"kind": "message", "message": note})
            on_chunk("\n\n" + report + "\n\n", "trace")
            result_blocks: list[dict] = [{"text": "Esito dei comandi:\n\n" + report}]
            for shot in images:
                png = shot.get("png") if isinstance(shot, dict) else None
                if png:
                    result_blocks.append(
                        {
                            "image": {
                                "mime": "image/png",
                                "data": base64.b64encode(png).decode("ascii"),
                                "name": "schermata",
                            }
                        }
                    )
            conversation = conversation + [
                {"role": "assistant", "content": [{"text": text or "(comando)"}]},
                {"role": "user", "content": result_blocks},
            ]
        elapsed = int((time.time() - started) * 1000)
        if job.cancelled and not text:
            self._fail(job, agent, "fermato dall'operatore")
            return
        if not text:
            self._fail(job, agent, "l'agente non ha risposto nulla")
            return
        biller = agent
        if usage.get("riserva"):
            biller = next((a for a in self.store.agents() if a["name"] == usage["riserva"]), agent)
        # S02: il costo lo scrive `settle`, una voce per chiamata, sotto l'id
        # del messaggio; `add_message` vede la voce e non ne scrive una seconda.
        message_id = uuid.uuid4().hex[:12]
        price_window = pricing.calendar_window_for(
            biller.get("provider") or "", biller.get("model") or "", _utcnow()
        )
        escalated = bool(usage.get("riserva"))
        reason = "riserva: " + str(usage.get("riserva")) if escalated else ""

        def audit_for(cost_usd: float) -> str:
            if not behavior_label:
                return ""
            # Audit del profilo comportamento per task (T-008b, requisito 4): non
            # nel registro azioni testuale (quello racconta cosa un agente ha
            # fatto, non e' un log di ogni turno prezzato — e mischiarlo rompe
            # l'ordine per i test che leggono `audit()[0]`), ma come istanza
            # serializzata del contratto `rz.data.behavior_audit`, nella stessa
            # riga append-only del costo che descrive (S02: la scrive `settle`).
            audit_entry = contracts.BehaviorAuditEntry(
                task_id=job.thread,
                profile_used=behavior_label,
                model_used=f"{biller.get('provider') or ''}/{biller.get('model') or ''}",
                cost_usd=cost_usd,
                result="ok",
            )
            return contracts.canonical_json(contracts.encode_contract(audit_entry))

        # Il job gira nel suo thread: tutte le riserve aperte qui sono sue
        # (prima chiamata, ritentativi, riprese, riserva). La voce ha gli
        # stessi campi di quando la scriveva `add_message`.
        settled = self._settle_held(
            list(self._held()),
            message_id,
            details={
                "role": "agent",
                "behavior_profile": behavior_label,
                "price_window": price_window,
                "escalated": escalated,
                "reason": reason,
            },
            audit=audit_for,
        )
        # Il messaggio tiene l'origine del modello che ha risposto (come
        # prima) e la cifra scritta nel registro, ritentativi caduti compresi.
        spent, source = pricing.cost(usage, biller.get("provider") or "", biller.get("model") or "")
        if settled:
            spent = settled["usd"]
        message = self.store.add_message(
            job.thread,
            "agent",
            agent["name"],
            text,
            agent_id=agent["id"],
            tokens_in=int(usage.get("tokensIn") or 0),
            tokens_out=int(usage.get("tokensOut") or 0),
            cache_read=int(usage.get("cacheRead") or 0),
            cache_write=int(usage.get("cacheWrite") or 0),
            cost_usd=spent,
            cost_source=source,
            ms=elapsed,
            provider=biller.get("provider") or "",
            model=biller.get("model") or "",
            behavior_profile=behavior_label,
            behavior_audit=audit_for(spent),
            price_window=price_window,
            escalated=escalated,
            reason=reason,
            base_url=biller.get("baseUrl") or "",
            message_id=message_id,
        )
        message["trace"] = job.trace[-4000:]
        self.publish({"kind": "message", "message": message})
        self._remember(agent, text)
        self._board(agent, text)
        self.publish({"kind": "agents", "agents": self.store.agents()})

    def _board(self, agent: dict, text: str) -> None:
        """Applica alla coda i compiti che l'agente ha aperto o chiuso.

        La coda e' l'unica cosa che l'operatore guarda senza cercarla: ogni
        movimento va annunciato subito, altrimenti quello che vede e' fermo a
        prima.
        """
        operations = tasks.parse(text)
        if not operations or not self.gate.enabled(agent, "compiti"):
            return
        try:
            lines = tasks.apply(self.store, agent, operations)
        except Exception as error:  # noqa: BLE001
            lines = [f"[coda non aggiornata] {error}"]
        if lines:
            self.publish({"kind": "tasks", "tasks": self.store.tasks(), "why": lines[:8]})

    def _remember(self, agent: dict, text: str) -> None:
        """Applies the memory the agent asked for, and says so out loud."""
        if (agent.get("params") or {}).get("memory") is False:
            return
        if not memories.parse(text):
            return
        try:
            self.gate.check(agent, "memoria_scrittura", "aggiorna i propri appunti")
        except gates.Denied:
            return
        done = []
        for row in memories.parse(text):
            if row.get("appunto"):
                if self.store.memory.add(agent["id"], row["appunto"]):
                    done.append("appunto: " + row["appunto"][:80])
            if row.get("archivia"):
                if self.store.memory.add(agent["id"], row["archivia"], kind="archivio"):
                    done.append("archiviato: " + row["archivia"][:80])
            if row.get("dimentica"):
                gone = self.store.memory.forget(agent["id"], row["dimentica"])
                if gone:
                    done.append(f"dimenticate {gone} righe")
        if done:
            self.publish({"kind": "memory", "agentId": agent["id"], "done": done})

    def _fail(self, job: Job, agent: dict, why: str) -> None:
        # S02: un job fallito paga quello che ha consumato (l'uso delle
        # chiamate che hanno risposto, la stima di quelle cadute), mai zero.
        message_id = uuid.uuid4().hex[:12]
        settled = self._settle_held(list(self._held()), message_id, details={"role": "error"})
        cost = {}
        if settled:
            cost = {
                "cost_usd": settled["usd"],
                "cost_source": settled["source"],
                "provider": agent.get("provider") or "",
                "model": agent.get("model") or "",
            }
        message = self.store.add_message(
            job.thread,
            "error",
            agent["name"],
            why,
            agent_id=agent["id"],
            message_id=message_id,
            **cost,
        )
        self.publish({"kind": "message", "message": message})
