"""Servizio di controllo: watchdog di produzione, kill switch e recovery (Task 17b).

Collega ciò che il dominio già offriva ma nessun percorso di produzione usava:
`Watchdog`, `ResidueScanner`, `DesktopActionExecutor` e `compute.recovery`.
Nessun secondo motore di policy, approvazione, audit o segreti viene introdotto:
la decisione resta a `gate.Gate`, la registrazione a `ledger.Ledger`, i segreti a
`store.seal`/`vault`.

Responsabilità:

1. **Sorveglianza indipendente dal client.** Ogni lease registrata ha un proprio
   `Watchdog` con budget e scadenza. `sweep()` avanza la misura senza che nessun
   client locale sia coinvolto: una disconnessione non lascia una risorsa cloud
   senza controllo (spec 01B, "Isolamento, costi e recovery").
2. **Kill switch.** `kill_switch()` revoca le lease attive, ferma l'automazione
   desktop, impedisce nuove azioni privilegiate e resta reversibile dal
   proprietario con `release_kill_switch()`.
3. **Azioni privilegiate.** `authorize_action()` fail-closed: senza gate non si
   autorizza nulla; con gate decide la policy esistente.
4. **Recovery ed export.** Gli scenari di `compute.recovery` sono esposti e
   rendicontati; l'export non contiene segreti.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.compute import (
    LEASE_TRANSITIONS,
    BillingState,
    ComputeLease,
    LeaseState,
)
from ryzhuk_os.desktop import permission_key
from ryzhuk_os.human_arbiter import HumanArbiter

from .recovery import ManifestExporter, recover
from .watchdog import CostTracker, ResidueScanner, Watchdog

# Stati in cui la risorsa è ancora viva e quindi revocabile dal kill switch.
_LIVE_STATES = frozenset(
    {
        LeaseState.PROVISIONING,
        LeaseState.BOOTSTRAPPING,
        LeaseState.READY,
        LeaseState.LEASED,
        LeaseState.RUNNING,
        LeaseState.CHECKPOINTING,
    }
)

RECOVERY_SCENARIOS: tuple[str, ...] = (
    "action_crash",
    "local_disconnect",
    "daemon_loss",
    "partial_provision",
    "failed_rollback",
    "termination_uncertain",
)


class ControlError(RuntimeError):
    """Un'operazione di controllo rifiutata, con un motivo leggibile."""


def route_to(current: LeaseState, target: LeaseState) -> list[LeaseState] | None:
    """Il percorso minimo nella macchina a stati, o None se non esiste.

    Non inventa transizioni: usa solo quelle dichiarate dal contratto.
    """
    if current == target:
        return []
    seen = {current}
    queue: list[tuple[LeaseState, list[LeaseState]]] = [(current, [])]
    while queue:
        state, path = queue.pop(0)
        for nxt in _successors(state):
            if nxt in seen:
                continue
            if nxt == target:
                return path + [nxt]
            seen.add(nxt)
            queue.append((nxt, path + [nxt]))
    return None


def _successors(state: LeaseState) -> tuple[LeaseState, ...]:
    return tuple(LEASE_TRANSITIONS.get(state, frozenset()))


@dataclass
class WatchedLease:
    """Una lease con la sua sorveglianza: budget, scadenza, costo corrente."""

    lease_id: str
    watchdog: Watchdog
    cost: CostTracker = field(default_factory=CostTracker)
    idle_since: float | None = None

    def as_dict(self, lease: ComputeLease | None) -> dict:
        def money(value: Decimal) -> str:
            return str(Decimal(str(value)).quantize(Decimal("0.01")))

        return {
            "id": self.lease_id,
            "state": (
                lease.state.value if lease is not None else LeaseState.FAILED.value
            ),
            "provider": lease.provider if lease is not None else "",
            "budgetUsd": money(self.watchdog.budget_usd),
            "estimatedUsd": money(self.cost.estimated_total_usd),
            "billedUsd": money(self.cost.billed_usd),
            "billingState": self.cost.billing_state.value,
        }


class WatchdogScheduler:
    """Tick autonomo del watchdog: la sorveglianza non dipende dal client.

    Un thread daemon chiama `sweep` a intervalli regolari, quindi il budget e la
    scadenza vengono applicati anche se nessuno apre la pagina. `sweep_fn`
    decide quanto tempo è passato: qui si passa l'orologio reale.
    """

    def __init__(self, sweep_fn: Callable[[float], dict], *, interval: float = 30.0):
        self._sweep_fn = sweep_fn
        self._interval = max(float(interval), 1.0)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._ticks = 0
        self._last_error = ""
        self._started_at = 0.0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._started_at = time.time()
        self._thread = threading.Thread(
            target=self._loop, name="compute-watchdog", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    @property
    def interval(self) -> float:
        return self._interval

    def status(self) -> dict:
        return {
            "running": self.running,
            "ticks": self._ticks,
            "intervalSeconds": self._interval,
            "lastError": self._last_error,
            "uptimeSeconds": (
                round(time.time() - self._started_at, 3) if self._started_at else 0.0
            ),
        }

    def tick_once(self, *, now: float | None = None) -> dict:
        """Un giro singolo: usato dallo scheduler e testabile in isolamento."""
        moment = now if now is not None else time.time()
        elapsed_hours = max(moment - self._started_at, 0.0) / 3600.0
        try:
            result = self._sweep_fn(elapsed_hours)
            self._last_error = ""
        except (
            Exception
        ) as error:  # noqa: BLE001 - un tick rotto non uccide il watchdog
            self._last_error = str(error)
            return {"terminated": [], "suspended": []}
        self._ticks += 1
        return result

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            self.tick_once()


class ControlService:
    """Sorveglianza, kill switch e recovery sopra i servizi già esistenti."""

    def __init__(
        self,
        *,
        gate,
        leases=None,
        arbiter: HumanArbiter | None = None,
        executor=None,
        store=None,
        tick_seconds: float = 30.0,
    ):
        self._gate = gate
        self._leases = leases
        self._arbiter = arbiter or HumanArbiter()
        self._executor = executor
        self._store = store
        self._watched: dict[str, WatchedLease] = {}
        self._residue = ResidueScanner()
        self._exporter = ManifestExporter()
        self._kill_reason = ""
        self._lock = threading.RLock()
        self._tick_seconds = tick_seconds
        self._scheduler: WatchdogScheduler | None = None
        self._last_sweep: dict = {"terminated": [], "suspended": []}
        if store is not None:
            self._restore_watches()
            self._restore_kill_switch()

    # -- persistenza del kill switch -------------------------------------

    def _restore_kill_switch(self) -> None:
        """Un riavvio non deve riattivare l'automazione per conto suo.

        Se il kill switch era attivo, resta attivo: solo l'operatore lo riabilita.
        """
        read = getattr(self._store, "control", None)
        if not callable(read):
            return
        try:
            reason = read("kill_switch")
        except Exception:  # noqa: BLE001 - uno store rotto non blocca l'avvio
            return
        if reason:
            self._kill_reason = str(reason)
            self._arbiter.pause_for_human(self._kill_reason)
            self._emergency_stop()

    def _persist_kill_switch(self, reason: str) -> None:
        if reason:
            save = getattr(self._store, "save_control", None)
        else:
            save = getattr(self._store, "delete_control", None)
        if not callable(save):
            return
        try:
            if reason:
                save("kill_switch", reason)
            else:
                save("kill_switch")
        except Exception:  # noqa: BLE001 - la persistenza non blocca l'arresto
            pass

    # -- persistenza della sorveglianza ----------------------------------

    def _restore_watches(self) -> None:
        """Riprende le sorveglianze salvate: un riavvio non azzera budget e costo."""
        rows = getattr(self._store, "lease_watches", None)
        if not callable(rows):
            return
        try:
            saved = rows()
        except Exception:  # noqa: BLE001 - uno store rotto non blocca l'avvio
            return
        with self._lock:
            for row in saved or ():
                lease = (
                    self._leases.get(row["id"]) if self._leases is not None else None
                )
                if lease is None:
                    continue
                self._watched[row["id"]] = WatchedLease(
                    lease_id=row["id"],
                    watchdog=Watchdog(
                        budget_usd=Decimal(str(lease.budget_usd)),
                        deadline=float("inf"),
                        idle_timeout=1800.0,
                    ),
                    cost=CostTracker(
                        hourly_usd=Decimal(str(row["hourly_usd"] or "0")),
                        elapsed_hours=float(row["elapsed_hours"] or 0.0),
                    ),
                )

    # -- registrazione ---------------------------------------------------

    def ensure_lease(
        self,
        lease_id: str,
        *,
        hourly_usd: Decimal,
        budget_usd: Decimal,
        provider: str = "manual",
        owner_id: str = "operatore",
        state: LeaseState = LeaseState.READY,
    ) -> ComputeLease:
        """Iscrive una lease nel manager se non c'è: la sorveglianza muove stato vero.

        Una lease registrata a mano dal proprietario entra già `ready`, così il
        primo tick può portarla a `running` o terminarla per budget. Se la lease
        esiste già, non viene toccata.
        """
        existing = self._leases.get(lease_id) if self._leases is not None else None
        if existing is not None:
            return existing
        if self._leases is None:
            raise ControlError("nessun lease manager: non c'e' dove iscrivere la lease")
        lease = ComputeLease(
            id=lease_id,
            request_id="req-" + lease_id,
            offer_id="off-" + lease_id,
            provider=provider,
            owner_id=owner_id,
            budget_usd=Decimal(str(budget_usd)),
            expires_at="manuale",
            allowed_operations=("stop", "suspend", "snapshot"),
            state=state,
        )
        self._leases.put(lease)
        return lease

    def register_lease(
        self,
        lease_id: str,
        *,
        hourly_usd: Decimal,
        budget_usd: Decimal,
        deadline: float | None = None,
        idle_timeout: float = 1800.0,
    ) -> WatchedLease:
        """Mette una lease sotto sorveglianza con il suo budget e la sua scadenza."""
        watchdog = Watchdog(
            budget_usd=Decimal(str(budget_usd)),
            deadline=deadline if deadline is not None else float("inf"),
            idle_timeout=idle_timeout,
        )
        watched = WatchedLease(
            lease_id=lease_id,
            watchdog=watchdog,
            cost=CostTracker(hourly_usd=Decimal(str(hourly_usd))),
        )
        with self._lock:
            self._watched[lease_id] = watched
        self._persist_watch(watched)
        return watched

    def _persist_watch(self, watched: WatchedLease) -> None:
        """Rispecchia il costo corrente sullo store, se ce n'è uno."""
        save = getattr(self._store, "save_lease_watch", None)
        if not callable(save):
            return
        try:
            save(
                watched.lease_id,
                hourly_usd=watched.cost.hourly_usd,
                elapsed_hours=watched.cost.elapsed_hours,
            )
        except Exception:  # noqa: BLE001 - la persistenza non blocca la sorveglianza
            pass

    # -- sorveglianza indipendente dal client ---------------------------

    def sweep(self, *, elapsed_hours: float, now: float | None = None) -> dict:
        """Avanza la misura di ogni lease sorvegliata e applica lo stato deciso.

        Non richiede alcun client: chi chiama può essere un job di servizio o lo
        `WatchdogScheduler` di questo stesso servizio. Ritorna l'elenco dei lease
        terminati e sospesi in questo giro.
        """
        terminated: list[str] = []
        suspended: list[str] = []
        with self._lock:
            watched_snapshot = list(self._watched.values())
        for watched in watched_snapshot:
            watched.cost.elapsed_hours = elapsed_hours
            watched.watchdog._now = now if now is not None else time.time()
            self._persist_watch(watched)
            decision = watched.watchdog.check(watched.cost, watched.idle_since)
            if decision == LeaseState.RUNNING:
                # Una lease viva non ancora arrivata a `running` ci arriva ora.
                if self._lease_state(watched.lease_id) in _LIVE_STATES:
                    self._apply(watched.lease_id, LeaseState.RUNNING)
                continue
            if decision == LeaseState.SUSPENDED:
                if self._apply(watched.lease_id, LeaseState.SUSPENDED):
                    suspended.append(watched.lease_id)
                continue
            if self._apply(watched.lease_id, LeaseState.TERMINATION_UNCONFIRMED):
                terminated.append(watched.lease_id)
        result = {"terminated": terminated, "suspended": suspended}
        self._last_sweep = result
        return result

    # -- scheduler del watchdog ------------------------------------------

    def start_watchdog(self, *, interval: float | None = None) -> dict:
        """Avvia il tick autonomo. Idempotente: una sola sorveglianza per servizio."""
        with self._lock:
            if self._scheduler is None:
                self._scheduler = WatchdogScheduler(
                    lambda hours: self.sweep(elapsed_hours=hours),
                    interval=interval if interval is not None else self._tick_seconds,
                )
            scheduler = self._scheduler
        scheduler.start()
        return scheduler.status()

    def stop_watchdog(self) -> None:
        with self._lock:
            scheduler = self._scheduler
        if scheduler is not None:
            scheduler.stop()

    def watchdog_status(self) -> dict:
        with self._lock:
            scheduler = self._scheduler
        if scheduler is None:
            return {
                "running": False,
                "ticks": 0,
                "intervalSeconds": self._tick_seconds,
                "lastError": "",
                "uptimeSeconds": 0.0,
            }
        return scheduler.status()

    def _lease_state(self, lease_id: str) -> LeaseState | None:
        if self._leases is None:
            return None
        lease = self._leases.get(lease_id)
        return lease.state if lease is not None else None

    def _apply(self, lease_id: str, target: LeaseState) -> bool:
        """Porta la lease allo stato deciso seguendo la macchina a stati.

        Se lo stato non è raggiungibile direttamente, percorre gli stati vivi
        intermedi (provisioning → bootstrapping → ready → leased → running)
        invece di forzare la macchina a stati o fallire in silenzio.
        """
        lease = self._leases.get(lease_id)
        if lease is None:
            return False
        route = route_to(lease.state, target)
        if route is None:
            return False
        for step in route:
            try:
                self._leases.transition(lease_id, step)
            except (ContractValidationError, ValueError):
                return False
        return True

    def lease_state(self, lease_id: str) -> LeaseState:
        state = self._lease_state(lease_id)
        return state if state is not None else LeaseState.FAILED

    def billing_state(self, lease_id: str) -> BillingState:
        watched = self._watched.get(lease_id)
        if watched is None:
            return BillingState.NOT_STARTED
        return watched.cost.billing_state

    def _money(self, value: Decimal) -> str:
        """Due decimali sempre: la UI e i preventivi parlano la stessa lingua."""
        return str(Decimal(str(value)).quantize(Decimal("0.01")))

    # -- kill switch ------------------------------------------------------

    def kill_switch(self, *, reason: str) -> dict:
        """Revoca le lease vive, ferma l'automazione e blocca nuove azioni.

        Idempotente: la prima attivazione fissa il motivo, le successive non
        riscrivono la storia.
        """
        if self._kill_reason:
            return self.control_state()["killSwitch"]
        self._kill_reason = reason
        self._persist_kill_switch(reason)
        self._arbiter.pause_for_human(reason)
        revoked: list[str] = []
        for watched in list(self._watched.values()):
            state = self._lease_state(watched.lease_id)
            if state in _LIVE_STATES and self._apply(
                watched.lease_id, LeaseState.SUSPENDED
            ):
                revoked.append(watched.lease_id)
        self._emergency_stop()
        return {
            "active": True,
            "reason": reason,
            "revoked": revoked,
            "automationPaused": True,
        }

    def release_kill_switch(self) -> None:
        """Riabilita l'automazione: solo l'operatore può farlo."""
        self._kill_reason = ""
        self._persist_kill_switch("")
        self._arbiter.resume()
        if self._executor is not None:
            self._executor.reset()

    def _emergency_stop(self) -> None:
        if self._executor is not None:
            self._executor.emergency_stop()

    def automation_paused(self) -> bool:
        return bool(self._kill_reason) or self._arbiter.is_paused()

    def holder(self) -> str:
        """Chi detiene il controllo adesso.

        L'input umano prevale sempre: se è rilevato, il detentore è l'umano,
        anche se l'arbitro non è ancora stato messo esplicitamente in pausa.
        """
        if self._arbiter.secure_desktop_active():
            return "uac"
        if self._arbiter.human_input_detected():
            return "human"
        return self._arbiter.holder

    # -- azioni privilegiate --------------------------------------------

    def authorize_action(self, action) -> tuple[bool, str]:
        """Decide se un'azione desktop può partire. Fail-closed senza gate."""
        if self._kill_reason:
            return False, "kill switch attivo: " + self._kill_reason
        if self._arbiter.should_preempt():
            return False, "controllo umano in corso (" + self._arbiter.holder + ")"
        if self._gate is None:
            return False, "nessun gate di policy disponibile"
        key = permission_key(action.kind.value)
        agent = {"id": action.owner_id, "name": action.owner_id}
        try:
            self._gate.check(agent, key, action.intent)
        except Exception as denied:  # noqa: BLE001 - un rifiuto è un esito
            return False, str(denied)
        return True, ""

    def execute_action(self, action) -> dict:
        """Esegue un'azione sotto supervisione, o la rifiuta con un motivo."""
        if self._executor is None:
            ok, why = self.authorize_action(action)
            if not ok:
                return {
                    "id": action.id,
                    "ok": False,
                    "detail": why,
                    "status": "cancelled",
                }
            raise ControlError("nessun executor configurato")
        if self._kill_reason:
            self._executor.emergency_stop()
        return self._executor.execute(action)

    # -- recovery ed export ---------------------------------------------

    def recover(self, scenario: str, *, state: dict | None = None) -> dict:
        """Riallinea una proiezione dopo un guasto; idempotente per costruzione."""
        outcome = recover(scenario, state=state)
        return {
            "kind": outcome.kind,
            "recovered": outcome.recovered,
            "detail": outcome.detail,
        }

    def export_manifest(self, state: dict) -> dict:
        return self._exporter.export(state)

    # -- proiezione per API e frontend -----------------------------------

    def control_state(self) -> dict:
        """Fotografia completa per il Control Center: nessun segreto, solo stato."""
        with self._lock:
            watched_snapshot = list(self._watched.values())
        leases = [
            watched.as_dict(
                self._leases.get(watched.lease_id) if self._leases is not None else None
            )
            for watched in watched_snapshot
        ]
        return {
            "killSwitch": {
                "active": bool(self._kill_reason),
                "reason": self._kill_reason,
            },
            "holder": self.holder(),
            "automationPaused": self.automation_paused(),
            "leases": leases,
            "residueLeaks": self._residue.leaked(),
            "recovery": [self.recover(kind) for kind in RECOVERY_SCENARIOS],
            "billingStates": sorted({row["billingState"] for row in leases}),
            "watchdog": self.watchdog_status(),
            "lastSweep": self._last_sweep,
            "persistent": self._store is not None,
        }

    def verify_residue(self, lease_id: str, *, provider_check) -> bool:
        """Chiede al provider se restano risorse residue per la lease."""
        return self._residue.scan(provider_check, lease_id)
