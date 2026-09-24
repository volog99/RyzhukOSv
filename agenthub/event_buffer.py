"""Backpressure, dead-letter e ripresa idempotente della coda eventi.

Quando la coda supera la capacità, il produttore viene rallentato (backpressure);
gli eventi invalidi finiscono in dead-letter senza fermare l'applicazione. Un
evento con lo stesso id ritentato non duplica (ripresa idempotente).
"""

from __future__ import annotations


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
