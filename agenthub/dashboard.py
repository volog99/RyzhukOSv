"""I dati per la dashboard RyzhukOS: uffici, modelli, governor, workflow e strumenti.

Ogni funzione torna dizionari pronti per JSON, letti dallo stato autorevole (Store,
contratti e cataloghi), mai dalla memoria del processo. Le tendine del frontend
sono popolate da qui, cosi' restano complete anche quando si aggiungono provider,
modelli o tool, senza scrivere codici a mano.
"""

from __future__ import annotations

from typing import Any

from agenthub.capability_registry import ToolClass
from agenthub.contracts.improvement import AutonomyClass
from agenthub.contracts.research import QuarantineState, TrustLevel
from agenthub.contracts.work_order import DataClassification, RiskLevel, WorkOrderStatus
from agenthub.governor_control import GovernorMode, Outcome
from agenthub.model_gateway import (
    CAPABILITY_ALIASES,
    PROVIDERS,
    ROSTER,
    CatalogEntry,
    ModelLifecycle,
)
from agenthub.model_routing import FreePolicy
from agenthub.offices import GOVERNOR_ROLES, OFFICE_PROFILES


def catalog_entry_dict(entry: CatalogEntry) -> dict:
    """Una voce del catalogo modelli, piatta per la pagina."""
    return {
        "id": entry.provider.lower().replace(" ", "-") + "/" + entry.model_id,
        "provider": entry.provider,
        "commercialName": entry.commercial_name,
        "modelId": entry.model_id,
        "capabilities": list(entry.capabilities),
        "contextWindow": entry.context_window,
        "costTier": entry.cost_tier,
        "lifecycle": entry.lifecycle.value,
        "free": entry.free,
        "zdr": entry.zdr,
        "snapshot": entry.snapshot,
    }


def model_roster() -> list[dict]:
    """La rosa iniziale dei modelli (sezione 9.2), senza rete."""
    return [catalog_entry_dict(entry) for entry in ROSTER]


def offices() -> list[dict]:
    """I cinque uffici della struttura aziendale (sezione 6), come dizionari."""
    rows: list[dict] = []
    for office, profile in OFFICE_PROFILES.items():
        rows.append(
            {
                "office": office.value,
                "name": profile.name,
                "mission": profile.mission,
                "lead": profile.lead,
                "reviewer": profile.reviewer,
                "roles": list(profile.roles),
                "responsibilities": list(profile.responsibilities),
                "prompt": profile.prompt,
                "tools": list(profile.tools),
                "inputs": list(profile.inputs),
                "outputs": list(profile.outputs),
                "acceptanceCriteria": list(profile.acceptance_criteria),
                "evidence": list(profile.evidence),
            }
        )
    return rows


# Le tendine: enum e cataloghi, ridotti ai loro valori stabili.


def governor_roles() -> list[str]:
    return list(GOVERNOR_ROLES)


def model_aliases() -> list[str]:
    return list(CAPABILITY_ALIASES)


def risk_levels() -> list[str]:
    return [level.value for level in RiskLevel]


def data_classifications() -> list[str]:
    return [level.value for level in DataClassification]


def free_policies() -> list[str]:
    return [policy.value for policy in FreePolicy]


def autonomy_classes() -> list[str]:
    return [level.value for level in AutonomyClass]


def governor_modes() -> list[str]:
    return [mode.value for mode in GovernorMode]


def outcomes() -> list[str]:
    return [outcome.value for outcome in Outcome]


def tool_classes() -> list[str]:
    return [level.value for level in ToolClass]


def work_order_statuses() -> list[str]:
    return [status.value for status in WorkOrderStatus]


def model_lifecycles() -> list[str]:
    return [state.value for state in ModelLifecycle]


def trust_levels() -> list[str]:
    return [level.value for level in TrustLevel]


def quarantine_states() -> list[str]:
    return [state.value for state in QuarantineState]


def provider_names() -> list[str]:
    return [spec.name for spec in PROVIDERS]


def dashboard_options() -> dict[str, Any]:
    """Tutto cio' che la dashboard mostra nelle tendine, in un colpo solo."""
    return {
        "offices": offices(),
        "governorRoles": governor_roles(),
        "modelAliases": model_aliases(),
        "modelRoster": model_roster(),
        "riskLevels": risk_levels(),
        "dataClassifications": data_classifications(),
        "freePolicies": free_policies(),
        "autonomyClasses": autonomy_classes(),
        "governorModes": governor_modes(),
        "outcomes": outcomes(),
        "toolClasses": tool_classes(),
        "workOrderStatuses": work_order_statuses(),
        "modelLifecycles": model_lifecycles(),
        "trustLevels": trust_levels(),
        "quarantineStates": quarantine_states(),
        "providerNames": provider_names(),
    }
