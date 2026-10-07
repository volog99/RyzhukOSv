"""Facade API del Compute & Desktop Control Center (Task 14).

Un solo punto JSON che aggrega inventario, profili, broker e sessioni, esposto
via route REST. Nessuna nuova fonte di verità: riusa i moduli già costruiti.
"""

from __future__ import annotations

from typing import Any

from ryzhuk_os.action_executor import DesktopActionExecutor
from ryzhuk_os.compute.broker import ComputeBroker
from ryzhuk_os.compute.provider import ProviderRegistry
from ryzhuk_os.human_arbiter import HumanArbiter
from ryzhuk_os.performance.inventory import collect_inventory
from ryzhuk_os.performance.profiles import PROFILES, ProfileKind

# Il registro dei provider di questo processo. Le lease vivono qui e sono
# persistenti se il broker riceve uno store.
_REGISTRY: ProviderRegistry | None = None
_BROKER: ComputeBroker | None = None


def broker(store: Any = None) -> ComputeBroker:
    """Il broker di processo: uno solo, così lease e sorveglianza coincidono."""
    global _REGISTRY, _BROKER
    if _BROKER is None:
        _REGISTRY = ProviderRegistry()
        _BROKER = ComputeBroker(_REGISTRY, store=store)
    return _BROKER


def desktop_executor(
    gate, *, arbiter: HumanArbiter | None = None
) -> DesktopActionExecutor:
    """L'executor reale delle azioni desktop, legato al gate di policy esistente."""
    executor = DesktopActionExecutor(gate=gate, arbiter=arbiter or HumanArbiter())
    return executor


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
