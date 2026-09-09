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

import threading
import time
import uuid

from . import providers
from .providers import ProviderError

HISTORY_LIMIT = 30            # scambi passati passati a un agente in privato
ROOM_TRANSCRIPT_LIMIT = 40    # righe di stanza date come contesto
AUTO_MAX_TURNS = 12           # tetto duro: una catena automatica finisce sempre


def compose_identity(agent: dict) -> str:
    """The system prompt: who the agent is, before anything it is asked to do."""
    parts = []
    name = agent.get("name") or "agente"
    role = (agent.get("role") or "").strip()
    parts.append(f"Ti chiami {name}." + (f" Il tuo ruolo: {role}." if role else ""))
    capabilities = agent.get("capabilities") or []
    if capabilities:
        parts.append("Le tue capacita' dichiarate: " + ", ".join(capabilities) + ".")
        parts.append("Se ti viene chiesto qualcosa fuori da queste capacita', dillo"
                     " invece di improvvisare.")
    instructions = (agent.get("instructions") or "").strip()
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
        lines.append("Partecipano anche: " + "; ".join(
            f"{m['name']}" + (f" ({m['role']})" if m.get("role") else "") for m in others) + ".")
    lines += [
        "C'e' anche l'operatore umano, che compare come «Operatore».",
        "Rispondi solo per te: non scrivere le battute degli altri e non ripetere"
        " quello che hanno gia' detto.",
        "Puoi rivolgerti a un altro partecipante citandolo con @nome.",
        "Sii breve: una risposta di gruppo lunga blocca gli altri.",
    ]
    return "\n".join(lines)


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
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._room_runs: dict[str, bool] = {}

    # -- state ---------------------------------------------------------

    def running_jobs(self) -> list[dict]:
        with self._lock:
            return [{"id": j.id, "thread": j.thread, "agentId": j.agent_id,
                     "agentName": j.agent_name, "at": j.started, "text": j.text,
                     "trace": j.trace}
                    for j in self.jobs.values() if not j.done]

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

    def say_to_agent(self, agent_id: str, text: str) -> dict:
        agent = self.store.agent(agent_id)
        if not agent:
            return {"error": "agente sconosciuto"}
        thread = "agent:" + agent_id
        message = self.store.add_message(thread, "user", "Operatore", text)
        self.publish({"kind": "message", "message": message})
        job = self._start(thread, agent, self._private_turn)
        return {"jobId": job.id}

    def _private_turn(self, job: Job, agent: dict) -> None:
        history = self.store.messages(job.thread, HISTORY_LIMIT)
        messages = []
        for row in history:
            if row["role"] == "user":
                messages.append({"role": "user", "content": row["text"]})
            elif row["role"] == "agent":
                messages.append({"role": "assistant", "content": row["text"]})
        if not messages:
            messages = [{"role": "user", "content": ""}]
        self._call(job, agent, compose_identity(agent), messages)

    # -- rooms ---------------------------------------------------------

    def room_say(self, room_id: str, text: str) -> dict:
        room = self.store.room(room_id)
        if not room:
            return {"error": "stanza sconosciuta"}
        message = self.store.add_message("room:" + room_id, "user", "Operatore", text)
        self.publish({"kind": "message", "message": message})
        return {"ok": True}

    def room_turn(self, room_id: str, agent_ids: list[str] | None = None,
                  rounds: int = 1) -> dict:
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
        rounds = max(1, min(int(rounds or 1), AUTO_MAX_TURNS))
        self._room_runs[room_id] = True
        threading.Thread(target=self._run_room, args=(room_id, members, rounds),
                         daemon=True).start()
        return {"started": room_id, "speakers": [m["id"] for m in members],
                "rounds": rounds}

    def _run_room(self, room_id: str, members: list[dict], rounds: int) -> None:
        for _ in range(rounds):
            for member in members:
                if not self._room_runs.get(room_id):
                    return
                fresh = self.store.agent(member["id"]) or member
                job = self._start("room:" + room_id, fresh, self._room_turn_body,
                                  wait=True)
                if job is None:
                    return
        self.publish({"kind": "roomIdle", "roomId": room_id})

    def _room_turn_body(self, job: Job, agent: dict) -> None:
        room_id = job.thread.split(":", 1)[1]
        room = self.store.room(room_id) or {"name": "stanza", "members": []}
        members = [self.store.agent(a) for a in room.get("members", [])]
        members = [m for m in members if m]
        transcript = self.store.messages(job.thread, ROOM_TRANSCRIPT_LIMIT)
        lines = [f"{row['author']}: {row['text']}" for row in transcript
                 if row["role"] in ("user", "agent")]
        body = "\n\n".join(lines) if lines else "(la stanza e' ancora vuota)"
        system = compose_identity(agent) + "\n\n" + compose_room_context(room, members, agent)
        prompt = ("Ecco la conversazione finora.\n\n" + body
                  + f"\n\nTocca a te, {agent['name']}. Scrivi il tuo intervento.")
        self._call(job, agent, system, [{"role": "user", "content": prompt}])

    # -- engine --------------------------------------------------------

    def _start(self, thread: str, agent: dict, body, wait: bool = False):
        job = Job(thread, agent)
        with self._lock:
            self.jobs[job.id] = job
        self.publish({"kind": "jobStart", "job": {
            "id": job.id, "thread": thread, "agentId": agent["id"],
            "agentName": agent["name"], "at": job.started}})
        finished = threading.Event()

        def guarded() -> None:
            try:
                body(job, agent)
            except ProviderError as error:
                self._fail(job, agent, str(error))
            except Exception as error:                # noqa: BLE001 - shown, not raised
                self._fail(job, agent, f"{type(error).__name__}: {error}")
            finally:
                job.done = True
                self.publish({"kind": "jobEnd", "jobId": job.id})
                finished.set()

        threading.Thread(target=guarded, daemon=True).start()
        if wait:
            finished.wait()
        return job

    def _call(self, job: Job, agent: dict, system: str, messages: list[dict]) -> None:
        secret = (self.store.credential_secret(agent.get("credentialId"))
                  if agent.get("credentialId") else "")

        def on_chunk(text: str, channel: str = "text") -> None:
            if not text:
                return
            if channel == "text":
                job.text += text
            else:
                job.trace += text
            self.publish({"kind": "chunk", "jobId": job.id, "thread": job.thread,
                          "channel": channel, "text": text})

        def register(process) -> None:
            job.process = process

        started = time.time()
        usage = providers.run(agent, secret, system, messages, on_chunk,
                              lambda: job.cancelled, register)
        elapsed = int((time.time() - started) * 1000)
        text = job.text.strip()
        if job.cancelled and not text:
            self._fail(job, agent, "fermato dall'operatore")
            return
        if not text:
            self._fail(job, agent, "l'agente non ha risposto nulla")
            return
        message = self.store.add_message(
            job.thread, "agent", agent["name"], text, agent_id=agent["id"],
            tokens_in=int(usage.get("tokensIn") or 0),
            tokens_out=int(usage.get("tokensOut") or 0),
            cost_usd=float(usage.get("costUsd") or 0.0), ms=elapsed)
        message["trace"] = job.trace[-4000:]
        self.publish({"kind": "message", "message": message})
        self.publish({"kind": "agents", "agents": self.store.agents()})

    def _fail(self, job: Job, agent: dict, why: str) -> None:
        message = self.store.add_message(job.thread, "error", agent["name"], why,
                                         agent_id=agent["id"])
        self.publish({"kind": "message", "message": message})
