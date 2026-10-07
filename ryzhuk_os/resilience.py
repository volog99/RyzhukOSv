"""Resilienza: circuit breaker per provider e tool.

La sezione 14 della specifica richiede un circuit breaker per provider e tool
per interrompere le cascate di errore (rischio "Cascading failure"). Un breaker
chiuso lascia passare; dopo troppi fallimenti consecutivi si apre e rifiuta
subito; dopo un tempo di riposo si riapre a meta' (half-open) lasciando passare
un solo tentativo di prova: se riesce torna chiuso, altrimenti si riapre.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, TypeVar

T = TypeVar("T")


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(RuntimeError):
    """Il breaker e' aperto: la richiesta viene rifiutata senza chiamare il target."""


@dataclass
class CircuitBreaker:
    key: str
    failure_threshold: int = 5
    recovery_timeout: float = 30.0
    state: CircuitState = CircuitState.CLOSED
    failures: int = 0
    opened_at: float = 0.0
    clock: Callable[[], float] = time.monotonic

    def __post_init__(self) -> None:
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if self.recovery_timeout < 0:
            raise ValueError("recovery_timeout must be non-negative")

    def allow(self) -> bool:
        if self.state is CircuitState.CLOSED:
            return True
        if self.state is CircuitState.HALF_OPEN:
            return True
        if self.clock() - self.opened_at >= self.recovery_timeout:
            self.state = CircuitState.HALF_OPEN
            return True
        return False

    def record_success(self) -> None:
        self.failures = 0
        self.state = CircuitState.CLOSED

    def record_failure(self) -> None:
        self.failures += 1
        if (
            self.state is CircuitState.HALF_OPEN
            or self.failures >= self.failure_threshold
        ):
            self.state = CircuitState.OPEN
            self.opened_at = self.clock()

    def call(self, fn: Callable[[], T]) -> T:
        if not self.allow():
            raise CircuitOpenError(self.key)
        try:
            result = fn()
        except Exception:
            self.record_failure()
            raise
        self.record_success()
        return result


class CircuitRegistry:
    """Un breaker per chiave (provider o tool), condiviso e resettabile."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        failure_threshold: int = 5,
        recovery_timeout: float = 30.0,
    ) -> None:
        self._clock = clock
        self._failure_threshold = failure_threshold
        self._recovery_timeout = recovery_timeout
        self._breakers: dict[str, CircuitBreaker] = {}

    @property
    def recovery_timeout(self) -> float:
        return self._recovery_timeout

    def breaker(self, key: str) -> CircuitBreaker:
        if key not in self._breakers:
            self._breakers[key] = CircuitBreaker(
                key=key,
                failure_threshold=self._failure_threshold,
                recovery_timeout=self._recovery_timeout,
                clock=self._clock,
            )
        return self._breakers[key]

    def is_open(self, key: str) -> bool:
        return self.breaker(key).state is CircuitState.OPEN

    def reset(self, key: str) -> None:
        self._breakers.pop(key, None)

    def call(self, key: str, fn: Callable[[], T]) -> T:
        return self.breaker(key).call(fn)

    def snapshot(self, key: str) -> dict:
        """Lo stato salvabile di un breaker.

        ``secondsLeft`` e' il tempo che manca alla mezz'apertura: e' relativo di
        proposito, perche' un istante di ``monotonic`` non vale dopo un riavvio.
        """
        breaker = self.breaker(key)
        left = 0.0
        if breaker.state is CircuitState.OPEN:
            left = max(
                0.0, self._recovery_timeout - (self._clock() - breaker.opened_at)
            )
        return {
            "state": breaker.state.value,
            "failures": breaker.failures,
            "secondsLeft": round(left, 3),
        }

    def restore(
        self, key: str, state: str, failures: int, seconds_left: float
    ) -> CircuitBreaker:
        """Rimette un breaker salvato, ancorando il tempo che resta a adesso."""
        breaker = self.breaker(key)
        breaker.failures = max(0, int(failures))
        try:
            breaker.state = CircuitState(str(state))
        except ValueError:
            breaker.state = CircuitState.CLOSED
        if breaker.state is CircuitState.OPEN:
            remaining = min(max(0.0, float(seconds_left)), self._recovery_timeout)
            breaker.opened_at = self._clock() - (self._recovery_timeout - remaining)
        else:
            breaker.opened_at = 0.0
        return breaker
