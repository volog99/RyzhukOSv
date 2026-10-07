"""L'Event Vault: append-only, hash chain, idempotente, tamper-evident (Task D2).

Ogni evento entra una sola volta (idempotenza per i retry) e la catena di hash
rileva manomissioni. Con una chiave, il vault persiste su disco cifrato
(fernet) e fa fsync prima di confermare l'append (acknowledgement durable).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

__authoritative_service__ = "secrets"

try:
    from cryptography.fernet import Fernet, InvalidToken
except ImportError:  # pragma: no cover - opzionale
    Fernet = None  # type: ignore
    InvalidToken = Exception  # type: ignore


def _hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


class EventVault:
    def __init__(
        self, path: str | Path | None = None, key: bytes | None = None
    ) -> None:
        self._events: list[dict] = []
        self._seen: set[str] = set()
        self._chain: list[str] = []
        self._path = Path(path) if path else None
        self._fernet = None
        if key:
            if Fernet is None:
                raise RuntimeError("cryptography non installato")
            self._fernet = Fernet(key)

    @staticmethod
    def generate_key() -> bytes:
        if Fernet is None:
            raise RuntimeError("cryptography non installato")
        return Fernet.generate_key()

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
        if self._path is not None:
            self._flush()
        return event_id

    def _flush(self) -> None:
        assert self._path is not None
        payload = json.dumps(
            {"events": self._events, "chain": self._chain}, default=str
        )
        if self._fernet is not None:
            payload = self._fernet.encrypt(payload.encode("utf-8")).decode("utf-8")
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        with tmp.open("r+b") as handle:
            os.fsync(handle.fileno())
        os.replace(tmp, self._path)

    @classmethod
    def load(cls, path: str | Path, key: bytes | None = None) -> "EventVault":
        vault = cls(path=path, key=key)
        p = Path(path)
        if not p.exists():
            return vault
        raw = p.read_text(encoding="utf-8")
        if key:
            if Fernet is None:
                raise RuntimeError("cryptography non installato")
            try:
                raw = Fernet(key).decrypt(raw.encode("utf-8")).decode("utf-8")
            except InvalidToken as exc:
                raise ValueError("cifratura corrotta o chiave errata") from exc
        data = json.loads(raw)
        vault._events = data["events"]
        vault._seen = {
            str(e.get("event_id") or e.get("id") or "") for e in vault._events
        }
        vault._chain = data["chain"]
        return vault

    def verify(self) -> bool:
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
