"""Fail-safe no-progress detection for governed agent loops.

The detector is intentionally model-agnostic. It compares canonical state
snapshots supplied by the caller and stops only after repeated unchanged
states. A caller can also report explicit progress, which resets the streak.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProgressDecision:
    should_stop: bool
    unchanged_streak: int
    state_digest: str
    reason: str


def state_digest(value: Any) -> str:
    try:
        payload = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        )
    except (TypeError, ValueError):
        payload = repr(value)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class NoProgressGuard:
    def __init__(self, *, max_unchanged: int = 2) -> None:
        if max_unchanged < 1:
            raise ValueError("max_unchanged must be positive")
        self.max_unchanged = max_unchanged
        self._last_digest: str | None = None
        self._unchanged_streak = 0

    def observe(self, state: Any, *, progress: bool = False) -> ProgressDecision:
        digest = state_digest(state)
        if progress:
            self._unchanged_streak = 0
        elif self._last_digest == digest:
            self._unchanged_streak += 1
        else:
            self._unchanged_streak = 0

        self._last_digest = digest
        stop = self._unchanged_streak >= self.max_unchanged
        reason = (
            "no measurable state progress; stop to prevent wasteful looping"
            if stop
            else "progress budget remains"
        )
        return ProgressDecision(stop, self._unchanged_streak, digest, reason)

    def reset(self) -> None:
        self._last_digest = None
        self._unchanged_streak = 0
