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

import json
import random
import sqlite3
import time
import uuid
import weakref
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any, Callable, TypeVar

from ryzhuk_os.blocco_avvio import BloccoAvvio, cartella_per
from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import (
    ContractConflict,
    ContractValidationError,
    canonical_json,
    utc_now,
)
from ryzhuk_os.contracts.events import EventEnvelope
from ryzhuk_os.contracts.project import (
    GATE_FOR_TARGET,
    ApprovalGate,
    ProjectPhaseState,
    check_phase_step,
    phase_for,
)
from ryzhuk_os.contracts.work_order import (
    WorkOrder,
    WorkOrderStatus,
    uscita_waiting_input_ammessa,
)
from ryzhuk_os.contracts.workflow import (
    CompensationRecord,
    CompensationState,
    WorkflowCheckpoint,
    WorkflowTransition,
)
from ryzhuk_os.guardrails import redact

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
    "risk_assessed": frozenset(
        {"planned", "waiting_input", "rejected", "cancelled", "quarantined"}
    ),
    "planned": frozenset(
        {"approved", "waiting_dependency", "waiting_input", "rejected", "cancelled", "quarantined"}
    ),
    "approved": frozenset({"queued", "cancelled", "quarantined"}),
    "queued": frozenset({"running", "cancelled", "quarantined"}),
    "running": frozenset(
        {
            "self_checked",
            "waiting_input",
            "retry_scheduled",
            "compensating",
            "failed",
            "cancelled",
            "quarantined",
        }
    ),
    "self_checked": frozenset({"independent_review", "failed", "cancelled", "quarantined"}),
    # `running`: la revisione trova difetti e il lavoro si rifa' (al massimo
    # GIRI_REVISIONE_MAX giri, poi decide il capo).
    "independent_review": frozenset(
        {"integration_review", "running", "waiting_input", "failed", "cancelled", "quarantined"}
    ),
    "integration_review": frozenset({"release_candidate", "failed", "cancelled", "quarantined"}),
    "release_candidate": frozenset(
        {"human_approval", "rolled_back", "rejected", "cancelled", "quarantined"}
    ),
    "human_approval": frozenset({"released", "rejected", "cancelled", "quarantined"}),
    "released": frozenset({"verified", "rolled_back", "quarantined"}),
    "verified": frozenset({"closed", "rolled_back", "quarantined"}),
    "closed": frozenset(),
    # Una uscita per ogni stato di entrata (spec 2.1): la guardia
    # `uscita_waiting_input_ammessa` lascia passare solo `return_to` o `cancelled`.
    "waiting_input": frozenset(
        {
            "draft",
            "clarified",
            "scoped",
            "risk_assessed",
            "planned",
            "running",
            "independent_review",
            "cancelled",
        }
    ),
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

# Riavvolgimenti ammessi (spec 2.1): da ogni stato della catena fino a
# `release_candidate` si torna solo a una delle fasi di progetto gia' passate
# (`scoped`: spec rifiutata, `risk_assessed`: piano rifiutato, `planned`:
# cambio di decisione). Da `human_approval` in poi non si riavvolge.
_FASI_RIAVVOLGIBILI: tuple[str, ...] = ("scoped", "risk_assessed", "planned")
_CATENA_RIAVVOLGIBILE: tuple[str, ...] = NORMATIVE_ORDER[
    NORMATIVE_ORDER.index("risk_assessed") : NORMATIVE_ORDER.index("human_approval")
]
RIAVVOLGIMENTI: dict[str, frozenset[str]] = {
    stato: frozenset(
        fase
        for fase in _FASI_RIAVVOLGIBILI
        if NORMATIVE_ORDER.index(fase) < NORMATIVE_ORDER.index(stato)
    )
    for stato in _CATENA_RIAVVOLGIBILE
}
# Oltre `planned` il lavoro e' partito: riavvolgere e' un cambio di decisione.
_LAVORO_AVVIATO: frozenset[str] = frozenset(NORMATIVE_ORDER[NORMATIVE_ORDER.index("planned") + 1 :])
# Tetto predefinito dei giri `independent_review -> running`; coincide con la
# soglia `motore.giri_revisione_max` di `schemas/motore/soglie.default.json`.
GIRI_REVISIONE_MAX = 2
# Marcatori nelle evidenze delle transizioni di riavvolgimento.
WAITING_INPUT = WorkOrderStatus.WAITING_INPUT.value
MARCA_RIAVVOLGIMENTO = "rewound"
OK_CAPO_RICHIESTO = "ok-capo-richiesto"
OK_CAPO = "ok-capo"
# Esito di una missione nata in `draft` (chiusa o fallita senza passare dalla
# catena): passa solo da `WorkflowEngine.esito_missione`, `apply` lo rifiuta e
# `replay` lo ammette solo da `draft`.
MARCA_ESITO_MISSIONE = "esito-missione"
ESITI_MISSIONE: frozenset[str] = frozenset({"closed", "failed"})
# Missione messa in attesa prima di MZ0b: `waiting_input` senza `return_to`. Il
# ritorno a `draft` porta questo marcatore; `apply` lo ammette solo per un ordine
# di missione (`inputs.missionId`) senza provenienza, `replay` solo da
# `waiting_input` senza provenienza verso `draft`.
MARCA_PROVENIENZA_MISSIONE = "provenienza-missione"


def ordine_di_missione(order: WorkOrder) -> bool:
    """Vero per i WorkOrder nati da una missione (`inputs.missionId`)."""
    inputs = order.inputs if isinstance(order.inputs, dict) else {}
    return bool(str(inputs.get("missionId") or "").strip())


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


# ------------------------------------------------------- store durevole

WORKFLOW_SCHEMA = """
CREATE TABLE IF NOT EXISTS workflow_checkpoints (
    id TEXT PRIMARY KEY,
    work_order_id TEXT NOT NULL,
    status TEXT NOT NULL,
    position INTEGER NOT NULL,
    payload TEXT NOT NULL,
    revision INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_checkpoints_order_position
    ON workflow_checkpoints (work_order_id, position);
CREATE TABLE IF NOT EXISTS workflow_transitions (
    id TEXT PRIMARY KEY,
    work_order_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    target_status TEXT NOT NULL,
    evidence TEXT NOT NULL,
    reason TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_transitions_order
    ON workflow_transitions (work_order_id, created_at);
CREATE TABLE IF NOT EXISTS compensation_records (
    id TEXT PRIMARY KEY,
    work_order_id TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    undo_action TEXT NOT NULL,
    state TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    revision INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_compensations_order
    ON compensation_records (work_order_id, created_at);
CREATE TABLE IF NOT EXISTS workflow_queue (
    id TEXT PRIMARY KEY,
    work_order_id TEXT NOT NULL,
    priority INTEGER NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_queue_status
    ON workflow_queue (status, priority, created_at);
CREATE TABLE IF NOT EXISTS workflow_claims (
    item_id TEXT PRIMARY KEY,
    avvio TEXT NOT NULL DEFAULT '',
    claimed_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS dead_letter (
    id TEXT PRIMARY KEY,
    work_order_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS domain_events (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    subject TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_domain_events_correlation
    ON domain_events (correlation_id, occurred_at);
CREATE TABLE IF NOT EXISTS workflow_invalidations (
    id TEXT PRIMARY KEY,
    work_order_id TEXT NOT NULL,
    checkpoint_id TEXT NOT NULL,
    transition_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invalidations_order
    ON workflow_invalidations (work_order_id);
"""


@dataclass(frozen=True)
class QueueItem:
    """Un elemento nella coda durevole, con priorita' e heartbeat."""

    id: str
    work_order_id: str
    priority: int
    payload: dict
    status: str
    heartbeat_at: str
    created_at: str


class WorkflowStore:
    """Lo stato durevole del motore: checkpoint, transizioni, code e compensazioni.

    Usa la stessa connessione SQLite e lo stesso lock dello Store principale, per
    cui lo stato e' autorevole e sopravvive a un crash del processo.
    """

    def __init__(self, db: sqlite3.Connection, lock: Any) -> None:
        self._db = db
        self._lock = lock
        with self._lock:
            self._db.executescript(WORKFLOW_SCHEMA)
            base = ""
            for riga in self._db.execute("PRAGMA database_list").fetchall():
                if riga[1] == "main":
                    base = str(riga[2] or "")
        # MZ4d: chi prende una voce scrive il proprio id di avvio in `workflow_claims` e
        # tiene un blocco del sistema operativo finche' l'archivio e' aperto (`blocco_avvio`).
        self._avvio = BloccoAvvio(cartella_per(base))
        weakref.finalize(self, self._avvio.chiudi)

    def close(self) -> None:
        """Libera il blocco dell'avvio; la connessione resta di chi l'ha aperta."""
        self._avvio.chiudi()

    # -- checkpoint -----------------------------------------------------

    @contextmanager
    def atomic_step(self, repository: Any = None):
        """One commit for the order, audit event and checkpoint."""
        if repository is not None:
            self.require_shared_storage(repository)
            with repository.transaction():
                yield
            return
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise

    def require_shared_storage(self, repository: Any) -> None:
        if not repository.shares_storage(self._db, self._lock):
            raise ValueError("workflow and contracts must use the same SQLite connection and lock")

    def next_position(self, work_order_id: str) -> int:
        row = self._db.execute(
            "SELECT MAX(position) AS m FROM workflow_checkpoints WHERE work_order_id=?",
            (work_order_id,),
        ).fetchone()
        return int(row["m"] or 0) + 1

    def _insert_checkpoint(self, checkpoint: WorkflowCheckpoint) -> None:
        self._db.execute(
            "INSERT INTO workflow_checkpoints"
            " (id, work_order_id, status, position, payload, revision, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                checkpoint.id,
                checkpoint.work_order_id,
                checkpoint.status,
                checkpoint.position,
                canonical_json(checkpoint.to_dict()),
                checkpoint.revision,
                checkpoint.created_at,
            ),
        )

    def checkpoint(self, checkpoint: WorkflowCheckpoint) -> WorkflowCheckpoint:
        with self._lock:
            try:
                self._insert_checkpoint(checkpoint)
                self._db.commit()
            except sqlite3.IntegrityError as error:
                self._db.rollback()
                raise ContractConflict(
                    "concurrent checkpoint for " + checkpoint.work_order_id
                ) from error
        return checkpoint

    def _latest_work_execution(self, work_order_id: str) -> sqlite3.Row | None:
        # Un'esecuzione vale solo per il giro di lavoro in corso: non se un
        # riavvolgimento l'ha invalidata, non se precede l'ultimo `running`
        # (giro di revisione o ripartenza dopo un riavvolgimento).
        valid = (
            " work_order_id = ? AND id NOT IN"
            " (SELECT checkpoint_id FROM workflow_invalidations WHERE work_order_id = ?)"
        )
        return self._db.execute(
            "SELECT id, status, position, created_at, payload FROM workflow_checkpoints"
            " WHERE" + valid + " AND status IN ("
            "'execution_running','execution_succeeded','execution_finished',"
            "'execution_failed','dead_letter','execution_returned')"
            " AND position > COALESCE((SELECT MAX(position) FROM workflow_checkpoints"
            " WHERE" + valid + " AND status = 'running'), 0)"
            " ORDER BY position DESC LIMIT 1",
            (work_order_id, work_order_id, work_order_id, work_order_id),
        ).fetchone()

    def work_execution_status(self, work_order_id: str) -> dict[str, Any] | None:
        """Return operational metadata only, never the saved execution payload."""
        with self._lock:
            row = self._latest_work_execution(work_order_id)
        if row is None:
            return None
        return {
            "status": row["status"],
            "position": row["position"],
            "recordedAt": row["created_at"],
        }

    def begin_work_execution(
        self,
        work_order_id: str,
        *,
        repository: Any = None,
        claim: Callable[[], int] | None = None,
    ) -> tuple[WorkflowCheckpoint, bool]:
        """Reserve one attempt together with the caller's claim of the order."""
        if (repository is None) != (claim is None):
            raise ValueError("execution claim and shared repository are required together")
        with self.atomic_step(repository):
            row = self._latest_work_execution(work_order_id)
            previous = WorkflowCheckpoint.from_dict(json.loads(row["payload"])) if row else None
            if previous and previous.status in {
                "execution_running",
                "execution_returned",
                "execution_succeeded",
            }:
                return previous, False
            revision = claim() if claim else 0
            position = self.next_position(work_order_id)
            checkpoint = WorkflowCheckpoint(
                id="cp_" + uuid.uuid4().hex,
                work_order_id=work_order_id,
                status="execution_running",
                position=position,
                payload={"resumedFrom": position - 1},
                revision=revision,
            )
            self._insert_checkpoint(checkpoint)
            return checkpoint, True

    def current_work_execution(self, work_order_id: str) -> WorkflowCheckpoint | None:
        with self._lock:
            row = self._latest_work_execution(work_order_id)
        return WorkflowCheckpoint.from_dict(json.loads(row["payload"])) if row else None

    def save_work_execution_receipt(
        self,
        reservation: WorkflowCheckpoint,
        payload: dict,
    ) -> WorkflowCheckpoint:
        """Save the worker's returned result before attempting local finalization."""
        work_order_id = reservation.work_order_id
        with self.atomic_step():
            current = self._latest_work_execution(work_order_id)
            if (
                current is None
                or current["id"] != reservation.id
                or current["status"] != "execution_running"
            ):
                raise ContractConflict("execution reservation is no longer current")
            receipt = WorkflowCheckpoint(
                id="cp_" + uuid.uuid4().hex,
                work_order_id=work_order_id,
                status="execution_returned",
                position=self.next_position(work_order_id),
                payload={**payload, "reservationId": reservation.id},
            )
            self._insert_checkpoint(receipt)
        return receipt

    def record_work_execution_result(
        self,
        receipt: WorkflowCheckpoint,
        status: str,
        *,
        repository: Any,
        finalize: Callable[[], None],
        operator_id: str = "",
    ) -> WorkflowCheckpoint:
        """Publish the outcome and the corresponding Work Order state together."""
        if status not in {"execution_succeeded", "execution_finished"}:
            raise ValueError("invalid execution result state")
        work_order_id = receipt.work_order_id
        with self.atomic_step(repository):
            current = self._latest_work_execution(work_order_id)
            if current is not None and current["status"] == status:
                completed = WorkflowCheckpoint.from_dict(json.loads(current["payload"]))
                if completed.payload.get("receiptId") == receipt.id:
                    return completed
            if (
                current is None
                or current["id"] != receipt.id
                or current["status"] != "execution_returned"
            ):
                raise ContractConflict("execution receipt is no longer current")
            finalize()
            checkpoint = WorkflowCheckpoint(
                id="cp_" + uuid.uuid4().hex,
                work_order_id=work_order_id,
                status=status,
                position=self.next_position(work_order_id),
                payload={
                    **receipt.payload,
                    "receiptId": receipt.id,
                    "receiptPosition": receipt.position,
                    "operatorId": operator_id,
                },
            )
            self._insert_checkpoint(checkpoint)
        return checkpoint

    def acknowledge_unconfirmed_execution(
        self,
        work_order_id: str,
        expected_position: int,
        *,
        repository: Any,
        reopen: Callable[[], None],
        operator_id: str,
        reason: str,
    ) -> WorkflowCheckpoint:
        """Close an unconfirmed reservation only on an explicit operator act.

        The operator states that the previous attempt had no external effect (or
        accepts repeating it). The reservation becomes ``execution_failed`` in the
        same commit as ``reopen``, so automatic retries without this act stay
        blocked.
        """
        if not operator_id.strip():
            raise ValueError("operator_id is required to acknowledge an unconfirmed outcome")
        with self.atomic_step(repository):
            current = self._latest_work_execution(work_order_id)
            if (
                current is None
                or current["status"] != "execution_running"
                or int(current["position"]) != expected_position
            ):
                raise ContractConflict("no unconfirmed execution at this position")
            reopen()
            checkpoint = WorkflowCheckpoint(
                id="cp_" + uuid.uuid4().hex,
                work_order_id=work_order_id,
                status="execution_failed",
                position=self.next_position(work_order_id),
                payload={
                    "unconfirmed": True,
                    "reservationId": current["id"],
                    "reservationPosition": expected_position,
                    "operatorId": operator_id,
                    "reason": reason,
                },
            )
            self._insert_checkpoint(checkpoint)
        return checkpoint

    def latest_checkpoint(self, work_order_id: str) -> WorkflowCheckpoint | None:
        row = self._db.execute(
            "SELECT payload FROM workflow_checkpoints WHERE work_order_id=? ORDER BY position DESC LIMIT 1",
            (work_order_id,),
        ).fetchone()
        if not row:
            return None
        return WorkflowCheckpoint.from_dict(json.loads(row["payload"]))

    def checkpoints(self, work_order_id: str) -> list[WorkflowCheckpoint]:
        rows = self._db.execute(
            "SELECT payload FROM workflow_checkpoints WHERE work_order_id=? ORDER BY position",
            (work_order_id,),
        ).fetchall()
        return [WorkflowCheckpoint.from_dict(json.loads(r["payload"])) for r in rows]

    # -- transizioni ----------------------------------------------------

    def _insert_transition(self, transition: WorkflowTransition) -> None:
        self._db.execute(
            "INSERT INTO workflow_transitions"
            " (id, work_order_id, actor, target_status, evidence, reason,"
            " idempotency_key, correlation_id, revision, created_at, payload)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                transition.id,
                transition.work_order_id,
                transition.actor,
                transition.target_status,
                canonical_json(transition.evidence),
                transition.reason,
                transition.idempotency_key,
                transition.correlation_id,
                transition.revision,
                transition.created_at,
                canonical_json(transition.to_dict()),
            ),
        )
        self._emit_transition_event(transition)

    def record_transition(self, transition: WorkflowTransition) -> WorkflowTransition:
        with self.atomic_step():
            if transition.idempotency_key:
                existing = self.transition_by_idempotency(transition.idempotency_key)
                if existing is not None:
                    return existing
            existing = self._transition_by_id(transition.id)
            if existing is not None:
                return existing
            self._insert_transition(transition)
        return transition

    def _emit_transition_event(self, transition: WorkflowTransition) -> None:
        """Ogni transizione applicata diventa un evento di dominio versionato."""
        rewound = MARCA_RIAVVOLGIMENTO in transition.evidence
        event = EventEnvelope.new(
            event_type=(
                "ryzhukos.workflow.rewound.v1" if rewound else "ryzhukos.workflow.transitioned.v1"
            ),
            source="ryzhukos://ryzhuk_os",
            subject="work-order/" + transition.work_order_id,
            data={
                "workOrderId": transition.work_order_id,
                "targetStatus": transition.target_status,
                "actor": transition.actor,
            },
            correlation_id=transition.correlation_id or transition.work_order_id,
        )
        self._db.execute(
            "INSERT INTO domain_events (id, event_type, subject, correlation_id,"
            " occurred_at, payload) VALUES (?, ?, ?, ?, ?, ?)",
            (
                event.id,
                event.event_type,
                event.subject,
                event.correlation_id,
                event.time,
                canonical_json(encode_contract(event)),
            ),
        )

    # -- riavvolgimenti -------------------------------------------------

    def _insert_invalidations(
        self, work_order_id: str, checkpoint_ids: list[str], transition_id: str
    ) -> None:
        now = utc_now()
        for checkpoint_id in checkpoint_ids:
            self._db.execute(
                "INSERT INTO workflow_invalidations"
                " (id, work_order_id, checkpoint_id, transition_id, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, work_order_id, checkpoint_id, transition_id, now),
            )

    def invalidated_checkpoints(self, work_order_id: str) -> set[str]:
        """Gli id dei checkpoint resi non validi da un riavvolgimento."""
        rows = self._db.execute(
            "SELECT checkpoint_id FROM workflow_invalidations WHERE work_order_id=?",
            (work_order_id,),
        ).fetchall()
        return {r["checkpoint_id"] for r in rows}

    def _mark_stage_runs_invalid(self, work_order_id: str, steps: list[str]) -> None:
        """Marca `invalidato` i risultati dei passi annullati (tabella della migrazione 1)."""
        exists = self._db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stage_runs'"
        ).fetchone()
        if not exists or not steps:
            return
        marks = ",".join("?" for _ in steps)
        self._db.execute(
            "UPDATE stage_runs SET stato='invalidato', updated_at=?"
            " WHERE work_order_id=? AND passo IN (" + marks + ")",
            (utc_now(), work_order_id, *steps),
        )

    def events(self, correlation_id: str = "") -> list[EventEnvelope]:
        """Gli eventi di dominio emessi dalle transizioni."""
        if correlation_id:
            rows = self._db.execute(
                "SELECT payload FROM domain_events WHERE correlation_id=? ORDER BY occurred_at",
                (correlation_id,),
            ).fetchall()
        else:
            rows = self._db.execute(
                "SELECT payload FROM domain_events ORDER BY occurred_at"
            ).fetchall()
        return [decode_contract(json.loads(r["payload"])) for r in rows]

    def _transition_by_id(self, transition_id: str) -> WorkflowTransition | None:
        row = self._db.execute(
            "SELECT payload FROM workflow_transitions WHERE id=?",
            (transition_id,),
        ).fetchone()
        if not row:
            return None
        return WorkflowTransition.from_dict(json.loads(row["payload"]))

    def transition_by_idempotency(self, idempotency_key: str) -> WorkflowTransition | None:
        row = self._db.execute(
            "SELECT payload FROM workflow_transitions WHERE idempotency_key=?",
            (idempotency_key,),
        ).fetchone()
        if not row:
            return None
        return WorkflowTransition.from_dict(json.loads(row["payload"]))

    def transitions(self, work_order_id: str) -> list[WorkflowTransition]:
        rows = self._db.execute(
            "SELECT payload FROM workflow_transitions WHERE work_order_id=? ORDER BY rowid",
            (work_order_id,),
        ).fetchall()
        return [WorkflowTransition.from_dict(json.loads(r["payload"])) for r in rows]

    # -- compensazioni --------------------------------------------------

    def save_compensation(self, record: CompensationRecord) -> CompensationRecord:
        with self._lock:
            self._db.execute(
                "INSERT INTO compensation_records"
                " (id, work_order_id, operation_id, undo_action, state, idempotency_key,"
                " revision, created_at, updated_at, payload)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record.id,
                    record.work_order_id,
                    record.operation_id,
                    record.undo_action,
                    record.state.value,
                    record.idempotency_key,
                    record.revision,
                    record.created_at,
                    record.updated_at,
                    canonical_json(record.to_dict()),
                ),
            )
            self._db.commit()
        return record

    def compensations(self, work_order_id: str) -> list[CompensationRecord]:
        rows = self._db.execute(
            "SELECT payload FROM compensation_records WHERE work_order_id=? ORDER BY created_at, id",
            (work_order_id,),
        ).fetchall()
        return [CompensationRecord.from_dict(json.loads(r["payload"])) for r in rows]

    def pending_compensations(self, work_order_id: str) -> list[CompensationRecord]:
        return [
            record
            for record in self.compensations(work_order_id)
            if record.state is CompensationState.PENDING
        ]

    def mark_compensation(self, record_id: str, state: CompensationState) -> None:
        with self._lock:
            row = self._db.execute(
                "SELECT payload FROM compensation_records WHERE id=?", (record_id,)
            ).fetchone()
            if not row:
                return
            record = CompensationRecord.from_dict(json.loads(row["payload"]))
            updated = replace(record, state=state, updated_at=utc_now())
            self._db.execute(
                "UPDATE compensation_records SET state=?, updated_at=?, payload=? WHERE id=?",
                (
                    state.value,
                    updated.updated_at,
                    canonical_json(updated.to_dict()),
                    record_id,
                ),
            )
            self._db.commit()

    # -- coda con priorita' --------------------------------------------

    def enqueue(self, work_order_id: str, priority: int, payload: dict) -> QueueItem:
        item = QueueItem(
            id=uuid.uuid4().hex,
            work_order_id=work_order_id,
            priority=priority,
            payload=payload,
            status="pending",
            heartbeat_at=utc_now(),
            created_at=utc_now(),
        )
        with self._lock:
            self._db.execute(
                "INSERT INTO workflow_queue (id, work_order_id, priority, payload, status,"
                " heartbeat_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    item.id,
                    item.work_order_id,
                    item.priority,
                    canonical_json(item.payload),
                    item.status,
                    item.heartbeat_at,
                    item.created_at,
                ),
            )
            self._db.commit()
        return item

    def enqueue_once(
        self, work_order_id: str, priority: int, payload: dict
    ) -> tuple[QueueItem, bool]:
        """Mette in coda l'ordine solo se non c'e' gia' (MZ4d): la voce e se e' nuova.

        Lettura e inserimento stanno nella stessa transazione con il lock di scrittura di
        SQLite, cosi' due riprese concorrenti (anche da due processi) non duplicano la voce.
        """
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._live_row(work_order_id)
                if row is not None:
                    self._db.commit()
                    return _queue_item(row), False
                now = utc_now()
                item = QueueItem(
                    id=uuid.uuid4().hex,
                    work_order_id=work_order_id,
                    priority=priority,
                    payload=payload,
                    status="pending",
                    heartbeat_at=now,
                    created_at=now,
                )
                self._db.execute(
                    "INSERT INTO workflow_queue (id, work_order_id, priority, payload, status,"
                    " heartbeat_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        item.id,
                        item.work_order_id,
                        item.priority,
                        canonical_json(item.payload),
                        item.status,
                        item.heartbeat_at,
                        item.created_at,
                    ),
                )
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise
        return item, True

    def live_item(self, work_order_id: str) -> QueueItem | None:
        """La voce ancora viva (in attesa o presa) per l'ordine, oppure None."""
        with self._lock:
            row = self._live_row(work_order_id)
        return _queue_item(row) if row is not None else None

    def _live_row(self, work_order_id: str) -> sqlite3.Row | None:
        return self._db.execute(
            "SELECT id, work_order_id, priority, payload, status, heartbeat_at, created_at"
            " FROM workflow_queue WHERE work_order_id=? AND status IN ('pending','dequeued')"
            " ORDER BY rowid DESC LIMIT 1",
            (work_order_id,),
        ).fetchone()

    def _has_table(self, name: str) -> bool:
        return (
            self._db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
            ).fetchone()
            is not None
        )

    def active_project_runs(self) -> list[dict]:
        """I Progetti-run ancora attivi (tabella della migrazione 1); vuoto se manca."""
        with self._lock:
            if not self._has_table("projects_runs"):
                return []
            rows = self._db.execute(
                "SELECT id, work_order_id, nome, stato FROM projects_runs"
                " WHERE stato='attivo' ORDER BY created_at, rowid"
            ).fetchall()
        return [dict(row) for row in rows]

    def stage_run(self, work_order_id: str) -> dict | None:
        """L'ultimo passo valido della tappa, preferendo quello con ramo o PR; None se non c'e'."""
        with self._lock:
            if not work_order_id or not self._has_table("stage_runs"):
                return None
            row = self._db.execute(
                "SELECT id, project_run_id, work_order_id, passo, stato, branch, pr"
                " FROM stage_runs WHERE work_order_id=? AND stato <> 'invalidato'"
                " ORDER BY (pr > 0 OR branch <> '') DESC, rowid DESC LIMIT 1",
                (work_order_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def dequeue(self) -> QueueItem | None:
        # The Python lock only protects this connection. Hold SQLite's write
        # lock from selection through claim so a second process cannot take
        # the same pending row.
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT id, work_order_id, priority, payload, status, heartbeat_at, created_at"
                    " FROM workflow_queue WHERE status='pending'"
                    " ORDER BY priority DESC, created_at ASC, rowid ASC LIMIT 1"
                ).fetchone()
                if not row:
                    self._db.commit()
                    return None
                now = utc_now()
                item = QueueItem(
                    id=row["id"],
                    work_order_id=row["work_order_id"],
                    priority=int(row["priority"]),
                    payload=json.loads(row["payload"]),
                    status="dequeued",
                    heartbeat_at=now,
                    created_at=row["created_at"],
                )
                self._db.execute(
                    "UPDATE workflow_queue SET status='dequeued', heartbeat_at=? WHERE id=?",
                    (now, item.id),
                )
                # Il blocco si prende prima di scrivere l'id: chi legge l'id trova il blocco.
                avvio = self._avvio.id if self._avvio.tieni() else ""
                self._db.execute(
                    "INSERT OR REPLACE INTO workflow_claims (item_id, avvio, claimed_at)"
                    " VALUES (?, ?, ?)",
                    (item.id, avvio, now),
                )
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise
        return item

    def heartbeat(self, item_id: str) -> QueueItem | None:
        with self._lock:
            row = self._db.execute(
                "SELECT id, work_order_id, priority, payload, status, heartbeat_at, created_at FROM workflow_queue WHERE id=?",
                (item_id,),
            ).fetchone()
            if not row or row["status"] != "dequeued":
                return None
            now = utc_now()
            self._db.execute("UPDATE workflow_queue SET heartbeat_at=? WHERE id=?", (now, item_id))
            self._db.commit()
        return QueueItem(
            id=row["id"],
            work_order_id=row["work_order_id"],
            priority=int(row["priority"]),
            payload=json.loads(row["payload"]),
            status="dequeued",
            heartbeat_at=now,
            created_at=row["created_at"],
        )

    def complete(self, item_id: str) -> QueueItem | None:
        with self._lock:
            row = self._db.execute(
                "SELECT id, work_order_id, priority, payload, status, heartbeat_at, created_at FROM workflow_queue WHERE id=?",
                (item_id,),
            ).fetchone()
            if not row or row["status"] != "dequeued":
                return None
            self._db.execute("DELETE FROM workflow_queue WHERE id=?", (item_id,))
            self._db.execute("DELETE FROM workflow_claims WHERE item_id=?", (item_id,))
            self._db.commit()
        return QueueItem(
            id=row["id"],
            work_order_id=row["work_order_id"],
            priority=int(row["priority"]),
            payload=json.loads(row["payload"]),
            status="completed",
            heartbeat_at=row["heartbeat_at"],
            created_at=row["created_at"],
        )

    def claim_alive(self, item_id: str) -> bool | None:
        """Chi ha preso la voce e' ancora vivo? (MZ4d)

        Vero se tiene il blocco del suo avvio (o e' questo archivio), falso se il blocco e'
        libero, None se non si sa: voce presa prima di MZ4d, senza id o archivio in memoria.
        """
        with self._lock:
            row = self._db.execute(
                "SELECT avvio FROM workflow_claims WHERE item_id=?", (item_id,)
            ).fetchone()
        avvio = str(row[0] or "") if row is not None else ""
        return self._avvio.vivo(avvio) if avvio else None

    def requeue_stale(
        self, observation: QueueItem, *, payload: dict | None = None
    ) -> QueueItem | None:
        """Recover only the exact attempt observed by the stale scan.

        `payload`, se dato, sostituisce quello della voce nello stesso UPDATE col CAS sul
        battito (MZ4d: la ripresa porta ramo, PR e pacchetto aggiornati).
        """
        if observation.status != "dequeued":
            return None
        return self._requeue(
            observation.id, expected_heartbeat=observation.heartbeat_at, payload=payload
        )

    def requeue(self, item_id: str) -> QueueItem | None:
        """Manually requeue a claimed item, preserving priority and payload."""
        return self._requeue(item_id)

    def _requeue(
        self,
        item_id: str,
        *,
        expected_heartbeat: str | None = None,
        payload: dict | None = None,
    ) -> QueueItem | None:
        with self._lock:
            row = self._db.execute(
                "SELECT id, work_order_id, priority, payload, status, heartbeat_at, created_at "
                "FROM workflow_queue WHERE id=?",
                (item_id,),
            ).fetchone()
            if not row or row["status"] != "dequeued":
                return None
            if expected_heartbeat is not None and row["heartbeat_at"] != expected_heartbeat:
                return None
            now = utc_now()
            text = row["payload"] if payload is None else canonical_json(payload)
            cursor = self._db.execute(
                "UPDATE workflow_queue SET status='pending', heartbeat_at=?, payload=? "
                "WHERE id=? AND status='dequeued' AND heartbeat_at=?",
                (now, text, item_id, row["heartbeat_at"]),
            )
            if cursor.rowcount:
                self._db.execute("DELETE FROM workflow_claims WHERE item_id=?", (item_id,))
            self._db.commit()
            if not cursor.rowcount:
                return None
        return QueueItem(
            id=row["id"],
            work_order_id=row["work_order_id"],
            priority=int(row["priority"]),
            payload=json.loads(text),
            status="pending",
            heartbeat_at=now,
            created_at=row["created_at"],
        )

    def dead_letter(self, item_id: str, reason: str) -> None:
        with self._lock:
            row = self._db.execute(
                "SELECT work_order_id, payload FROM workflow_queue WHERE id=?",
                (item_id,),
            ).fetchone()
            if not row:
                return
            self._db.execute(
                "INSERT INTO dead_letter (id, work_order_id, reason, payload, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (item_id, row["work_order_id"], reason, row["payload"], utc_now()),
            )
            self._db.execute("DELETE FROM workflow_queue WHERE id=?", (item_id,))
            self._db.execute("DELETE FROM workflow_claims WHERE item_id=?", (item_id,))
            self._db.commit()

    def dead_letter_work_order(
        self, work_order_id: str, reason: str, payload: dict | None = None
    ) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO dead_letter (id, work_order_id, reason, payload, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    work_order_id,
                    reason,
                    canonical_json(payload or {}),
                    utc_now(),
                ),
            )
            self._db.commit()

    def dead_letters(self) -> list[dict]:
        rows = self._db.execute(
            "SELECT id, work_order_id, reason, payload, created_at"
            " FROM dead_letter ORDER BY created_at"
        ).fetchall()
        return [dict(row) for row in rows]

    def stale_items(self, timeout_seconds: float) -> list[QueueItem]:
        rows = self._db.execute(
            "SELECT id, work_order_id, priority, payload, status, heartbeat_at, created_at"
            " FROM workflow_queue WHERE status='dequeued'"
        ).fetchall()
        stale: list[QueueItem] = []
        for row in rows:
            if heartbeat_age(row["heartbeat_at"]) > timeout_seconds:
                stale.append(
                    QueueItem(
                        id=row["id"],
                        work_order_id=row["work_order_id"],
                        priority=int(row["priority"]),
                        payload=json.loads(row["payload"]),
                        status=row["status"],
                        heartbeat_at=row["heartbeat_at"],
                        created_at=row["created_at"],
                    )
                )
        return stale


def _queue_item(row: sqlite3.Row) -> QueueItem:
    return QueueItem(
        id=row["id"],
        work_order_id=row["work_order_id"],
        priority=int(row["priority"]),
        payload=json.loads(row["payload"]),
        status=row["status"],
        heartbeat_at=row["heartbeat_at"],
        created_at=row["created_at"],
    )


def heartbeat_age(iso_timestamp: str) -> float:
    """I secondi passati da un timestamp ISO, per riconoscere un activity fermo."""
    from datetime import datetime, timezone

    try:
        at = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    now = datetime.now(timezone.utc)
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return (now - at).total_seconds()


def replay(store: WorkflowStore, work_order_id: str, initial_status: str) -> str:
    """Riapplica il log delle transizioni in modo deterministico.

    Partendo dallo stato iniziale, verifica che ogni transizione registrata sia
    ancora legale e ricostruisce lo stato finale. Se il log diverge dallo stato
    salvato, solleva PolicyError: il replay deve essere riproducibile.
    """
    current = normalize_status(initial_status)
    return_to = ""
    for transition in store.transitions(work_order_id):
        target = normalize_status(transition.target_status)
        if MARCA_RIAVVOLGIMENTO in transition.evidence:
            legal = target in RIAVVOLGIMENTI.get(current, frozenset())
        elif MARCA_ESITO_MISSIONE in transition.evidence:
            legal = current == "draft" and target in ESITI_MISSIONE
        elif MARCA_PROVENIENZA_MISSIONE in transition.evidence:
            legal = current == WAITING_INPUT and not return_to and target == "draft"
        else:
            legal = can_transition(current, target) and (
                current != WAITING_INPUT or uscita_waiting_input_ammessa(return_to, target)
            )
        if target == WAITING_INPUT and current != WAITING_INPUT:
            return_to = current
        elif current == WAITING_INPUT:
            return_to = ""
        if not legal:
            raise PolicyError(
                "replay diverged: cannot move from "
                + current
                + " to "
                + target
                + " for "
                + work_order_id
            )
        current = target
    return current


# ------------------------------------------------------- motore

REASON_REQUIRED: frozenset[str] = frozenset(
    {
        WorkOrderStatus.REJECTED.value,
        WorkOrderStatus.CANCELLED.value,
        WorkOrderStatus.FAILED.value,
        WorkOrderStatus.QUARANTINED.value,
    }
)


def _new_id() -> str:
    return uuid.uuid4().hex


_MANCA_OK: dict[ApprovalGate, str] = {
    ApprovalGate.IDEA: "serve l'ok del capo sull'idea, sulla versione attuale",
    ApprovalGate.SPEC: "serve l'ok del capo sulla spec, sulla versione attuale",
    ApprovalGate.PRODUCT: "serve l'ok del capo sul prodotto, sulla versione attuale",
}


def _project_payload(state: ProjectPhaseState) -> dict[str, Any]:
    """Le chiavi di progetto nel payload di un checkpoint della radice."""
    return {
        "project_id": state.project_id,
        "phase": state.phase.value,
        "project_phase": state.to_dict(),
    }


class WorkflowEngine:
    """Applica le transizioni proposte da modelli e tool, con policy ed evidenze.

    Il motore non lascia impostare uno stato direttamente: riceve un
    WorkflowTransition (l'evento), valida la macchina a stati e la policy, poi
    applica la transizione, registra l'evento e scrive un checkpoint durevole.
    """

    def __init__(
        self,
        store: WorkflowStore,
        repository: Any = None,
        *,
        ledger: Any = None,
        giri_revisione_max: int = GIRI_REVISIONE_MAX,
    ) -> None:
        self.store = store
        self.repository = repository  # ContractRepository opzionale per il WorkOrder
        self.ledger = ledger  # Ledger: senza, il riavvolgimento e' rifiutato
        self.giri_revisione_max = int(giri_revisione_max)
        self._undo_handlers: dict[str, Callable[[], None]] = {}

    def register_compensation(self, operation_id: str, undo: Callable[[], None]) -> None:
        """Associa a un'operazione la sua azione di annullamento."""
        self._undo_handlers[operation_id] = undo

    def restore(self, work_order_id: str) -> WorkOrder | None:
        """Riprende dall'ultimo checkpoint: lo stato sopravvive al crash."""
        checkpoint = self.store.latest_checkpoint(work_order_id)
        if checkpoint is None:
            return None
        return WorkOrder.from_dict(checkpoint.payload)

    def _current(self, order: WorkOrder) -> WorkOrder:
        if self.repository is None:
            return self.restore(order.id) or order
        current_order = self.repository.get(order.CONTRACT_TYPE, order.id)
        if current_order is None:
            raise PolicyError("work order not found in contract repository")
        return current_order

    def apply(
        self,
        order: WorkOrder,
        transition: WorkflowTransition,
        *,
        aggiungi_reviews: tuple[str, ...] = (),
    ) -> WorkOrder:
        """Check the current revision and commit the state and evidence together."""
        if transition.work_order_id != order.id:
            raise PolicyError("the transition belongs to a different work order")
        if MARCA_RIAVVOLGIMENTO in transition.evidence:
            raise PolicyError("un riavvolgimento passa solo da riavvolgi, con il registro")
        if MARCA_ESITO_MISSIONE in transition.evidence:
            raise PolicyError("l'esito di una missione passa solo da esito_missione")
        target = normalize_status(transition.target_status)
        with self.store.atomic_step(self.repository):
            current_order = self._current(order)
            if transition.idempotency_key:
                prior = self.store.transition_by_idempotency(transition.idempotency_key)
                if prior is not None:
                    if (
                        prior.work_order_id != order.id
                        or prior.actor != transition.actor
                        or normalize_status(prior.target_status) != target
                        or prior.evidence != transition.evidence
                        or prior.reason != transition.reason
                    ):
                        raise ContractConflict(
                            "idempotency key already belongs to a different step"
                        )
                    return current_order
            if current_order.revision != order.revision:
                raise ContractConflict("work order changed before workflow transition")
            current = normalize_status(current_order.status)
            return_to = current_order.return_to
            if MARCA_PROVENIENZA_MISSIONE in transition.evidence:
                if (
                    current != WAITING_INPUT
                    or return_to
                    or target != "draft"
                    or not ordine_di_missione(current_order)
                ):
                    raise PolicyError(
                        "la provenienza di missione vale solo per una missione in attesa "
                        "senza provenienza, verso draft"
                    )
                return_to = "draft"
            if current == WAITING_INPUT and not uscita_waiting_input_ammessa(return_to, target):
                raise PolicyError(
                    "da waiting_input si torna solo a "
                    + (current_order.return_to or "clarified o scoped")
                    + " o a cancelled, non a "
                    + target
                )
            if not can_transition(current, target):
                raise PolicyError(
                    "invalid transition for " + order.id + ": " + current + " -> " + target
                )
            self._check_policy(current_order, transition, target)
            self._check_loops(current_order, transition, current, target)
            project = self._project_keys(order.id, target, gates=True)
            new_order = replace(
                current_order,
                status=WorkOrderStatus(target),
                return_to=current if target == WAITING_INPUT else "",
                reviews=current_order.reviews + tuple(aggiungi_reviews),
                revision=current_order.revision + 1,
                updated_at=utc_now(),
            )
            if self.repository is not None:
                self.repository.save(new_order, expected_revision=current_order.revision)
                new_order = self.repository.get(order.CONTRACT_TYPE, order.id)

            self.store._insert_transition(replace(transition, revision=new_order.revision))
            self.store._insert_checkpoint(
                WorkflowCheckpoint(
                    id=_new_id(),
                    work_order_id=order.id,
                    status=target,
                    position=self.store.next_position(order.id),
                    payload={**new_order.to_dict(), **project},
                    revision=new_order.revision,
                )
            )
            return new_order

    # -- progetti (S19, spec plancia e squadra 6bis) ---------------------

    def project_state(self, work_order_id: str) -> ProjectPhaseState | None:
        """Lo stato di fase di un progetto radice, dall'ultimo checkpoint che lo porta.

        Si cerca fra tutti i checkpoint, anche quelli invalidati da un riavvolgimento:
        gli ok del capo restano legati alle impronte, non ai passi.
        """
        for checkpoint in reversed(self.store.checkpoints(work_order_id)):
            data = checkpoint.payload.get("project_phase")
            if data is not None:
                return ProjectPhaseState.from_dict(data)
        return None

    def _project_keys(self, work_order_id: str, target: str, *, gates: bool) -> dict[str, Any]:
        """Chiavi di progetto del prossimo checkpoint; per la radice controlla porte e fasi."""
        state = None
        for checkpoint in reversed(self.store.checkpoints(work_order_id)):
            if checkpoint.payload.get("project_phase") is not None:
                state = ProjectPhaseState.from_dict(checkpoint.payload["project_phase"])
                break
            if checkpoint.payload.get("project_id"):
                # Incarico figlio: porta il progetto e la sua fase, senza porte.
                return {
                    "project_id": str(checkpoint.payload["project_id"]),
                    "phase": str(checkpoint.payload.get("phase", "")),
                }
        if state is None:
            return {}
        gate = GATE_FOR_TARGET.get(target)
        if gates and gate is not None and not state.approved(gate):
            raise PolicyError(_MANCA_OK[gate])
        phase = phase_for(target, state.phase)
        try:
            check_phase_step(state.phase, phase)
        except ContractValidationError as error:
            raise PolicyError(str(error)) from None
        new_state = replace(state, phase=phase)
        if target == "rolled_back":
            # La consegna torna indietro: per rilasciare di nuovo serve un ok nuovo del capo.
            porta = ApprovalGate.PRODUCT.value
            new_state = replace(
                new_state,
                documents={k: v for k, v in new_state.documents.items() if k != porta},
                approvals={k: v for k, v in new_state.approvals.items() if k != porta},
            )
        return _project_payload(new_state)

    def save_project_checkpoint(
        self,
        order: WorkOrder,
        *,
        project_id: str,
        state: ProjectPhaseState | None = None,
        phase: str = "",
        ledger_action: str = "",
        detail: str = "",
        why: str = "",
        extra: dict[str, Any] | None = None,
    ) -> WorkOrder:
        """Checkpoint di progetto allo stato attuale (nascita, documento, ok del capo).

        Con `state` l'ordine e' la radice; senza, e' un incarico figlio del progetto. Con
        `ledger_action` la riga nel registro va insieme al checkpoint: senza registro e'
        rifiutato, come il riavvolgimento. `extra` aggiunge chiavi al payload (per esempio
        il testo del documento proposto), senza toccare quelle del work order o del progetto.
        """
        if ledger_action and self.ledger is None:
            raise PolicyError("l'ok del capo richiede il registro delle azioni")
        with self.store.atomic_step(self.repository):
            current_order = self._current(order)
            if current_order.revision != order.revision:
                raise ContractConflict("work order changed before project checkpoint")
            if state is not None:
                keys = _project_payload(state)
            else:
                keys = {"project_id": project_id, "phase": phase}
            keys = {**(extra or {}), **keys}
            self.store._insert_checkpoint(
                WorkflowCheckpoint(
                    id=_new_id(),
                    work_order_id=order.id,
                    status=normalize_status(current_order.status),
                    position=self.store.next_position(order.id),
                    payload={**current_order.to_dict(), **keys},
                    revision=current_order.revision,
                )
            )
            if ledger_action:
                self.ledger.write(ledger_action, "fatto", detail=detail, why=why)
            return current_order

    def _check_policy(self, order: WorkOrder, transition: WorkflowTransition, target: str) -> None:
        if target == WorkOrderStatus.RELEASED.value:
            if not order.reviews:
                raise PolicyError("release requires an independent review")
            missing = [item for item in order.required_evidence if item not in transition.evidence]
            if missing:
                raise PolicyError("release is missing evidence: " + ", ".join(missing))
        if target in REASON_REQUIRED and not transition.reason.strip():
            raise PolicyError("a " + target + " transition needs a reason")

    def _valid_checkpoints(self, work_order_id: str) -> list[WorkflowCheckpoint]:
        invalid = self.store.invalidated_checkpoints(work_order_id)
        return [c for c in self.store.checkpoints(work_order_id) if c.id not in invalid]

    def _check_loops(
        self, order: WorkOrder, transition: WorkflowTransition, current: str, target: str
    ) -> None:
        """Tetto dei giri di revisione e ok del capo dopo un cambio di decisione."""
        if current == "independent_review" and target == "running":
            statuses = [c.status for c in self._valid_checkpoints(order.id)]
            loops = sum(
                1
                for before, after in zip(statuses, statuses[1:])
                if before == "independent_review" and after == "running"
            )
            if loops >= self.giri_revisione_max:
                raise PolicyError(
                    "la revisione ha gia' fatto %d giri su %d: decide il capo"
                    % (loops, self.giri_revisione_max)
                )
        free = {"cancelled", "rejected", "quarantined", WAITING_INPUT}
        if target in free or current == WAITING_INPUT or OK_CAPO in transition.evidence:
            return
        if self._ok_capo_pendente(order.id):
            raise PolicyError("dopo un cambio di decisione serve l'ok del capo per ripartire")

    def _ok_capo_pendente(self, work_order_id: str) -> bool:
        """Vero se dopo l'ultima richiesta di ok (anche seguita da altri
        riavvolgimenti) non c'e' ancora una transizione con l'ok del capo."""
        history = self.store.transitions(work_order_id)
        requested = max(
            (i for i, t in enumerate(history) if OK_CAPO_RICHIESTO in t.evidence), default=-1
        )
        if requested < 0:
            return False
        return not any(OK_CAPO in t.evidence for t in history[requested + 1 :])

    def riavvolgi(
        self, order: WorkOrder, a_stato: str, motivo: str, attore: str = "capo"
    ) -> WorkOrder:
        """Torna a una fase gia' passata (spec 2.1): evento `rewound`, passi invalidati, ledger.

        I passi successivi restano nel registro ma sono marcati non validi; da un
        lavoro gia' avviato le tappe figlie si fermano e la ripartenza chiede l'ok
        del capo. Il riavvolgimento e la sua riga nel ledger vanno insieme: senza
        ledger e' rifiutato.
        """
        if self.ledger is None:
            raise PolicyError("il riavvolgimento richiede il registro delle azioni")
        destination = str(a_stato or "").strip()
        if destination not in ALL_STATUSES:
            raise PolicyError("riavvolgimento verso uno stato sconosciuto: " + destination)
        reason = redact(str(motivo or "")).strip()[:300]
        if not reason:
            raise PolicyError("un riavvolgimento ha bisogno di un motivo")
        actor = redact(str(attore or "")).strip()[:80] or "capo"
        with self.store.atomic_step(self.repository):
            current_order = self._current(order)
            if current_order.revision != order.revision:
                raise ContractConflict("work order changed before workflow rewind")
            current = normalize_status(current_order.status)
            if destination not in RIAVVOLGIMENTI.get(current, frozenset()):
                raise PolicyError("riavvolgimento non ammesso: " + current + " -> " + destination)
            valid = self._valid_checkpoints(order.id)
            positions = [i for i, c in enumerate(valid) if c.status == destination]
            if not positions:
                raise PolicyError("il passo " + destination + " non e' mai stato raggiunto")
            later = valid[positions[-1] + 1 :]
            later_statuses = [c.status for c in later]
            started = current in _LAVORO_AVVIATO
            evidence = (
                MARCA_RIAVVOLGIMENTO,
                "da:" + current,
                "invalidati:" + ",".join(later_statuses),
            ) + ((OK_CAPO_RICHIESTO,) if started else ())
            new_order = replace(
                current_order,
                status=WorkOrderStatus(destination),
                return_to="",
                revision=current_order.revision + 1,
                updated_at=utc_now(),
            )
            if self.repository is not None:
                self.repository.save(new_order, expected_revision=current_order.revision)
                new_order = self.repository.get(order.CONTRACT_TYPE, order.id)
            transition = WorkflowTransition(
                id=_new_id(),
                work_order_id=order.id,
                actor=actor,
                target_status=destination,
                evidence=evidence,
                reason=reason,
                correlation_id=current_order.correlation_id,
                revision=new_order.revision,
            )
            self.store._insert_transition(transition)
            self.store._insert_invalidations(order.id, [c.id for c in later], transition.id)
            self.store._mark_stage_runs_invalid(order.id, sorted(set(later_statuses)))
            project = self._project_keys(order.id, destination, gates=False)
            self.store._insert_checkpoint(
                WorkflowCheckpoint(
                    id=_new_id(),
                    work_order_id=order.id,
                    status=destination,
                    position=self.store.next_position(order.id),
                    payload={**new_order.to_dict(), **project},
                    revision=new_order.revision,
                )
            )
            # Ultima cosa del passo: se il ledger non scrive, il riavvolgimento non resta.
            # Dettaglio corto (< 600 caratteri): passi invalidati senza ripetizioni,
            # e se serve l'elenco si accorcia dalla coda.
            steps = list(dict.fromkeys(later_statuses))

            def _detail(items: list[str]) -> str:
                return json.dumps(
                    {
                        "ordine": order.id[:80],
                        "da": current,
                        "a": destination,
                        "invalidati": items,
                        "attore": actor,
                        "okCapoRichiesto": started,
                    },
                    ensure_ascii=False,
                )

            detail = _detail(steps)
            while len(detail) >= 600 and steps:
                steps = steps[:-1]
                detail = _detail(steps + ["..."])
            self.ledger.write("workflow.riavvolgimento", "riavvolto", detail=detail, why=reason)
        if started:
            self._stop_children(new_order, actor, reason)
        return new_order

    def ferma_figlie(self, parent: WorkOrder, attore: str, motivo: str) -> None:
        """Ferma le tappe figlie di un padre riavvolto con un cambio di decisione.

        Idempotente: le figlie gia' ferme non si toccano, quindi si richiama alla
        ripresa dopo un arresto fra il riavvolgimento e l'arresto delle figlie.
        """
        if self.ledger is None:
            raise PolicyError("fermare le tappe figlie richiede il registro delle azioni")
        history = self.store.transitions(parent.id)
        if not any(OK_CAPO_RICHIESTO in t.evidence for t in history):
            raise PolicyError("il progetto non e' stato riavvolto con un cambio di decisione")
        actor = redact(str(attore or "")).strip()[:80] or "capo"
        self._stop_children(parent, actor, redact(str(motivo or "")).strip()[:300])

    def _stop_children(self, parent: WorkOrder, actor: str, reason: str) -> None:
        """Ferma le tappe figlie in corso; un errore resta sulla singola figlia."""
        if self.repository is None:
            return
        for child in self.repository.list(parent.CONTRACT_TYPE):
            if child.parent_id != parent.id:
                continue
            status = normalize_status(child.status)
            if status == "running":
                target = "compensating"
            elif status == "retry_scheduled":
                target = "failed"
            elif "cancelled" in TRANSITIONS[status]:
                target = "cancelled"
            else:
                # Gia' ferma (terminale, in compensazione) o senza uscita di arresto.
                continue
            step = WorkflowTransition(
                id=_new_id(),
                work_order_id=child.id,
                actor=actor,
                target_status=target,
                reason="il progetto padre e' stato riavvolto: " + reason,
                correlation_id=child.correlation_id,
            )
            try:
                self.apply(child, step)
            except Exception:  # noqa: BLE001 - l'errore resta sulla figlia, le altre proseguono
                try:
                    self.ledger.write(
                        "workflow.figlia_non_fermata",
                        "non riuscito",
                        detail=json.dumps(
                            {"ordine": child.id[:80], "padre": parent.id[:80], "verso": target}
                        ),
                        why="la tappa figlia non si e' potuta fermare: va controllata a mano",
                    )
                except Exception:  # noqa: BLE001 - un registro rotto non ferma le altre figlie
                    continue

    def esito_missione(
        self, order: WorkOrder, target: str, motivo: str, attore: str = "missione"
    ) -> WorkOrder:
        """Chiude o fa fallire una missione rimasta in `draft` (non c'e' l'arco generale).

        La transizione porta `MARCA_ESITO_MISSIONE`, che `apply` rifiuta e `replay`
        ammette solo da `draft` verso closed o failed.
        """
        destination = normalize_status(target)
        if destination not in ESITI_MISSIONE:
            raise PolicyError("l'esito di una missione e' closed o failed, non " + destination)
        reason = redact(str(motivo or "")).strip()
        if not reason:
            raise PolicyError("l'esito di una missione ha bisogno di un motivo")
        actor = redact(str(attore or "")).strip()[:80] or "missione"
        with self.store.atomic_step(self.repository):
            current_order = self._current(order)
            if current_order.revision != order.revision:
                raise ContractConflict("work order changed before mission result")
            if not ordine_di_missione(current_order):
                raise PolicyError("l'esito marcato vale solo per un ordine di missione")
            current = normalize_status(current_order.status)
            if current != "draft":
                raise PolicyError(
                    "l'esito marcato vale solo da draft, non da " + current + ": passa da apply"
                )
            new_order = replace(
                current_order,
                status=WorkOrderStatus(destination),
                return_to="",
                reviews=current_order.reviews + (reason,),
                revision=current_order.revision + 1,
                updated_at=utc_now(),
            )
            if self.repository is not None:
                self.repository.save(new_order, expected_revision=current_order.revision)
                new_order = self.repository.get(order.CONTRACT_TYPE, order.id)
            self.store._insert_transition(
                WorkflowTransition(
                    id=_new_id(),
                    work_order_id=order.id,
                    actor=actor,
                    target_status=destination,
                    evidence=(MARCA_ESITO_MISSIONE,),
                    reason=reason,
                    correlation_id=current_order.correlation_id,
                    revision=new_order.revision,
                )
            )
            self.store._insert_checkpoint(
                WorkflowCheckpoint(
                    id=_new_id(),
                    work_order_id=order.id,
                    status=destination,
                    position=self.store.next_position(order.id),
                    payload=new_order.to_dict(),
                    revision=new_order.revision,
                )
            )
            return new_order

    def compensate(self, order: WorkOrder, actor: str = "workflow-engine") -> WorkOrder:
        """Esegue le compensazioni in sospeso e porta l'ordine in rolled_back."""
        if normalize_status(order.status) != WorkOrderStatus.COMPENSATING.value:
            raise PolicyError("only a compensating order can be compensated")
        for record in self.store.pending_compensations(order.id):
            undo = self._undo_handlers.get(record.operation_id)
            if undo is None:
                raise PolicyError("no undo handler for operation " + record.operation_id)
            undo()
            self.store.mark_compensation(record.id, CompensationState.COMPLETED)
        transition = WorkflowTransition(
            id=_new_id(),
            work_order_id=order.id,
            actor=actor,
            target_status=WorkOrderStatus.ROLLED_BACK.value,
            reason="compensation completed",
        )
        return self.apply(order, transition)
