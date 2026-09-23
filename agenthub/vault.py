"""L'Event Vault: append-only, hash chain, idempotente, tamper-evident (Task D2).

Ogni evento entra una sola volta (idempotenza per i retry) e la catena di hash
rileva manomissioni. In modalità degradata il vault continua a registrare.
"""

from __future__ import annotations

import hashlib
import json


def _hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


class EventVault:
    def __init__(self) -> None:
        self._events: list[dict] = []
        self._seen: set[str] = set()
        self._chain: list[str] = []

    def append(self, event: dict) -> str:
        """Append atomica; un id già visto è idempotente (non duplica)."""
        event_id = str(event.get("event_id") or event.get("id") or "")
        if event_id and event_id in self._seen:
            return event_id
        if event_id:
            self._seen.add(event_id)
        self._events.append(event)
        prev = self._chain[-1] if self._chain else ""
        self._chain.append(_hash({"prev": prev, "event": event}))
        return event_id

    def verify(self) -> bool:
        """Ricostruisce la catena e la confronta: rileva manomissioni."""
        prev = ""
        recomputed = []
        for event in self._events:
            prev = _hash({"prev": prev, "event": event})
            recomputed.append(prev)
        return recomputed == self._chain

    def events(self) -> list[dict]:
        return list(self._events)

    def size(self) -> int:
        return len(self._events)
