"""Persistent long-running execution state for agent missions.

The runtime stores compact checkpoints rather than conversation transcripts.
A worker can stop, restart, change model/provider, or resume hours later while
retaining the mission contract, durable facts, artifacts, completed work and
the next action.

The state object is intentionally JSON-serializable so it can later be backed by
SQLite/Postgres/object storage without changing the orchestration API.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any

from .no_progress_guard import NoProgressGuard, ProgressDecision

# Stessa forma accettata dal driver degli agenti esterni (S16b) per `--resume`.
_SESSION_ID = re.compile(r"[A-Za-z0-9-]{1,128}")


class CheckpointKind(str, Enum):
    START = "start"
    PROGRESS = "progress"
    HANDOFF = "handoff"
    BLOCKED = "blocked"
    REVIEW = "review"
    COMPLETE = "complete"


@dataclass(frozen=True)
class DurableFact:
    key: str
    value: str
    source_ref: str
    confidence: float = 1.0
    expires_at: float | None = None

    def valid(self, now: float | None = None) -> bool:
        return self.expires_at is None or self.expires_at > (time.time() if now is None else now)


@dataclass(frozen=True)
class Checkpoint:
    mission_id: str
    work_order_id: str
    sequence: int
    kind: CheckpointKind
    objective: str
    state: str
    completed: tuple[str, ...] = ()
    next_actions: tuple[str, ...] = ()
    durable_facts: tuple[DurableFact, ...] = ()
    artifact_refs: tuple[str, ...] = ()
    context_refs: tuple[str, ...] = ()
    blockers: tuple[str, ...] = ()
    summary: str = ""
    token_spent: int = 0
    created_at: float = field(default_factory=time.time)
    state_hash: str = ""
    # S20: spesa gia' scritta nel registro costi per l'incarico, modello e sessione esterna.
    spent_usd: float = 0.0
    model_id: str = ""
    external_session_id: str = ""
    # S20: the no-progress guard snapshot after this checkpoint (``NoProgressGuard``).
    progress_digest: str = ""
    progress_streak: int = 0

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise ValueError("checkpoint sequence must be non-negative")
        if self.token_spent < 0:
            raise ValueError("token_spent cannot be negative")
        if self.spent_usd < 0:
            raise ValueError("spent_usd cannot be negative")

    def progress_state(self) -> dict[str, object]:
        """Cio' che misura il lavoro fatto: riassunto, token e spesa non sono progresso."""
        return {
            "state": self.state,
            "completed": list(self.completed),
            "next_actions": list(self.next_actions),
            "durable_facts": sorted((fact.key, fact.value) for fact in self.durable_facts),
            "artifact_refs": list(self.artifact_refs),
            "blockers": list(self.blockers),
        }

    def compact(
        self, max_summary_chars: int = 1200, *, now: float | None = None
    ) -> dict[str, object]:
        """Return the minimum resume packet; never includes conversation history."""
        return {
            "mission_id": self.mission_id,
            "work_order_id": self.work_order_id,
            "sequence": self.sequence,
            "kind": self.kind.value,
            "objective": self.objective,
            "state": self.state,
            "completed": self.completed,
            "next_actions": self.next_actions,
            "durable_facts": [asdict(fact) for fact in self.durable_facts if fact.valid(now)],
            "artifact_refs": self.artifact_refs,
            "context_refs": self.context_refs,
            "blockers": self.blockers,
            "summary": self.summary[:max_summary_chars],
            "token_spent": self.token_spent,
            "created_at": self.created_at,
            "spent_usd": self.spent_usd,
            "model_id": self.model_id,
        }

    def with_hash(self) -> "Checkpoint":
        payload = json.dumps(
            self.compact(now=self.created_at), sort_keys=True, separators=(",", ":")
        )
        return replace(self, state_hash=hashlib.sha256(payload.encode()).hexdigest())


@dataclass(frozen=True)
class ResumePacket:
    mission_id: str
    work_order_id: str
    objective: str
    resume_from_sequence: int
    state: str
    next_actions: tuple[str, ...]
    durable_facts: tuple[DurableFact, ...]
    artifact_refs: tuple[str, ...]
    context_refs: tuple[str, ...]
    blockers: tuple[str, ...]
    compact_summary: str
    prior_token_spent: int
    state_hash: str
    completed: tuple[str, ...] = ()
    prior_spent_usd: float = 0.0
    model_id: str = ""
    external_session_id: str = ""
    no_progress: bool = False

    def to_dict(self) -> dict[str, object]:
        """Forma JSON del pacchetto, per farlo viaggiare nella coda durevole (MZ4d)."""
        data = asdict(self)
        for key, value in data.items():
            if isinstance(value, tuple):
                data[key] = list(value)
        return data

    @classmethod
    def from_dict(cls, data: object) -> "ResumePacket":
        """Ricostruisce il pacchetto; campi mancanti, vuoti o rotti diventano vuoti."""
        raw = data if isinstance(data, dict) else {}

        def text(key: str) -> str:
            value = raw.get(key)
            return value if isinstance(value, str) else ""

        def number(key: str) -> int:
            value = raw.get(key)
            return value if isinstance(value, int) and not isinstance(value, bool) else 0

        def money(key: str) -> float:
            value = raw.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return 0.0
            return float(value) if value > 0 else 0.0

        def texts(key: str) -> tuple[str, ...]:
            value = raw.get(key)
            if not isinstance(value, (list, tuple)):
                return ()
            return tuple(item for item in value if isinstance(item, str))

        facts = []
        items = raw.get("durable_facts")
        for item in items if isinstance(items, (list, tuple)) else ():
            if not isinstance(item, dict):
                continue
            confidence = item.get("confidence")
            expires = item.get("expires_at")
            facts.append(
                DurableFact(
                    key=str(item.get("key") or ""),
                    value=str(item.get("value") or ""),
                    source_ref=str(item.get("source_ref") or ""),
                    confidence=float(confidence) if isinstance(confidence, (int, float)) else 1.0,
                    expires_at=float(expires) if isinstance(expires, (int, float)) else None,
                )
            )
        return cls(
            mission_id=text("mission_id"),
            work_order_id=text("work_order_id"),
            objective=text("objective"),
            resume_from_sequence=number("resume_from_sequence"),
            state=text("state"),
            next_actions=texts("next_actions"),
            durable_facts=tuple(facts),
            artifact_refs=texts("artifact_refs"),
            context_refs=texts("context_refs"),
            blockers=texts("blockers"),
            compact_summary=text("compact_summary"),
            prior_token_spent=number("prior_token_spent"),
            state_hash=text("state_hash"),
            completed=texts("completed"),
            prior_spent_usd=money("prior_spent_usd"),
            model_id=text("model_id"),
            external_session_id=text("external_session_id"),
            no_progress=raw.get("no_progress") is True,
        )


class InMemoryCheckpointStore:
    """Reference store; production persistence can implement the same protocol."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], list[Checkpoint]] = {}

    def append(self, checkpoint: Checkpoint) -> Checkpoint:
        key = (checkpoint.mission_id, checkpoint.work_order_id)
        history = self._items.setdefault(key, [])
        if history and checkpoint.sequence <= history[-1].sequence:
            raise ValueError("checkpoint sequence must increase")
        saved = checkpoint if checkpoint.state_hash else checkpoint.with_hash()
        history.append(saved)
        return saved

    def latest(self, mission_id: str, work_order_id: str) -> Checkpoint | None:
        items = self._items.get((mission_id, work_order_id), [])
        return items[-1] if items else None

    def resume(self, mission_id: str, work_order_id: str) -> ResumePacket | None:
        latest = self.latest(mission_id, work_order_id)
        if latest is None:
            return None
        return ResumePacket(
            mission_id=latest.mission_id,
            work_order_id=latest.work_order_id,
            objective=latest.objective,
            resume_from_sequence=latest.sequence,
            state=latest.state,
            next_actions=latest.next_actions,
            durable_facts=tuple(f for f in latest.durable_facts if f.valid()),
            artifact_refs=latest.artifact_refs,
            context_refs=latest.context_refs,
            blockers=latest.blockers,
            compact_summary=latest.summary[:1200],
            prior_token_spent=latest.token_spent,
            state_hash=latest.state_hash,
            completed=latest.completed,
            prior_spent_usd=latest.spent_usd,
            model_id=latest.model_id,
            external_session_id=latest.external_session_id,
        )

    def history(self, mission_id: str, work_order_id: str) -> tuple[Checkpoint, ...]:
        return tuple(self._items.get((mission_id, work_order_id), ()))


class LongRunningRuntime:
    """Builds bounded resume checkpoints and prevents transcript accumulation."""

    def __init__(
        self,
        store: InMemoryCheckpointStore | None = None,
        *,
        checkpoint_every_steps: int = 5,
        checkpoint_summary_chars: int = 1200,
        ledger: Any = None,
        max_unchanged: int = 2,
    ) -> None:
        if checkpoint_every_steps < 1:
            raise ValueError("checkpoint_every_steps must be positive")
        self.store = store or InMemoryCheckpointStore()
        # S20: il registro costi firmato (`ledger.Ledger`), letto a ogni checkpoint.
        self.ledger = ledger
        self.max_unchanged = max_unchanged
        self.checkpoint_every_steps = checkpoint_every_steps
        self.checkpoint_summary_chars = checkpoint_summary_chars

    def should_checkpoint(self, step: int, kind: CheckpointKind | None = None) -> bool:
        return (step > 0 and step % self.checkpoint_every_steps == 0) or kind in {
            CheckpointKind.HANDOFF,
            CheckpointKind.BLOCKED,
            CheckpointKind.REVIEW,
            CheckpointKind.COMPLETE,
        }

    def save(
        self,
        *,
        mission_id: str,
        work_order_id: str,
        sequence: int,
        kind: CheckpointKind,
        objective: str,
        state: str,
        completed: tuple[str, ...] = (),
        next_actions: tuple[str, ...] = (),
        durable_facts: tuple[DurableFact, ...] = (),
        artifact_refs: tuple[str, ...] = (),
        context_refs: tuple[str, ...] = (),
        blockers: tuple[str, ...] = (),
        summary: str = "",
        token_spent: int = 0,
        model_id: str = "",
        external_session_id: str = "",
    ) -> Checkpoint:
        checkpoint = Checkpoint(
            mission_id=mission_id,
            work_order_id=work_order_id,
            sequence=sequence,
            kind=kind,
            objective=objective,
            state=state,
            completed=completed,
            next_actions=next_actions,
            durable_facts=durable_facts,
            artifact_refs=artifact_refs,
            context_refs=context_refs,
            blockers=blockers,
            summary=summary[: self.checkpoint_summary_chars],
            token_spent=token_spent,
            spent_usd=self.spent_on(work_order_id),
            model_id=model_id,
            external_session_id=external_session_id
            if _SESSION_ID.fullmatch(external_session_id or "")
            else "",
        )
        guard = self._guard(self.store.latest(mission_id, work_order_id))
        guard.observe(checkpoint.progress_state())
        snapshot = guard.snapshot()
        checkpoint = replace(
            checkpoint,
            progress_digest=str(snapshot["digest"]),
            progress_streak=int(snapshot["streak"]),
        )
        return self.store.append(checkpoint)

    def _guard(self, checkpoint: Checkpoint | None) -> NoProgressGuard:
        """The guard as saved with a checkpoint; none saved starts from zero."""
        if checkpoint is None or not checkpoint.progress_digest:
            return NoProgressGuard(max_unchanged=self.max_unchanged)
        return NoProgressGuard.restore(
            {"digest": checkpoint.progress_digest, "streak": checkpoint.progress_streak},
            max_unchanged=self.max_unchanged,
        )

    def spent_on(self, work_order_id: str) -> float:
        """La spesa dell'incarico letta dal registro costi; senza registro, zero."""
        read = getattr(self.ledger, "spent_on_task", None)
        if not work_order_id or not callable(read):
            return 0.0
        try:
            return max(0.0, float(read(work_order_id) or 0.0))
        except (OSError, ValueError, TypeError):
            # An unreadable ledger never blocks the checkpoint; the spend shows as zero.
            return 0.0

    def progress(self, mission_id: str, work_order_id: str) -> ProgressDecision:
        """Lucidita' (spec §8): stop dopo `max_unchanged` passi senza lavoro nuovo.

        Vale l'istantanea della guardia salvata con l'ultimo checkpoint; i checkpoint di
        prima di S20, senza istantanea, si rileggono dalla storia.
        """
        latest = self.store.latest(mission_id, work_order_id)
        if latest is not None and latest.progress_digest:
            streak = latest.progress_streak
            stop = streak >= self.max_unchanged
            reason = (
                "no measurable state progress; stop to prevent wasteful looping"
                if stop
                else "progress budget remains"
            )
            return ProgressDecision(stop, streak, latest.progress_digest, reason)
        guard = NoProgressGuard(max_unchanged=self.max_unchanged)
        decision = ProgressDecision(False, 0, "", "progress budget remains")
        for checkpoint in self.store.history(mission_id, work_order_id):
            decision = guard.observe(checkpoint.progress_state())
        return decision

    def resume(self, mission_id: str, work_order_id: str) -> ResumePacket | None:
        """Il pacchetto di ripresa col giudizio di lucidita' (porta `packets` di MZ4d)."""
        packet = self.store.resume(mission_id, work_order_id)
        if packet is None:
            return None
        return replace(packet, no_progress=self.progress(mission_id, work_order_id).should_stop)

    def resume_prompt(self, mission_id: str, work_order_id: str, *, model_id: str = "") -> str:
        packet = self.resume(mission_id, work_order_id)
        if packet is None:
            return ""
        from .transition_awareness import resume_brief

        notes = []
        if packet.no_progress:
            notes.append(
                "FERMATI: nessun progresso misurabile negli ultimi passi; "
                "avvisa il capo-squadra invece di riprovare.\n"
            )
        brief = resume_brief(packet.model_id, model_id)
        if brief:
            notes.append(f"Cambio di modello: {brief}\n")
        facts = (
            "\n".join(
                f"- {fact.key}: {fact.value} [{fact.source_ref}]" for fact in packet.durable_facts
            )
            or "- none"
        )
        return (
            "RESUME PACKET — do not reconstruct the old conversation.\n"
            f"Mission: {packet.mission_id}\n"
            f"Work order: {packet.work_order_id}\n"
            f"Objective: {packet.objective}\n"
            f"State: {packet.state}\n"
            f"Checkpoint: {packet.resume_from_sequence}\n"
            f"Completed: {', '.join(packet.completed) or 'none'}\n"
            f"Next actions: {', '.join(packet.next_actions) or 'none'}\n"
            f"Durable facts:\n{facts}\n"
            f"Artifacts: {', '.join(packet.artifact_refs) or 'none'}\n"
            f"Context refs: {', '.join(packet.context_refs) or 'none'}\n"
            f"Blockers: {', '.join(packet.blockers) or 'none'}\n"
            f"Summary: {packet.compact_summary}\n"
            f"Prior token spend: {packet.prior_token_spent}\n"
            f"Spesa gia' registrata (USD): {packet.prior_spent_usd:.6g}; "
            "non rifare i passi completati, sono gia' pagati.\n"
            + "".join(notes)
            + "Use referenced artifacts/context only when needed."
        )

    def resume_agent(
        self, mission_id: str, work_order_id: str, agent: dict, *, log_path: str | Path = ""
    ) -> dict:
        """The agent ready for the S16b driver, resuming this order's own session.

        The id comes from the order's checkpoint; the Claude Code log only confirms it.
        """
        packet = self.resume(mission_id, work_order_id)
        return agent_with_resume(agent, claude_resume_id(packet, log_path))

    @staticmethod
    def dedupe_facts(facts: tuple[DurableFact, ...]) -> tuple[DurableFact, ...]:
        latest: dict[str, DurableFact] = {}
        for fact in facts:
            if fact.valid():
                latest[fact.key] = fact
        return tuple(latest.values())


def claude_resume_id(packet: ResumePacket | None, log_path: str | Path = "") -> str:
    """L'id di sessione di Claude Code da passare a `--resume` per quell'incarico.

    L'id viene dal pacchetto di ripresa (`external_session_id` del checkpoint), mai
    dall'ultima sessione del registro, che puo' essere di un altro compito. Se c'e' il
    registro JSONL (`session_log_reader`, solo metadati) l'id deve comparirvi: un id
    assente, fuori forma o un registro illeggibile danno una stringa vuota, e la
    ripresa riparte dal pacchetto.
    """
    session_id = str(getattr(packet, "external_session_id", "") or "")
    if not _SESSION_ID.fullmatch(session_id):
        return ""
    if not str(log_path or "").strip():
        return session_id
    from .session_log_reader import read_session_metadata

    offset = 0
    try:
        for _ in range(100_000):
            events, after = read_session_metadata(log_path, offset=offset, max_events=200)
            if any(str(event.get("session_id") or "") == session_id for event in events):
                return session_id
            if after == offset:
                break
            offset = after
    except (OSError, ValueError):
        return ""
    return ""


def agent_with_resume(agent: dict, session_id: str) -> dict:
    """Copia dell'agente con `params.external.resume`: l'opzione letta dal driver (S16b).

    Il driver non cambia; un id vuoto o fuori forma lascia l'agente com'era.
    """
    result = copy.deepcopy(agent) if isinstance(agent, dict) else {}
    value = str(session_id or "").strip()
    if not _SESSION_ID.fullmatch(value):
        return result
    found = result.get("params")
    params: dict[str, Any] = found if isinstance(found, dict) else {}
    found = params.get("external")
    external: dict[str, Any] = found if isinstance(found, dict) else {}
    result["params"] = {**params, "external": {**external, "resume": value}}
    return result


__all__ = [
    "Checkpoint",
    "CheckpointKind",
    "DurableFact",
    "InMemoryCheckpointStore",
    "LongRunningRuntime",
    "ResumePacket",
    "agent_with_resume",
    "claude_resume_id",
]
