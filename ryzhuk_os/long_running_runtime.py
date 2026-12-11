"""Persistent long-running execution state for agent missions.

The runtime stores compact checkpoints rather than conversation transcripts.
A worker can stop, restart, change model/provider, or resume hours later while
retaining the mission contract, durable facts, artifacts, completed work and
the next action.

The state object is intentionally JSON-serializable so it can later be backed by
SQLite/Postgres/object storage without changing the orchestration API.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field, replace
from enum import Enum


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

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise ValueError("checkpoint sequence must be non-negative")
        if self.token_spent < 0:
            raise ValueError("token_spent cannot be negative")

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
    ) -> None:
        if checkpoint_every_steps < 1:
            raise ValueError("checkpoint_every_steps must be positive")
        self.store = store or InMemoryCheckpointStore()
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
        )
        return self.store.append(checkpoint)

    def resume_prompt(self, mission_id: str, work_order_id: str) -> str:
        packet = self.store.resume(mission_id, work_order_id)
        if packet is None:
            return ""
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
            "Use referenced artifacts/context only when needed."
        )

    @staticmethod
    def dedupe_facts(facts: tuple[DurableFact, ...]) -> tuple[DurableFact, ...]:
        latest: dict[str, DurableFact] = {}
        for fact in facts:
            if fact.valid():
                latest[fact.key] = fact
        return tuple(latest.values())


__all__ = [
    "Checkpoint",
    "CheckpointKind",
    "DurableFact",
    "InMemoryCheckpointStore",
    "LongRunningRuntime",
    "ResumePacket",
]
