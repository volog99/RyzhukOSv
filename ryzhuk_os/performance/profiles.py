"""Profili prestazionali dichiarativi (Task 6).

I profili `Quiet`, `Balanced`, `Coding`, `Inference`, `Training`, `Maximum` sono
modifiche dichiarative con applicabilità (su quali macchine hanno senso), impatto
e reversibilità. Le modifiche BIOS, overclock, undervolt e la disattivazione
delle protezioni restano FUORI dai profili applicabili automaticamente.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ProfileKind(str, Enum):
    QUIET = "quiet"
    BALANCED = "balanced"
    CODING = "coding"
    INFERENCE = "inference"
    TRAINING = "training"
    MAXIMUM = "maximum"


@dataclass(frozen=True)
class ProfileChange:
    """Una modifica dichiarativa: cosa, valore, e se è sicura in automatico."""

    key: str
    value: str
    unsafe: bool = False  # BIOS/overclock/undervolt/disattivazione protezioni
    reversible: bool = True


@dataclass(frozen=True)
class PerformanceProfile:
    kind: ProfileKind
    label: str
    changes: tuple[ProfileChange, ...] = ()
    impact: str = ""
    applicable: bool = True
    applicability_reason: str = ""


PROFILES: dict[ProfileKind, PerformanceProfile] = {
    ProfileKind.QUIET: PerformanceProfile(
        ProfileKind.QUIET,
        "Quiet",
        changes=(ProfileChange("power_mode", "quiet"),),
        impact="bassa rumorosità, prestazioni ridotte",
    ),
    ProfileKind.BALANCED: PerformanceProfile(
        ProfileKind.BALANCED,
        "Balanced",
        changes=(ProfileChange("power_mode", "balanced"),),
        impact="equilibrio predefinito",
    ),
    ProfileKind.CODING: PerformanceProfile(
        ProfileKind.CODING,
        "Coding",
        changes=(ProfileChange("power_mode", "performance"),),
        impact="reattività per compilazione e test",
    ),
    ProfileKind.INFERENCE: PerformanceProfile(
        ProfileKind.INFERENCE,
        "Inference",
        changes=(ProfileChange("gpu_power", "max"),),
        impact="massima VRAM/throughput GPU",
    ),
    ProfileKind.TRAINING: PerformanceProfile(
        ProfileKind.TRAINING,
        "Training",
        changes=(
            ProfileChange("gpu_power", "max"),
            ProfileChange("thermal_limit", "extended"),
        ),
        impact="uso prolungato della GPU",
    ),
    ProfileKind.MAXIMUM: PerformanceProfile(
        ProfileKind.MAXIMUM,
        "Maximum",
        # L'overclock è una modifica NON sicura: resta dichiarata ma non si applica
        # da sola: richiede policy/approvazione e non fa parte dell'automazione.
        changes=(ProfileChange("overclock", "enabled", unsafe=True),),
        impact="massimo assoluto, fuori dall'automazione ordinaria",
        applicable=False,
        applicability_reason="modifica fuori scopo (overclock): richiede approvazione",
    ),
}


def profile(kind: ProfileKind) -> PerformanceProfile:
    return PROFILES[kind]


def safe_changes(profile: PerformanceProfile) -> tuple[ProfileChange, ...]:
    """Le sole modifiche applicabili in automatico (non unsafe, reversibili)."""
    return tuple(c for c in profile.changes if not c.unsafe and c.reversible)


def unsafe_changes(profile: PerformanceProfile) -> tuple[ProfileChange, ...]:
    return tuple(c for c in profile.changes if c.unsafe)
