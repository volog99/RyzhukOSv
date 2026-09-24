"""Facade API del Compute & Desktop Control Center (Task 14).

Un solo punto JSON che aggrega inventario, profili, broker e sessioni, esposto
via route REST. Nessuna nuova fonte di verità: riusa i moduli già costruiti.
"""

from __future__ import annotations

from agenthub.compute.broker import ComputeBroker
from agenthub.compute.provider import ProviderRegistry
from agenthub.performance.inventory import collect_inventory
from agenthub.performance.profiles import PROFILES, ProfileKind


def inventory_state() -> dict:
    return collect_inventory().to_dict()


def profiles_state() -> dict:
    return {
        "profiles": [
            {
                "kind": kind.value,
                "label": PROFILES[kind].label,
                "impact": PROFILES[kind].impact,
                "autoApplicable": PROFILES[kind].applicable,
                "reason": PROFILES[kind].applicability_reason,
            }
            for kind in ProfileKind
        ]
    }


def broker_state(registry: ProviderRegistry) -> dict:
    broker = ComputeBroker(registry)
    return {"backends": broker.discover()}
