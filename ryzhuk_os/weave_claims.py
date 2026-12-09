"""Claim semantici con scadenza: prenotazioni flessibili, non lock permanenti.

Idea da weave/crates/weave-cli/src/commands/claim.rs (Apache-2.0), riscritta;
modello dalla SPEC 002 §6. Un claim dice «ho intenzione di cambiare questa
risorsa»: NON dà accesso in scrittura al progetto (quello passa dal gateway e
dalle approvazioni). La scadenza libera i claim degli agenti morti ma non
tocca mai le proposte già registrate (vivono in `weave_ibct`).
"""

from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass, replace
from typing import Callable

OBSERVE = "OBSERVE"
PROPOSE = "PROPOSE"
EDIT_EXCLUSIVE = "EDIT_EXCLUSIVE"
COOPERATIVE = "COOPERATIVE"
REVIEW_ONLY = "REVIEW_ONLY"
MODES = (OBSERVE, PROPOSE, EDIT_EXCLUSIVE, COOPERATIVE, REVIEW_ONLY)

GRANTED = "granted"
QUEUED = "queued"
DEADLOCK = "deadlock"

MAX_TTL_SECONDS = 24 * 3600.0
# Si escludono solo la modifica esclusiva con se' stessa e con la cooperativa.
_CONFLICTS = {
    (EDIT_EXCLUSIVE, EDIT_EXCLUSIVE),
    (EDIT_EXCLUSIVE, COOPERATIVE),
    (COOPERATIVE, EDIT_EXCLUSIVE),
}


class ClaimError(ValueError):
    """Richiesta di claim non valida (messaggio in italiano)."""


def modes_conflict(left: str, right: str) -> bool:
    """Due modalità sulla stessa risorsa si escludono solo se incompatibili."""
    return (left, right) in _CONFLICTS


@dataclass(frozen=True)
class Claim:
    claim_id: str
    resource_id: str
    mode: str
    owner: str
    purpose: str
    base_revision: str
    ttl: float
    priority: int
    dependencies: tuple[str, ...]
    created_at: float
    heartbeat_at: float
    state: str = QUEUED  # granted | queued

    @property
    def expires_at(self) -> float:
        return self.heartbeat_at + self.ttl

    def to_dict(self) -> dict:
        data = {key: getattr(self, key) for key in self.__dataclass_fields__}
        data["dependencies"] = list(self.dependencies)
        data["expires_at"] = self.expires_at
        return data


@dataclass(frozen=True)
class ClaimResult:
    status: str  # granted | queued | deadlock
    claim: Claim | None
    message: str
    cycle: tuple[str, ...] = ()


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ClaimError(f"{label} e' obbligatorio")
    return value.strip()


class ClaimBoard:
    """Lavagna dei claim: coda equa (ordine d'arrivo), scadenze, battito, cicli."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        on_event: Callable[[dict], None] | None = None,
    ) -> None:
        self._clock = clock
        self._on_event = on_event
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self._claims: dict[str, Claim] = {}  # in ordine di arrivo

    def _emit(self, kind: str, claim: Claim, **extra: object) -> None:
        if self._on_event:
            try:
                self._on_event({"event": kind, "claim": claim.to_dict(), **extra})
            except Exception:  # noqa: BLE001 - un registro guasto non ferma scadenze e coda
                pass

    # ---- richieste ----------------------------------------------------
    def request(
        self,
        resource_id: str,
        mode: str,
        owner: str,
        *,
        purpose: str,
        base_revision: str = "",
        ttl: float = 300.0,
        priority: int = 0,
        dependencies: tuple[str, ...] | list[str] = (),
    ) -> ClaimResult:
        resource_id = _text(resource_id, "la risorsa")
        owner = _text(owner, "il proprietario")
        purpose = _text(purpose, "lo scopo")
        if mode not in MODES:
            raise ClaimError("modalita' del claim sconosciuta")
        if (
            isinstance(ttl, bool)
            or not isinstance(ttl, (int, float))
            or not 0 < ttl <= MAX_TTL_SECONDS
        ):
            raise ClaimError("la scadenza del claim e' fra 0 e 24 ore")
        if isinstance(priority, bool) or not isinstance(priority, int):
            raise ClaimError("la priorita' del claim e' un numero intero")
        now = self._clock()
        with self._lock:
            self._expire_locked(now)
            claim = Claim(
                f"claim-{next(self._ids):04d}",
                resource_id,
                mode,
                owner,
                purpose,
                str(base_revision or ""),
                float(ttl),
                priority,
                tuple(str(item) for item in dependencies if str(item).strip()),
                now,
                now,
            )
            self._claims[claim.claim_id] = claim
            if not self._blockers(claim):
                claim = self._set_state(claim, GRANTED)
                self._emit("claim.granted", claim)
                return ClaimResult(GRANTED, claim, "claim concesso")
            cycle = self._cycle_through(owner)
            if cycle:
                del self._claims[claim.claim_id]
                return ClaimResult(
                    DEADLOCK,
                    None,
                    "attesa circolare: la richiesta non e' stata messa in coda",
                    cycle,
                )
            self._emit("claim.queued", claim)
            return ClaimResult(QUEUED, claim, "in coda: la risorsa e' occupata")

    def _set_state(self, claim: Claim, state: str) -> Claim:
        claim = replace(claim, state=state)
        self._claims[claim.claim_id] = claim
        return claim

    # ---- regole di concessione ---------------------------------------
    def _blockers(self, claim: Claim) -> list[Claim]:
        """Claim di altri che impediscono la concessione.

        Coda equa: contano i claim in conflitto arrivati prima (concessi o in
        attesa) e quelli già concessi.
        """
        blockers: list[Claim] = []
        earlier = True
        for other in self._claims.values():
            if other.claim_id == claim.claim_id:
                earlier = False
                continue
            if other.owner == claim.owner or other.resource_id != claim.resource_id:
                continue
            if modes_conflict(claim.mode, other.mode) and (earlier or other.state == GRANTED):
                blockers.append(other)
        return blockers

    def _promote(self) -> None:
        """Dopo un rilascio, concede in ordine d'arrivo chi ora può passare."""
        for claim in list(self._claims.values()):
            if claim.state == QUEUED and not self._blockers(claim):
                granted = self._set_state(claim, GRANTED)
                self._emit("claim.granted", granted, promoted=True)

    # ---- ciclo di vita -------------------------------------------------
    def heartbeat(self, claim_id: str, owner: str) -> Claim:
        with self._lock:
            self._expire_locked(self._clock())
            claim = replace(self._owned(claim_id, owner), heartbeat_at=self._clock())
            self._claims[claim_id] = claim
            return claim

    def release(self, claim_id: str, owner: str) -> Claim:
        with self._lock:
            claim = self._owned(claim_id, owner)
            del self._claims[claim_id]
            self._emit("claim.released", claim)
            self._promote()
            return claim

    def reassign(self, claim_id: str, new_owner: str, *, by: str) -> Claim:
        """L'utente riassegna: il claim passa ad altri, il lavoro registrato resta."""
        new_owner = _text(new_owner, "il nuovo proprietario")
        by = _text(by, "chi riassegna")
        with self._lock:
            self._expire_locked(self._clock())
            claim = self._claims.get(claim_id)
            if claim is None:
                raise ClaimError("claim inesistente o gia' scaduto")
            claim = replace(claim, owner=new_owner, heartbeat_at=self._clock())
            self._claims[claim_id] = claim
            self._emit("claim.reassigned", claim, by=by)
            self._promote()
            return claim

    def expire(self) -> list[str]:
        """Libera i claim senza battito entro la scadenza. Ritorna gli id."""
        with self._lock:
            return self._expire_locked(self._clock())

    def _expire_locked(self, now: float) -> list[str]:
        gone = [c for c in self._claims.values() if c.expires_at <= now]
        for claim in gone:
            del self._claims[claim.claim_id]
            self._emit("claim.expired", claim)
        if gone:
            self._promote()
        return [claim.claim_id for claim in gone]

    def _owned(self, claim_id: str, owner: str) -> Claim:
        claim = self._claims.get(claim_id)
        if claim is None:
            raise ClaimError("claim inesistente o gia' scaduto")
        if claim.owner != owner:
            raise ClaimError("il claim appartiene a un altro agente")
        return claim

    # ---- lettura -------------------------------------------------------
    def claims(self, resource_id: str | None = None) -> list[Claim]:
        with self._lock:
            self._expire_locked(self._clock())
            return [c for c in self._claims.values() if resource_id in (None, c.resource_id)]

    # ---- attese circolari ---------------------------------------------
    def _wait_graph(self) -> dict[str, set[str]]:
        graph: dict[str, set[str]] = {}
        for claim in self._claims.values():
            if claim.state == QUEUED:
                owners = {b.owner for b in self._blockers(claim)}
                graph.setdefault(claim.owner, set()).update(owners)
        return graph

    def _cycle_through(self, start: str) -> tuple[str, ...]:
        graph = self._wait_graph()
        path: list[str] = []

        def walk(node: str) -> tuple[str, ...]:
            if node == start and path:
                return tuple(path)
            if node in path:
                return ()
            path.append(node)
            for nxt in sorted(graph.get(node, ())):
                found = walk(nxt)
                if found:
                    return found
            path.pop()
            return ()

        return walk(start)

    def find_deadlocks(self) -> list[tuple[str, ...]]:
        """Cicli di attesa fra proprietari (vuoto se non ce ne sono)."""
        with self._lock:
            return [c for c in (self._cycle_through(o) for o in sorted(self._wait_graph())) if c]
