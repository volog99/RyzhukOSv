"""Il piano di lavoro durevole: macchina a stati, checkpoint, retry e compensazioni.

L'Incremento 2 della specifica (§5.3) chiede macchine a stati durevoli, code con
priorita', checkpoint, retry, compensazioni, timeout e recupero. La sezione 8
stabilisce che le transizioni sono validate dal workflow engine: modelli e tool
non impostano direttamente uno stato finale, propongono un evento e il motore
verifica policy ed evidenze prima di applicare la transizione. La sezione 14
aggiunge idempotency key, retry con backoff e jitter solo per errori transienti,
dead-letter queue, compensazione esplicita, deduplicazione, optimistic
concurrency e ripresa da crash verificata.

Temporal resta un adapter cloud opzionale: qui c'e' soltanto un motore locale
con stato autorevole in SQLite, senza framework di workflow, broker o ORM.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Callable, TypeVar

from agenthub.contracts.common import ContractValidationError
from agenthub.contracts.work_order import WorkOrderStatus

# ---------------------------------------------------------------- errori


class WorkflowError(Exception):
    """Errore del motore di workflow: transizione o esecuzione non valida."""


class TransientError(WorkflowError):
    """Un errore temporaneo: si puo' ritentare con backoff e jitter."""


class PermanentError(WorkflowError):
    """Un errore definitivo: nessun retry automatico."""


class AuthenticationError(PermanentError):
    """Autenticazione fallita: mai ritentata in automatico."""


class PolicyError(PermanentError):
    """Una policy vieta l'azione: mai ritentata in automatico."""


class ValidationError(PermanentError):
    """Input o evidenza non valida: mai ritentata in automatico."""


def is_transient(error: BaseException) -> bool:
    """Solo gli errori esplicitamente transitori si ritentano."""
    return isinstance(error, TransientError) and not isinstance(error, PermanentError)


# ------------------------------------------------------- macchina a stati

NORMATIVE_ORDER: tuple[str, ...] = tuple(status.value for status in WorkOrderStatus)[:16]

TERMINAL_STATUSES: frozenset[str] = frozenset(
    {
        WorkOrderStatus.CLOSED.value,
        WorkOrderStatus.REJECTED.value,
        WorkOrderStatus.CANCELLED.value,
        WorkOrderStatus.FAILED.value,
        WorkOrderStatus.QUARANTINED.value,
    }
)

# Da ogni stato, gli stati raggiungibili. Il percorso normativo (§8) avanza di
# uno stato alla volta; gli stati alternativi entrano e rientrano solo dai punti
# previsti. Gli stati terminali non hanno uscite.
TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"clarified", "waiting_input", "rejected", "cancelled", "quarantined"}),
    "clarified": frozenset({"scoped", "waiting_input", "rejected", "cancelled", "quarantined"}),
    "scoped": frozenset({"risk_assessed", "waiting_input", "rejected", "cancelled", "quarantined"}),
    "risk_assessed": frozenset({"planned", "rejected", "cancelled", "quarantined"}),
    "planned": frozenset(
        {"approved", "waiting_dependency", "rejected", "cancelled", "quarantined"}
    ),
    "approved": frozenset({"queued", "cancelled", "quarantined"}),
    "queued": frozenset({"running", "cancelled", "quarantined"}),
    "running": frozenset(
        {"self_checked", "retry_scheduled", "compensating", "failed", "cancelled", "quarantined"}
    ),
    "self_checked": frozenset({"independent_review", "failed", "cancelled", "quarantined"}),
    "independent_review": frozenset({"integration_review", "failed", "cancelled", "quarantined"}),
    "integration_review": frozenset({"release_candidate", "failed", "cancelled", "quarantined"}),
    "release_candidate": frozenset(
        {"human_approval", "rolled_back", "rejected", "cancelled", "quarantined"}
    ),
    "human_approval": frozenset({"released", "rejected", "cancelled", "quarantined"}),
    "released": frozenset({"verified", "rolled_back", "quarantined"}),
    "verified": frozenset({"closed", "rolled_back", "quarantined"}),
    "closed": frozenset(),
    "waiting_input": frozenset({"clarified", "scoped"}),
    "waiting_dependency": frozenset({"planned"}),
    "retry_scheduled": frozenset({"running", "failed"}),
    "compensating": frozenset({"rolled_back", "failed"}),
    "rolled_back": frozenset({"planned", "cancelled"}),
    "rejected": frozenset(),
    "cancelled": frozenset(),
    "failed": frozenset(),
    "quarantined": frozenset(),
}

ALL_STATUSES: frozenset[str] = frozenset(status.value for status in WorkOrderStatus)


def normalize_status(status: WorkOrderStatus | str) -> str:
    """Riduce un enum o una stringa al valore canonico dello stato."""
    value = status.value if isinstance(status, WorkOrderStatus) else str(status)
    if value not in ALL_STATUSES:
        raise ValidationError("unknown workflow status: " + value)
    return value


def is_terminal(status: WorkOrderStatus | str) -> bool:
    return normalize_status(status) in TERMINAL_STATUSES


def allowed_targets(current: WorkOrderStatus | str) -> frozenset[str]:
    return TRANSITIONS[normalize_status(current)]


def can_transition(current: WorkOrderStatus | str, target: WorkOrderStatus | str) -> bool:
    return normalize_status(target) in allowed_targets(current)


def next_normative(current: WorkOrderStatus | str) -> str | None:
    """Lo stato successivo nel percorso normativo, o None se e' finito o alternativo."""
    value = normalize_status(current)
    if value not in NORMATIVE_ORDER:
        return None
    index = NORMATIVE_ORDER.index(value)
    if index + 1 >= len(NORMATIVE_ORDER):
        return None
    return NORMATIVE_ORDER[index + 1]


# ---------------------------------------------------------------- retry


@dataclass(frozen=True)
class RetryPolicy:
    """Retry con backoff esponenziale e jitter, solo per errori transitori."""

    max_attempts: int = 3
    base_delay: float = 0.1
    max_delay: float = 5.0
    jitter: float = 0.2

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ContractValidationError("max_attempts must be at least 1")
        if self.base_delay < 0 or self.max_delay < 0 or self.jitter < 0:
            raise ContractValidationError("delays and jitter must be non-negative")

    def delay_for(self, attempt: int) -> float:
        """L'attesa per il tentativo indicato, con backoff e jitter."""
        delay = self.base_delay * (2 ** max(0, attempt - 1))
        delay = min(delay, self.max_delay)
        if self.jitter:
            delay += delay * self.jitter * random.random()
        return delay


T = TypeVar("T")


def retry(
    callable_fn: Callable[[], T],
    policy: RetryPolicy,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Esegue la funzione ritentando solo gli errori transitori.

    Un errore definitivo (autenticazione, policy, validazione o qualunque altro
    errore non marcato transitorio) non viene mai ritentato e si propaga subito.
    """
    last: BaseException | None = None
    for attempt in range(1, policy.max_attempts + 1):
        try:
            return callable_fn()
        except TransientError as error:
            last = error
            if attempt == policy.max_attempts:
                break
            sleep(policy.delay_for(attempt))
    assert last is not None
    raise last
