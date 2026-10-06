"""Conservative retry and no-progress policies for agent execution."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any


class FailureKind(str, Enum):
    """Failure classes with explicit retry safety."""

    TRANSIENT = "transient"
    RATE_LIMIT = "rate_limit"
    PROVIDER = "provider"
    VALIDATION = "validation"
    MISSING_CONTEXT = "missing_context"
    TOOL = "tool"
    CONTRADICTION = "contradiction"
    NO_PROGRESS = "no_progress"
    AUTHORIZATION = "authorization"
    UNKNOWN = "unknown"


_RETRYABLE = {
    FailureKind.TRANSIENT,
    FailureKind.RATE_LIMIT,
    FailureKind.PROVIDER,
    FailureKind.TOOL,
}


@dataclass(frozen=True)
class RetryDecision:
    """Retry disposition and its reason."""

    retry: bool
    kind: FailureKind
    reason: str


def classify_failure(
    error: BaseException | str,
    *,
    validation_failed: bool = False,
    missing_context: bool = False,
    contradiction: bool = False,
) -> FailureKind:
    """Classify a failure without calling another model."""
    if validation_failed:
        return FailureKind.VALIDATION
    if missing_context:
        return FailureKind.MISSING_CONTEXT
    if contradiction:
        return FailureKind.CONTRADICTION

    text = str(error).lower()
    if any(
        marker in text
        for marker in ("timeout", "temporar", "connection reset", "503", "502")
    ):
        return FailureKind.TRANSIENT
    if any(marker in text for marker in ("rate limit", "429", "too many requests")):
        return FailureKind.RATE_LIMIT
    if any(marker in text for marker in ("tool", "command failed", "exit code")):
        return FailureKind.TOOL
    if any(marker in text for marker in ("401", "403", "forbidden", "unauthorized")):
        return FailureKind.AUTHORIZATION
    if any(marker in text for marker in ("provider", "upstream")):
        return FailureKind.PROVIDER
    return FailureKind.UNKNOWN


def decide_retry(
    error: BaseException | str,
    *,
    attempt: int,
    max_retries: int,
    validation_failed: bool = False,
    missing_context: bool = False,
    contradiction: bool = False,
    state_changed: bool = True,
) -> RetryDecision:
    """Retry only when the failure class and state make it safe."""
    kind = classify_failure(
        error,
        validation_failed=validation_failed,
        missing_context=missing_context,
        contradiction=contradiction,
    )
    if attempt >= max_retries:
        return RetryDecision(False, kind, "retry budget exhausted")
    if kind not in _RETRYABLE:
        return RetryDecision(False, kind, "failure class is not safely retryable")
    if not state_changed:
        return RetryDecision(
            False,
            FailureKind.NO_PROGRESS,
            "retry would repeat identical state",
        )
    return RetryDecision(True, kind, f"retry allowed for {kind.value}")


def state_hash(state: Any) -> str:
    """Produce a stable hash for JSON-like agent state."""
    try:
        raw = json.dumps(
            state,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=repr,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raw = repr(state).encode("utf-8", "replace")
    return hashlib.sha256(raw).hexdigest()


class NoProgressGuard:
    """Stop a loop when the observable state repeats too often."""

    def __init__(self, *, max_repeats: int = 2) -> None:
        if max_repeats < 1:
            raise ValueError("max_repeats must be >= 1")
        self.max_repeats = max_repeats
        self._last = ""
        self._repeats = 0

    def observe(self, state: Any) -> bool:
        """Record state and return whether another iteration is allowed."""
        current = state_hash(state)
        if current == self._last:
            self._repeats += 1
        else:
            self._last = current
            self._repeats = 0
        return self._repeats < self.max_repeats

    @property
    def repeats(self) -> int:
        return self._repeats
