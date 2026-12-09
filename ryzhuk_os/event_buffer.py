"""Backpressure, dead-letter e ripresa idempotente della coda eventi.

Quando la coda supera la capacità, il produttore viene rallentato (backpressure);
gli eventi invalidi finiscono in dead-letter senza fermare l'applicazione. Un
evento con lo stesso id ritentato non duplica (ripresa idempotente).

`SquadEventGate` (S13, piano «Plancia della squadra») e' il controllo che `publish`
(`server.py`) fa sugli eventi della squadra prima di mandarli al browser: schema
`schemas/contracts/squad-event.schema.json`, un solo invio per `event_id`, e nessun
evento che contenga una chiave del vault (privacy, riga 1, parte SSE). Gli altri
eventi del flusso passano come prima.
"""

from __future__ import annotations

import functools
import hashlib
import json
import threading
from collections import deque
from collections.abc import Callable, Mapping
from pathlib import Path

import jsonschema

from .guardrails import leaked_secrets

SQUAD_EVENT_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "schemas" / "contracts" / "squad-event.schema.json"
)
# Gli stessi `kind` dell'enum dello schema (lo controlla tests/contracts/test_squad_events.py):
# scritti qui per non leggere lo schema all'import, solo al primo evento della squadra.
SQUAD_EVENT_KINDS = frozenset(
    {
        "squad.chat",
        "squad.board",
        "squad.agentMessage",
        "squad.agentStatus",
        "squad.turnCost",
        "edit.live",
        "edit.proposal",
        "gate.ask",
        "squad.checkpoint",
    }
)
_DEAD_LETTER_LIMIT = 200


def validate_event(event: dict) -> bool:
    return bool(event.get("event_id")) and bool(
        event.get("type") or event.get("kind") or event.get("text")
    )


class EventBuffer:
    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self._queue: list[dict] = []
        self._dead_letter: list[dict] = []
        self._accepted_ids: set[str] = set()

    def publish(self, event: dict) -> dict:
        """Accetta, mette in dead-letter o applica backpressure."""
        if not validate_event(event):
            self._dead_letter.append(event)
            return {"accepted": False, "dead_lettered": True}
        event_id = str(event["event_id"])
        if event_id in self._accepted_ids:
            return {"accepted": True, "event_id": event_id, "duplicate": True}
        if len(self._queue) >= self.capacity:
            return {"accepted": False, "backpressure": True}
        self._queue.append(event)
        self._accepted_ids.add(event_id)
        return {"accepted": True, "event_id": event_id}

    def drain(self) -> tuple[dict, ...]:
        out = tuple(self._queue)
        self._queue = []
        return out

    def dead_letters(self) -> tuple[dict, ...]:
        return tuple(self._dead_letter)

    def queued(self) -> int:
        return len(self._queue)


@functools.lru_cache(maxsize=1)
def _squad_validator() -> jsonschema.Draft202012Validator:
    schema = json.loads(SQUAD_EVENT_SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def _event_ref(event_id: str) -> str:
    """Un riferimento all'evento scartato che non ne ripete l'id (potrebbe contenere il dato)."""
    return hashlib.sha256(event_id.encode("utf-8")).hexdigest()[:12] if event_id else ""


def squad_event_problems(event: dict) -> list[str]:
    """Le regole dello schema violate, in italiano e senza i valori dell'evento.

    I valori restano fuori dal testo: un evento scartato potrebbe contenere proprio
    il dato che non doveva uscire.
    """
    problems = []
    for error in sorted(
        _squad_validator().iter_errors(event), key=lambda e: [str(part) for part in e.path]
    ):
        where = ".".join(str(part) for part in error.path) or "evento"
        problems.append(f"«{where}» non rispetta la regola «{error.validator}» dello schema")
    return problems


class SquadEventGate:
    """Decide se un evento della squadra puo' partire verso il browser.

    `secrets` restituisce le chiavi del vault (nome -> valore), lette da chi le
    custodisce (`Store.credential_secrets`); il controllo non le conserva.
    """

    def __init__(self, secrets: Callable[[], Mapping[str, str]] = dict, memory: int = 1024) -> None:
        if memory <= 0:
            raise ValueError("memory must be positive")
        self._secrets = secrets
        self._lock = threading.Lock()
        self._seen: deque[str] = deque()
        self._seen_set: set[str] = set()
        self._memory = memory
        self._dead: deque[dict] = deque(maxlen=_DEAD_LETTER_LIMIT)

    def check(self, event: dict) -> dict:
        kind = event.get("kind") if isinstance(event, dict) else None
        if not isinstance(kind, str) or kind not in SQUAD_EVENT_KINDS:
            return {"accepted": True, "squad": False}
        event_id = str(event.get("event_id") or "")
        problems = squad_event_problems(event)
        if not problems:
            with self._lock:
                if event_id in self._seen_set:
                    return {"accepted": True, "squad": True, "duplicate": True}
            problems = self._secret_problems(event)
        if problems:
            with self._lock:
                self._dead.append(
                    {"event_ref": _event_ref(event_id), "kind": kind, "problems": problems}
                )
            return {"accepted": False, "squad": True, "problems": problems}
        with self._lock:
            if event_id in self._seen_set:
                return {"accepted": True, "squad": True, "duplicate": True}
            self._seen.append(event_id)
            self._seen_set.add(event_id)
            while len(self._seen) > self._memory:
                self._seen_set.discard(self._seen.popleft())
        return {"accepted": True, "squad": True}

    def _secret_problems(self, event: dict) -> list[str]:
        try:
            secrets = self._secrets()
        except Exception:
            return ["non e' stato possibile controllare le chiavi del vault: evento trattenuto"]
        if leaked_secrets(event, secrets):
            return ["l'evento contiene una chiave del vault: trattenuto"]
        return []

    def dead_letters(self) -> tuple[dict, ...]:
        with self._lock:
            return tuple(self._dead)
