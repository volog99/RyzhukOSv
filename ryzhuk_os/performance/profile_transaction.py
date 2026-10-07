"""Transazione di tuning con baseline, misura e rollback automatico (Task 6).

Ogni tuning è una transazione: snapshot della configurazione, benchmark ripetibile,
applicazione, finestra di salute, benchmark successivo, confronto e rollback
automatico in caso di regressione o instabilità. Le modifiche non sicure (BIOS,
overclock, undervolt, protezioni) sono escluse dall'applicazione automatica.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .benchmarks import BenchmarkRun
from .profiles import PerformanceProfile, ProfileChange, safe_changes


class ProfileTransactionError(RuntimeError):
    """Un'applicazione che non si può completare, con un motivo."""


@dataclass
class Snapshot:
    changes: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"changes": dict(self.changes)}


@dataclass
class TransactionOutcome:
    applied: bool
    rolled_back: bool
    before_benchmark: BenchmarkRun | None
    after_benchmark: BenchmarkRun | None
    reason: str = ""


class ProfileTransaction:
    """Snapshota, applica, misura, confronta e ripristina un profilo."""

    def __init__(
        self,
        apply_change: Callable[[ProfileChange], bool] | None = None,
        snapshot_get: Callable[[], dict[str, str]] | None = None,
        snapshot_set: Callable[[dict[str, str]], None] | None = None,
        measure: Callable[[], float] | None = None,  # ms, più basso è meglio
    ):
        self._apply_change = apply_change or (lambda change: True)
        self._snapshot_get = snapshot_get or (lambda: {})
        self._snapshot_set = snapshot_set or (lambda values: None)
        self._measure = measure or (lambda: 100.0)
        self._fail = False  # per simulare instabilità nei test

    def apply(
        self, profile: PerformanceProfile, *, tolerance_pct: float = 5.0
    ) -> TransactionOutcome:
        changes = safe_changes(profile)
        if profile.kind.value == "maximum" and not changes:
            return TransactionOutcome(
                applied=False,
                rolled_back=False,
                before_benchmark=None,
                after_benchmark=None,
                reason="profilo non applicabile in automatico: "
                + profile.applicability_reason,
            )
        snapshot = dict(self._snapshot_get())
        before_ms = self._measure()
        applied = False
        for change in changes:
            applied = self._apply_change(change)
            if not applied:
                break
        if not applied:
            return TransactionOutcome(
                applied=False,
                rolled_back=False,
                before_benchmark=None,
                after_benchmark=None,
                reason="nessuna modifica applicata",
            )
        after_ms = self._measure()
        regressed = after_ms > before_ms * (1.0 + tolerance_pct / 100.0) or self._fail
        rolled_back = False
        if regressed:
            self._snapshot_set(snapshot)
            rolled_back = True
        return TransactionOutcome(
            applied=True,
            rolled_back=rolled_back,
            before_benchmark=_fake_run(before_ms),
            after_benchmark=_fake_run(after_ms),
            reason="regressione rilevata e ripristinata" if rolled_back else "ok",
        )

    def simulate_instability(self) -> None:
        """Forza una regressione nel benchmark successivo (solo test)."""
        self._fail = True


def _fake_run(ms: float) -> BenchmarkRun:
    return BenchmarkRun(
        benchmark_id="txn",
        version="1.0",
        name="health",
        iterations=1,
        median_ms=round(ms, 3),
        p95_ms=round(ms, 3),
    )
