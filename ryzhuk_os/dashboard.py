"""I dati per la dashboard RyzhukOS: uffici, modelli, governor, workflow e strumenti.

Ogni funzione torna dizionari pronti per JSON, letti dallo stato autorevole (Store,
contratti e cataloghi), mai dalla memoria del processo. Le tendine del frontend
sono popolate da qui, cosi' restano complete anche quando si aggiungono provider,
modelli o tool, senza scrivere codici a mano.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ryzhuk_os.capability_registry import ToolClass
from ryzhuk_os.contracts.improvement import AutonomyClass
from ryzhuk_os.contracts.research import QuarantineState, TrustLevel
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    RiskLevel,
    WorkOrderStatus,
)
from ryzhuk_os.governor_control import GovernorMode, Outcome
from ryzhuk_os.model_gateway import (
    CAPABILITY_ALIASES,
    PROVIDERS,
    ROSTER,
    CatalogEntry,
    ModelLifecycle,
)
from ryzhuk_os.model_routing import FreePolicy
from ryzhuk_os.offices import GOVERNOR_ROLES, OFFICE_PROFILES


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
        # "local" quando il modello gira su questo PC (Ollama, T-011a): la
        # scelta del router lo tiene come provider "Ollama" (kind ProviderKind.LOCAL
        # in model_gateway.py, indispensabile perche' resti "pronto" senza
        # chiave), ma la pagina e chi consuma il roster vogliono un modo
        # diretto per riconoscerlo senza conoscere quella mappa.
        "kind": "local" if entry.provider == "Ollama" else "api",
        "warning": entry.warning,
    }


def model_roster(
    installed: list[dict] | None = None,
    capabilities: dict[str, tuple[str, ...]] | None = None,
    vram_gb: float | None = None,
) -> list[dict]:
    """La rosa dei modelli (sezione 9.2) piu' i modelli Ollama installati.

    Con `installed=None` interroga davvero Ollama: spento o irraggiungibile
    non aggiunge nulla e non solleva errori (criterio 7 di T-011a). La stima
    VRAM resta opt-in (`vram_gb`): il chiamante che vuole l'avviso la passa
    esplicitamente, cosi' una GET qualunque non paga il costo di leggere
    l'inventario hardware ad ogni richiesta.
    """
    from ryzhuk_os import local_catalog_sync
    from ryzhuk_os import providers as _providers

    raw = installed if installed is not None else _providers.installed_models_detailed()
    caps = (
        capabilities
        if capabilities is not None
        else local_catalog_sync.load_capabilities()
    )
    local_entries = local_catalog_sync.local_catalog_entries(raw, caps, vram_gb)
    return [catalog_entry_dict(entry) for entry in (*ROSTER, *local_entries)]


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


def staffing(agents: list[dict], credentials: list[dict] | None = None) -> list[dict]:
    """Per ogni ufficio, i ruoli e il modello AI che li copre.

    Un ruolo e' una specifica (sezione 5.5); l'agente e' l'istanza che lo copre.
    Il ruolo dell'agente e' "<ufficio> · <ruolo>": cosi' l'assegnazione si legge
    dallo stato autorevole (gli agenti), senza tabelle in piu'.

    Un agente senza chiave non parla: ``ready`` dice se il ruolo puo' davvero
    lavorare adesso. Ollama gira su questa macchina e non chiede chiavi.
    """
    by_role: dict[str, dict] = {}
    for agent in agents:
        role = (agent.get("role") or "").strip()
        if role:
            by_role[role] = agent
    per_provider: dict[str, list[dict]] = {}
    for credential in credentials or []:
        chiave = str(credential.get("provider") or "").lower()
        per_provider.setdefault(chiave, []).append(credential)
    rows: list[dict] = []
    for office, profile in OFFICE_PROFILES.items():
        roles: list[dict] = []
        for role in profile.roles:
            assigned = by_role.get(profile.name + " · " + role)
            if assigned:
                agent_id = str(assigned.get("id") or "")
                provider = str(assigned.get("provider") or "")
                model = str(assigned.get("model") or "")
                credential_id = str(assigned.get("credentialId") or "")
            else:
                agent_id = provider = model = credential_id = ""
            disponibili = per_provider.get(provider.lower(), []) if provider else []
            label = next(
                (
                    str(chiave.get("label") or "")
                    for chiave in disponibili
                    if chiave.get("id") == credential_id
                ),
                "",
            )
            pronto = bool(agent_id) and (
                provider.lower() == "ollama" or bool(credential_id)
            )
            roles.append(
                {
                    "role": role,
                    "agentId": agent_id,
                    "provider": provider,
                    "model": model,
                    "credentialId": credential_id,
                    "credentialLabel": label,
                    "ready": pronto,
                    "keysAvailable": len(disponibili),
                }
            )
        rows.append(
            {
                "office": office.value,
                "name": profile.name,
                "lead": profile.lead,
                "reviewer": profile.reviewer,
                "roles": roles,
            }
        )
    return rows


def ready_count(rows: list[dict]) -> dict:
    """Quanti ruoli sono davvero pronti a lavorare, per ufficio.

    Un ruolo coperto ma senza chiave non e' pronto: dire il contrario sarebbe
    una bugia comoda.
    """
    return {
        row["office"]: sum(1 for role in row["roles"] if role["ready"]) for row in rows
    }


def credential_for_provider(credentials: list[dict], provider: str) -> str:
    """La chiave da legare a un agente: la prima di quel provider, se c'e'."""
    cercato = (provider or "").lower()
    for credential in credentials:
        if str(credential.get("provider") or "").lower() == cercato:
            return str(credential.get("id") or "")
    return ""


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


OFFICE_DRAFT_FIELDS = (
    "name",
    "mission",
    "lead",
    "reviewer",
    "roles",
    "tools",
    "prompt",
    "inputs",
    "outputs",
    "acceptanceCriteria",
    "evidence",
)


def office_generation_prompt(brief: str, template: dict | None = None) -> str:
    """Il prompt che chiede a un modello di progettare un ufficio completo."""
    base = ""
    if template:
        base = (
            "Parti da questo ufficio esistente come riferimento, adattandolo alla richiesta:\n"
            + json.dumps(template, ensure_ascii=False, indent=2)
            + "\n\n"
        )
    fields = ", ".join('"' + field + '"' for field in OFFICE_DRAFT_FIELDS)
    return (
        "Sei l'architetto organizzativo di RyzhukOS. Progetta un nuovo ufficio della "
        "piattaforma (con lead, reviewer indipendente, ruoli, strumenti, prompt e criteri "
        "di accettazione) a partire da questa richiesta:\n"
        + brief
        + "\n\n"
        + base
        + "Rispondi SOLO con un oggetto JSON valido, senza testo introduttivo o di chiusura, "
        "con esattamente questi campi: "
        + fields
        + ". Il lead e il reviewer devono essere due ruoli diversi, entrambi presenti in roles."
    )


def parse_office_draft(text: str) -> dict | None:
    """Estrae l'oggetto JSON dalla risposta del modello, anche dentro un blocco di codice."""
    cleaned = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1).strip()
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            cleaned = cleaned[start : end + 1]
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    return {
        field: data.get(field, "") for field in OFFICE_DRAFT_FIELDS if field in data
    }


def validate_office_draft(draft: dict) -> tuple[str, ...]:
    """I problemi di una bozza generata: vuoto significa pronta per la promozione.

    Specchia le regole di `OfficeProfile`: lead e reviewer distinti e fra i ruoli,
    campi obbligatori non vuoti, liste di stringhe non vuote, ruoli unici.
    """
    problems: list[str] = []
    for field in ("name", "mission", "lead", "reviewer", "prompt"):
        if not isinstance(draft.get(field), str) or not draft[field].strip():
            problems.append("manca " + field)
    for field in (
        "roles",
        "tools",
        "inputs",
        "outputs",
        "acceptanceCriteria",
        "evidence",
    ):
        values = draft.get(field) or []
        if not isinstance(values, list) or not values:
            problems.append("manca " + field)
            continue
        if not all(isinstance(item, str) and item.strip() for item in values):
            problems.append(field + " deve essere una lista di stringhe non vuote")
    roles = [str(r).strip() for r in (draft.get("roles") or [])]
    lead = (draft.get("lead") or "").strip()
    reviewer = (draft.get("reviewer") or "").strip()
    if len(set(roles)) != len(roles):
        problems.append("i ruoli devono essere unici")
    if lead and roles and lead not in roles:
        problems.append("il lead deve essere fra i ruoli")
    if reviewer and roles and reviewer not in roles:
        problems.append("il reviewer deve essere fra i ruoli")
    if lead and reviewer and lead.lower() == reviewer.lower():
        problems.append("lead e reviewer devono essere ruoli diversi")
    return tuple(problems)
