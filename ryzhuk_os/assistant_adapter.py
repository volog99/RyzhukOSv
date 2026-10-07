"""L'adattatore Ryzhuk OS -> Ryzhuk Assistant (T-017/AS-5, RFC-008 §3.2/§5).

Direzione opposta al proxy di T-013/T-014 (`assistant_proxy.py`, che inoltra
dal pannello browser verso il servizio .NET separato): qui e' l'Assistant
Service a osservare, usare e comandare Ryzhuk OS. Nessuna logica
dell'assistente vive qui (stesso principio di ADR-077 applicato al verso
opposto): questo modulo espone solo funzioni pure che leggono o scrivono nei
registri REALI di Ryzhuk OS gia' esistenti (uffici, flussi, compiti, tool,
modelli, governor, registro firmato, Owner Inbox) - non ne inventa di nuovi.

Le rotte HTTP vivono in `server.py` (sezione dedicata); qui sta solo la logica
di dominio, cosi' e' testabile senza un server reale in ascolto."""

from __future__ import annotations

import datetime as dt
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema

from . import (
    assistant_proxy,
    cost_governor,
    local_team,
    memory_curator,
    permissions,
    pricing,
    providers,
)
from .contracts.common import ContractValidationError
from .governor_control import AutonomyClass, GovernanceState, GovernorMode, mode_for
from .health import HealthCheck, summarize
from .owner_inbox import InboxItem

PROTOCOL = "rz.integration.peer"
PROTOCOL_VERSION = "1.0"

# Ogni rotta dell'adattatore vive sotto questo prefisso: `server.py` lo usa
# per riconoscerle PRIMA dell'autenticazione normale (token/sessione del
# pannello), perche' qui l'autenticazione e' un'altra (token peer, Bearer).
ASSISTANT_ADAPTER_PREFIX = "/api/assistant-adapter/v1/"

ROOT = Path(__file__).resolve().parents[1]
PEER_TOKEN_FILE = ROOT / "data" / "assistant_peer_token.txt"

# Copia locale dello schema canonico (revisione Director, decisione 2): il
# file vero vive nel repository del sito (`schemas/contracts/README.md` dice
# dove); questa copia esiste perche' il processo non deve dipendere da un
# percorso fuori dal proprio albero per validare a runtime.
EVENT_ENVELOPE_SCHEMA_PATH = (
    ROOT / "schemas" / "contracts" / "event-envelope.schema.json"
)


def _load_event_envelope_schema() -> dict:
    return json.loads(EVENT_ENVELOPE_SCHEMA_PATH.read_text(encoding="utf-8"))


EVENT_ENVELOPE_SCHEMA = _load_event_envelope_schema()

# Le 3 origini di ogni azione (rz.data.action_origin, RFC-008 D2). Solo queste
# 3: nessun'altra stringa e' un'origine valida.
ORIGIN_TYPES = ("owner_command", "self_initiative", "untrusted_content")

ORIGIN_TYPE_HEADER = "X-Ryzhuk-Origin-Type"
ORIGIN_CHANNEL_HEADER = "X-Ryzhuk-Origin-Channel"
ORIGIN_COMMAND_ID_HEADER = "X-Ryzhuk-Origin-Command-Id"

# Capacita' esposte dall'adattatore (GET /identity): un elenco fisso, cosi' un
# Assistant Service piu' vecchio sa subito cosa aspettarsi da questa versione.
CAPABILITIES = ("state", "graph", "tasks", "proposals", "audit", "events")

# Classe di autonomia usata come base per calcolare la modalita' del Governor
# riportata da GET /state (nessuno stato "classe corrente" e' persistito
# altrove nel codice: G1, la piu' permissiva delle classi non-critiche, e'
# quella che varia davvero con la salute dell'infrastruttura - G0 e G4
# resterebbero sempre "observer" a prescindere, il che non direbbe nulla).
_BASELINE_AUTONOMY = AutonomyClass.SAFE_OPTIMIZATION


class MissingOrigin(ContractValidationError):
    """Manca una delle 3 intestazioni di origine, o il tipo non e' valido."""


class UntrustedOrigin(ContractValidationError):
    """`untrusted_content` su una rotta che scrive: mai un ordine (D2)."""


@dataclass(frozen=True)
class Origin:
    type: str
    channel: str
    command_id: str


def parse_origin(headers: Any) -> Origin:
    """Le 3 intestazioni obbligatorie di origine (D2), o solleva `MissingOrigin`.

    Chiamata solo dalle rotte che scrivono: le rotte di sola lettura
    (identity/state/graph/events) non hanno origine da dichiarare."""
    origin_type = (headers.get(ORIGIN_TYPE_HEADER) or "").strip()
    channel = (headers.get(ORIGIN_CHANNEL_HEADER) or "").strip()
    command_id = (headers.get(ORIGIN_COMMAND_ID_HEADER) or "").strip()
    if not origin_type or not channel or not command_id:
        raise MissingOrigin(
            "servono "
            + ORIGIN_TYPE_HEADER
            + ", "
            + ORIGIN_CHANNEL_HEADER
            + " e "
            + ORIGIN_COMMAND_ID_HEADER
        )
    if origin_type not in ORIGIN_TYPES:
        raise MissingOrigin("origine sconosciuta: " + origin_type)
    return Origin(type=origin_type, channel=channel, command_id=command_id)


def guard_not_untrusted(origin: Origin) -> None:
    """`untrusted_content` non produce mai un'azione (D2): solo una proposta,
    mai un ordine - sulle rotte dell'adattatore diventa sempre 403."""
    if origin.type == "untrusted_content":
        raise UntrustedOrigin(
            "untrusted_content non puo' mai agire direttamente: solo una proposta"
        )


# ---------------------------------------------------------------- token peer


def load_peer_token(path: Path) -> str:
    """Il token peer a quel file: lo crea (32 byte casuali, base64url) se manca.

    Funzione pura sul percorso passato, cosi' e' testabile senza toccare i
    dati veri del progetto - il modulo la richiama una volta sola all'avvio,
    sul percorso di default (`PEER_TOKEN_FILE`)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    path.write_text(token, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


PEER_TOKEN = load_peer_token(PEER_TOKEN_FILE)
# Specchiato subito nella cartella dati dell'Assistant, se e' configurata: un
# ambiente senza Assistant installato (dev, CI) non deve fallire per questo.
try:
    assistant_proxy.write_peer_token_for_assistant(PEER_TOKEN)
except OSError:
    pass


def verify_bearer(header_value: str) -> bool:
    """Il token peer nell'intestazione `Authorization: Bearer <token>`?

    Confronto a tempo costante (`hmac.compare_digest`): mai un confronto `==`
    su un segreto. Il token di sessione del browser (`X-Hub-Token`) non vale
    mai qui, nemmeno se coincidesse per caso - questa funzione non lo guarda
    nemmeno, guarda solo `Authorization`."""
    prefix = "Bearer "
    if not header_value.startswith(prefix):
        return False
    presented = header_value[len(prefix) :].strip()
    if not presented:
        return False
    return hmac.compare_digest(presented, PEER_TOKEN)


# -------------------------------------------------------------- emergenza
#
# Revisione del Director (decisione 1): il 423 deve riflettere l'emergenza
# REALE di Ryzhuk OS, non un'istanza privata dell'adattatore che nessun altro
# controllo puo' mai attivare da solo (l'`_AllowAllBroker`/`_EMERGENCY` di
# prima non erano mai collegati a nulla di vero). Qui si leggono i controlli
# che ESISTONO GIA' e che il pannello reale usa - nessuno stato secondo.
#
# Verificato (T-017, revisione): `emergency.py` (`EmergencyController`) non ha
# un'istanza condivisa usata dal resto dell'applicazione - solo l'adattatore
# ne creava una privata, ora eliminata; e l'`_emergency_stop` privato di
# `action_executor.DesktopActionExecutor` non ha un getter pubblico ed e'
# sempre e solo attivato da `compute.control.ControlService` (mai in modo
# indipendente) - controllarlo equivarrebbe a controllare due volte lo stesso
# segnale (`computeKillSwitch` sotto). Per questo compaiono qui sotto come
# indicatori "non interrogabili" (`active=None` con motivo), mai inventati a
# `True`/`False`.


def emergency_indicators(store: Any, compute_control: Any) -> dict[str, dict[str, Any]]:
    """Ogni indicatore di emergenza reale che le scritture dell'adattatore
    rispettano: `active` e' un booleano solo quando esiste uno stato
    interrogabile davvero a sostegno; altrimenti None con `reason`."""
    return {
        "securityKillSwitch": {"active": bool(store.security.active())},
        "computeKillSwitch": {
            "active": bool(compute_control.control_state()["killSwitch"]["active"])
        },
        "actionExecutorEmergencyStop": {
            "active": None,
            "reason": (
                "nessuno stato pubblico interrogabile su DesktopActionExecutor: "
                "il suo arresto d'emergenza e' sempre e solo un riflesso di "
                "computeKillSwitch, mai attivato in modo indipendente"
            ),
        },
        "emergencyModuleWriteBlock": {
            "active": None,
            "reason": (
                "emergency.py (EmergencyController) non ha un'istanza condivisa "
                "usata dall'applicazione: nessuno stato reale da leggere"
            ),
        },
    }


def writes_blocked(store: Any, compute_control: Any) -> bool:
    """Vero se UNO QUALSIASI dei controlli di emergenza REALI e' attivo (D1)."""
    return any(
        bool(indicator["active"])
        for indicator in emergency_indicators(store, compute_control).values()
    )


# ------------------------------------------------------------------ identity


def identity(version: str) -> dict:
    """La peer card di GET /identity: protocollo, versione, capacita' esposte."""
    return {
        "protocol": PROTOCOL,
        "protocolVersion": PROTOCOL_VERSION,
        "ryzhukOsVersion": version,
        "capabilities": list(CAPABILITIES),
    }


# --------------------------------------------------------------------- stato


def _governance_state(store: Any) -> GovernanceState:
    """I 3 segnali reali da cui dipende il degrado automatico del Governor.

    `mode_for()` (gia' testato in `governor_control.py`, non duplicato qui)
    fa il resto: se uno solo di questi manca, la modalita' riportata e'
    sempre `observer`, a prescindere dalla classe di autonomia di base."""
    ledger_ok = True
    try:
        ledger_ok = bool(store.ledger.verify().get("ok"))
    except (
        Exception
    ):  # noqa: BLE001 - un registro illeggibile e' un degrado, non un crash
        ledger_ok = False
    telemetry_ok = bool(store.recent_messages(1))
    # il verificatore (selfedit.run_tests) e' codice in-process, sempre
    # presente
    verifier_ok = True
    return GovernanceState(
        telemetry_ok=telemetry_ok, ledger_ok=ledger_ok, verifier_ok=verifier_ok
    )


def governor_mode(store: Any) -> GovernorMode:
    """La modalita' del Governor riportata da GET /state (vedi `_governance_state`)."""
    return mode_for(_BASELINE_AUTONOMY, _governance_state(store))


def governor_modes_by_class(store: Any) -> dict[str, str]:
    """«Modalita' per classe» (D3): la modalita' risultante di `mode_for()` per
    ciascuna delle 5 classi G0-G4, con gli STESSI segnali reali di
    `_governance_state()` - non un valore fisso. G0 (`OBSERVATION`) e G4
    (`CRITICAL_ACTION`) restano sempre `observer` per come `MODE_BY_AUTONOMY`
    li definisce: riportarli comunque, invece di ometterli, mostra che non
    dipendono dalla salute dell'infrastruttura, a differenza di G1-G3."""
    state = _governance_state(store)
    return {cls.value: mode_for(cls, state).value for cls in AutonomyClass}


def core_health_checks(
    store: Any, mode: GovernorMode, tool_summary: dict, blocked: bool
) -> list[HealthCheck]:
    """I controlli di salute di base di Ryzhuk OS, gia' misurabili da registri
    locali. Un solo punto: li usano sia `state_summary` sia `GET /api/health`."""
    return [
        HealthCheck(
            "registro_firmato", "healthy" if _last_ledger_ok(store) else "degraded"
        ),
        HealthCheck(
            "governor",
            (
                "healthy"
                if mode in (GovernorMode.AUTONOMOUS, GovernorMode.SANDBOX)
                else "degraded"
            ),
        ),
        HealthCheck(
            "tool", "degraded" if tool_summary.get("breakerOpen") else "healthy"
        ),
        HealthCheck("emergenza", "unavailable" if blocked else "healthy"),
    ]


def state_summary(store: Any, version: str, compute_control: Any) -> dict:
    """Il riepilogo reale di GET /state: salute, versione, Governor, uffici,
    flussi, modelli, tool, task attivi - tutto da registri gia' esistenti."""
    from . import dashboard  # importazione tardiva: evita un giro con server.py

    mode = governor_mode(store)
    governance = _governance_state(store)
    emergency = emergency_indicators(store, compute_control)
    blocked = any(bool(indicator["active"]) for indicator in emergency.values())
    tasks = store.tasks()
    active_tasks = sum(1 for task in tasks if task.get("state") != "fatta")
    workflows = store.workflows()
    tool_summary = store.tools.summary()
    staffing_rows = dashboard.staffing(store.agents(), store.credentials())
    checks = core_health_checks(store, mode, tool_summary, blocked)
    return {
        "ryzhukOsVersion": version,
        "health": summarize(checks),
        "governorMode": mode.value,
        "governorSignals": {
            "telemetryOk": governance.telemetry_ok,
            "ledgerOk": governance.ledger_ok,
            "verifierOk": governance.verifier_ok,
            "verifierReason": (
                "selfedit.run_tests e' codice in-process, sempre presente in questo processo"
            ),
        },
        "governorModeByClass": governor_modes_by_class(store),
        "emergency": {"writesBlocked": blocked, "indicators": emergency},
        "offices": {
            "count": len(dashboard.offices()),
            "staffedRoles": dashboard.ready_count(staffing_rows),
        },
        "workflows": {"count": len(workflows)},
        "models": {
            "agentsConfigured": len(
                {(a.get("provider"), a.get("model")) for a in store.agents()}
            ),
        },
        "tools": tool_summary,
        "tasks": {"active": active_tasks, "total": len(tasks)},
        "mock": False,
    }


def _last_ledger_ok(store: Any) -> bool:
    try:
        return bool(store.ledger.verify().get("ok"))
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------- grafo

_TASK_STATUS = {
    "da fare": "idle",
    "in corso": "running",
    "bloccata": "blocked",
    "fatta": "idle",
}


def build_graph(store: Any, version: str) -> dict:
    """Nodi e archi (`rz.data.neural_core_node`/`edge`) da registri reali.

    Nessun dato inventato: ogni nodo viene da una riga vera di uno store
    esistente (uffici, tool, agenti, flussi, task, memoria, MCP). `mock` e'
    sempre `false` (D9): questo processo, se risponde, e' per definizione la
    fonte reale di se stesso."""
    from . import dashboard  # importazione tardiva: evita un giro con server.py

    nodes: list[dict] = []
    edges: list[dict] = []

    def add_node(**fields: Any) -> None:
        fields.setdefault("mock", False)
        nodes.append(fields)

    def add_edge(
        edge_id: str, edge_type: str, source: str, target: str, **fields: Any
    ) -> None:
        fields.setdefault("mock", False)
        edges.append(
            {
                "id": edge_id,
                "type": edge_type,
                "source": source,
                "target": target,
                **fields,
            }
        )

    mode = governor_mode(store)
    add_node(
        id="ryzhuk_os",
        type="ryzhuk_os",
        label="Ryzhuk OS v" + version,
        owner="ryzhuk_os",
        status="online",
    )
    add_node(
        id="governor",
        type="governor",
        label="Governor (" + mode.value + ")",
        owner="ryzhuk_os",
        status=(
            "running"
            if mode in (GovernorMode.AUTONOMOUS, GovernorMode.SANDBOX)
            else "idle"
        ),
    )
    add_edge("ryzhuk_os->governor", "controls", "ryzhuk_os", "governor")

    for office in dashboard.offices():
        office_id = "office:" + office["office"]
        add_node(
            id=office_id,
            type="ryzhuk_os_module",
            label=office["name"],
            owner="ryzhuk_os",
            status="idle",
        )
        add_edge("ryzhuk_os->" + office_id, "controls", "ryzhuk_os", office_id)

    for row in store.tools.status():
        tool_id = "tool:" + row["name"]
        quarantined = row["toolClass"] == "quarantine"
        add_node(
            id=tool_id,
            type="tool",
            label=row["name"],
            owner="ryzhuk_os",
            status="blocked" if (quarantined or row["breakerOpen"]) else "idle",
            risk_level=_risk_level(row.get("riskClass", "")),
        )
        if quarantined or row["breakerOpen"]:
            add_edge("ryzhuk_os->" + tool_id, "blocked_by_policy", tool_id, "ryzhuk_os")

    seen_models: set[tuple[str, str]] = set()
    for agent in store.agents():
        agent_id = "agent:" + agent["id"]
        add_node(
            id=agent_id,
            type="agent",
            label=agent.get("name") or agent["id"],
            owner="ryzhuk_os",
            status="idle",
        )
        provider, model = agent.get("provider") or "", agent.get("model") or ""
        if provider and model and (provider, model) not in seen_models:
            seen_models.add((provider, model))
            model_id = "model:" + provider + ":" + model
            add_node(
                id=model_id, type="model", label=model, owner="ryzhuk_os", status="idle"
            )
        if provider and model:
            add_edge(
                agent_id + "->model",
                "uses_model",
                agent_id,
                "model:" + provider + ":" + model,
            )

    for workflow in store.workflows():
        workflow_id = "workflow:" + workflow["id"]
        add_node(
            id=workflow_id,
            type="workflow",
            label=workflow["name"],
            owner="ryzhuk_os",
            status="idle",
        )
        for graph_node in (workflow.get("graph") or {}).get("nodes") or []:
            if graph_node.get("type") == "agent" and graph_node.get("agentId"):
                add_edge(
                    workflow_id + "->agent:" + graph_node["agentId"],
                    "depends_on",
                    workflow_id,
                    "agent:" + graph_node["agentId"],
                )

    for task in store.tasks():
        if task["state"] == "fatta":
            continue
        task_id = "task:" + task["id"]
        add_node(
            id=task_id,
            type="task",
            label=task["title"],
            owner="ryzhuk_os",
            status=_TASK_STATUS.get(task["state"], "idle"),
        )
        office_tag = _office_tag(task.get("detail") or "")
        if office_tag:
            add_edge(
                "office:" + office_tag + "->" + task_id,
                "executes_task",
                "office:" + office_tag,
                task_id,
            )

    add_node(
        id="memory:hierarchical",
        type="memory",
        label="Hierarchical Memory",
        owner="ryzhuk_os",
        status="idle",
    )
    add_edge("ryzhuk_os->memory", "controls", "ryzhuk_os", "memory:hierarchical")

    add_node(
        id="mcp_server:ryzhuk_os",
        type="mcp_server",
        label="Ryzhuk OS MCP Gateway",
        owner="ryzhuk_os",
        status="online",
    )
    add_edge("ryzhuk_os->mcp_server", "controls", "ryzhuk_os", "mcp_server:ryzhuk_os")

    return {"nodes": nodes, "edges": edges}


def _risk_level(risk_class: str) -> str:
    return risk_class if risk_class in ("low", "medium", "high", "critical") else "low"


def _office_tag(detail: str) -> str:
    """Il tag `[office]` che `create_task` scrive in testa al dettaglio."""
    if detail.startswith("["):
        end = detail.find("]")
        if end > 0:
            return detail[1:end]
    return ""


# --------------------------------------------------------------------- task


def create_task(store: Any, office: str, title: str, detail: str = "") -> dict:
    """Crea un task per un ufficio tramite l'API esistente (`store.add_task`).

    L'ufficio deve essere uno dei 5 reali (`dashboard.offices()`): nessun task
    "per un ufficio" fantasma. Il tag `[office]` in testa al dettaglio e' cio'
    che lega poi il task all'ufficio nel grafo (`_office_tag`)."""
    from . import dashboard  # importazione tardiva: evita un giro con server.py

    profile = next(
        (item for item in dashboard.offices() if item["office"] == office), None
    )
    if profile is None:
        raise ContractValidationError("ufficio sconosciuto: " + office)
    tagged_detail = "[" + office + "] " + detail if detail else "[" + office + "]"
    task = store.add_task(
        title,
        tagged_detail,
        owner_name=profile["name"] + " · " + profile["lead"],
        author="ryzhuk-assistant",
    )
    store.note_action(
        "compito",
        "fatto",
        {"id": "ryzhuk-assistant", "name": "Ryzhuk Assistant"},
        "aperto per " + profile["name"] + ": " + task["title"],
        task["id"],
    )
    return task


def queue_task_for_approval(
    inbox_enqueue: Any, office: str, title: str, detail: str
) -> dict:
    """`self_initiative` su /tasks: una voce dell'Owner Inbox, non l'esecuzione.

    `inbox_enqueue` e' `cognitive_service.SERVICE.enqueue` (o compatibile):
    l'adattatore non tiene una seconda coda di approvazioni, riusa quella
    gia' pronta per il pannello (owner_inbox.py)."""
    item = InboxItem(
        id="assistant-task-" + secrets.token_hex(8),
        kind="approval",
        resource_ref="assistant_adapter/tasks",
        detail=("[" + office + "] " if office else "")
        + title
        + ((": " + detail) if detail else ""),
    )
    return inbox_enqueue(item)


# ---------------------------------------------------------------- proposte


def create_proposal(
    editor: Any,
    agent_name: str,
    relative: str,
    search: str,
    replace: str,
    why: str = "",
    occorrenze: int = 1,
) -> dict:
    """Una proposta di miglioramento via `selfedit.Editor.propose` - MAI applicata
    qui (§2 requisito): applicarla resta un'azione separata del proprietario,
    dietro le rotte gia' esistenti (`/api/proposals/<id>/apply`)."""
    return editor.propose(
        {"id": "ryzhuk-assistant", "name": agent_name or "Ryzhuk Assistant"},
        relative,
        search,
        replace,
        why=why,
        occorrenze=occorrenze,
    )


# --------------------------------------------------------- memoria condivisa
#
# T-018b3a (decisione del Director, vincolante): l'assistente, tramite
# l'Adapter, puo' SOLO cercare (in lettura, con le ACL di un attore dedicato,
# mai come proprietario) e proporre ricordi - ogni proposta passa SEMPRE dal
# Memory Curator (`memory_curator.py`), mai una scrittura diretta da qui.
# Nessuna rotta dell'Adapter espone patch/delete/decide (T-018b3b, pannello).

# L'attore con cui l'Adapter legge la memoria condivisa (RFC-009 SS3.1): un id
# dedicato, ruolo NON tra `OWNER_ROLES` (`hierarchical_memory.can_read`) - vede
# quindi project/office/mission come ogni utente autenticato, il proprio
# livello agent/personal/temporary (scope_id == questo id), MAI `system` e MAI
# un livello personal/agent altrui. Nessun bypass di `can_read`: e' lo stesso
# ACL che vedrebbe un utente qualunque con questo id.
MEMORY_SEARCH_ACTOR = {"id": "ryzhuk-assistant", "role": "agent"}

# Un ricordo `sensitivity=secret` non esce MAI in chiaro verso l'assistente
# (§2 requisito): la ricerca lo segnala ma sostituisce il testo con questa
# maschera, come fa gia' `memory_curator.ReviewQueue.to_public` per un
# segreto in coda.
SECRET_TEXT_MASK = "[segreto — nascosto dall'Adapter, mai in chiaro all'assistente]"


def search_shared_memory(
    store: Any,
    query: str,
    levels: list[str] | None = None,
    status: str | None = None,
    limit: int = 20,
) -> list[dict]:
    """`GET /memory/search` dell'Adapter: stessa `HierarchicalMemory.search`
    della rotta del pannello, ma con l'attore fisso `MEMORY_SEARCH_ACTOR` (mai
    l'attore che chiama davvero, che per le rotte dell'Adapter e' sempre None -
    `server._dispatch` azzera `_ctx.user` su questo prefisso) e con ogni
    ricordo `secret` mascherato prima di lasciare questo processo."""
    results = []
    for hit in store.shared_memory.search(
        MEMORY_SEARCH_ACTOR, query, levels=levels, status=status, limit=limit
    ):
        text = hit["text"]
        if hit.get("sensitivity") == "secret":
            text = SECRET_TEXT_MASK
        results.append(
            {
                "id": hit["id"],
                "level": hit["level"],
                "scopeId": hit["scopeId"],
                "title": hit["title"],
                "text": text,
                "status": hit["status"],
                "sensitivity": hit["sensitivity"],
                "score": hit["score"],
            }
        )
    return results


def propose_shared_memories(
    candidates: list[dict],
    sources: memory_curator.CuratorSources,
    actor: dict,
    queue: "memory_curator.ReviewQueue",
    origin_type: str,
) -> dict:
    """`POST /memory/propose` dell'Adapter: SEMPRE la pipeline del curatore
    (mai una scrittura diretta, §2 requisito) - `force_review=True` solo per
    `self_initiative` (ADR-079: l'iniziativa dell'assistente chiede sempre
    conferma, anche di un candidato che il curatore salverebbe subito);
    `owner_command` decide normalmente (un segreto va comunque in coda, regola
    1 del curatore, invariata). `untrusted_content` non arriva qui: lo
    respinge gia' `guard_not_untrusted` in `_adapter_guard` (D2)."""
    return memory_curator.curate_candidates(
        candidates,
        sources,
        actor,
        queue,
        force_review=(origin_type == "self_initiative"),
    )


# ----------------------------------------------------- sincronizzazione permessi
#
# RFC-008 §5, ultimo paragrafo (decisione del Director): «i registri restano
# due. permissions.py governa gli agenti interni di Ryzhuk OS; l'assistente vi
# e' registrato come agente ryzhuk-assistant e l'adattatore sincronizza i suoi
# livelli dalla matrice qui sopra, mai piu' permissivi». Questa sezione applica
# la matrice a 19 permessi dell'Assistant (RFC-008 D8) ai livelli dell'agente
# `ryzhuk-assistant` in `permissions.py` (`permissions.set_assistant_levels`),
# SEMPRE il minimo fra quanto la matrice chiede e quanto l'agente ha gia' -
# un'azione dell'assistente dentro Ryzhuk OS passa cosi' due controlli: la sua
# matrice e quello di Ryzhuk OS.

# I 19 permessi validi della matrice (RFC-008 D8, §5): nessun'altra stringa lo
# e'. Un permesso fuori da questo insieme e' "sconosciuto" (400, mai concesso).
ASSISTANT_PERMISSIONS = frozenset(
    {
        "read_files",
        "write_files",
        "delete_files",
        "execute_commands",
        "network_access",
        "browser_control",
        "repo_read",
        "repo_write",
        "git_commit",
        "app_control",
        "ryzhuk_os_control",
        "memory_read",
        "memory_write",
        "memory_delete",
        "model_manage",
        "tool_manage",
        "self_improve_experimental",
        "self_improve_stable",
        "governor_manage",
    }
)

# Mai sincronizzato, qualunque cosa chieda la matrice (RFC-008 D8, nota
# "governor_owner_only" - D6): il Governor si comanda solo su owner_command
# diretto dentro Ryzhuk OS, mai tramite questo adattatore. Non compare nella
# mappa sotto: cosi' non puo' finirci per errore in futuro.
NEVER_SYNCED_PERMISSIONS = frozenset({"governor_manage"})

# Mappa esplicita permesso-assistente -> capacita' di Ryzhuk OS (decisione del
# Direttore): solo le corrispondenze dirette e non ambigue fra i 19 permessi
# (RFC-008 §5) e le capacita' di `permissions.CAPABILITIES`. Le altre 13 (oltre
# a `governor_manage` sopra: read_files, write_files, delete_files,
# network_access, browser_control, repo_read, git_commit, app_control,
# model_manage, self_improve_experimental, self_improve_stable) restano
# permessi del solo Assistant Service sul PC del proprietario o su se stesso -
# nessuna capacita' equivalente fra gli agenti interni di Ryzhuk OS, quindi
# accettati (non "sconosciuti") ma non applicati a nessuna voce: elencati qui,
# non dimenticati. `git_commit` non ha una voce propria perche' e' un
# sottoinsieme di `repo_write` (non si puo' committare senza scrivere): non
# accenderebbe mai una capacita' che `repo_write` non accenda gia'.
ASSISTANT_TO_CAPABILITY: dict[str, str] = {
    "execute_commands": "comandi",
    "repo_write": "codice",
    "memory_read": "memoria",
    "memory_write": "memoria_scrittura",
    "tool_manage": "connettori",
}

# Permesso-ombrello (RFC-008 §5: "tutti i moduli di Ryzhuk OS tranne il
# Governor"): tetto su OGNI capacita' mappata sopra. Se e' spento/ask, nessuna
# capacita' sincronizzata dell'agente puo' restare piu' permissiva di lui.
UMBRELLA_PERMISSION = "ryzhuk_os_control"

_STATE_RANK = {permissions.OFF: 0, permissions.ASK: 1, permissions.ON: 2}
_RANK_TO_STATE = {rank: value for value, rank in _STATE_RANK.items()}


def _min_state(a: str, b: str) -> str:
    return _RANK_TO_STATE[min(_STATE_RANK[a], _STATE_RANK[b])]


def _requested_state(raw: Any) -> str | None:
    """Il payload accetta sia `{"state": "on", "scope": [...]}` (RFC-008 §5:
    permesso -> on/off + scope) sia direttamente `"on"`/booleano - solo lo
    stato conta qui, lo scope resta responsabilita' della matrice
    dell'Assistant, non duplicato lato Ryzhuk OS."""
    if isinstance(raw, dict):
        raw = raw.get("state")
    if raw is True:
        return permissions.ON
    if raw is False:
        return permissions.OFF
    if raw in permissions.STATES:
        return raw
    return None


@dataclass(frozen=True)
class PermissionSyncResult:
    applied: dict[str, str]
    diff: dict[str, dict[str, str]]
    unmapped: list[str]
    blocked: list[str]


def sync_assistant_permissions(
    store, requested: dict[str, Any]
) -> PermissionSyncResult:
    """Applica la matrice dell'Assistant a `permissions.py` per l'agente
    `ryzhuk-assistant` (RFC-008 §5). Il chiamante (la rotta HTTP) ha gia'
    rifiutato (400) le chiavi fuori da `ASSISTANT_PERMISSIONS` prima di
    arrivare qui: questa funzione assume `requested` gia' filtrato a permessi
    validi, e si occupa solo di applicare la mappa + il tetto ombrello + il
    tetto globale + il blocco del Governor.

    Revisione Director (B1): il tetto di ogni capacita' mappata NON e' il suo
    stato precedente (quello faceva un cricchetto solo verso il basso - una
    volta spenta, nessuna sync poteva piu' riaccenderla) ma il livello GLOBALE
    di Ryzhuk OS (`permissions.state(store, None, key)`, che include anche
    `ready`): si scrive il livello che la matrice chiede - dopo il tetto
    ombrello -, capato dal globale di oggi, mai dal valore memorizzato ieri.

    Revisione Director (B3): l'ombrello `ryzhuk_os_control`, quando compare in
    QUESTA richiesta di sync, e' un tetto su TUTTE le capacita' di
    `permissions.CAPABILITIES` - non solo sulle 5 mappate sopra - cosi'
    spegnerlo spegne davvero l'agente sintetico ovunque, non solo dove la
    matrice ha una voce diretta."""
    blocked = sorted(k for k in requested if k in NEVER_SYNCED_PERMISSIONS)

    umbrella_present = UMBRELLA_PERMISSION in requested
    ceiling = permissions.ON
    if umbrella_present:
        umbrella_state = _requested_state(requested[UMBRELLA_PERMISSION])
        if umbrella_state is not None:
            ceiling = umbrella_state

    before = permissions.assistant_levels(store)

    # Quanto chiede la matrice per le capacita' mappate direttamente, gia'
    # capato dall'ombrello (se presente in questa richiesta).
    matrix_target: dict[str, str] = {}
    unmapped: list[str] = []
    for perm_key in requested:
        if perm_key in NEVER_SYNCED_PERMISSIONS or perm_key == UMBRELLA_PERMISSION:
            continue
        capability_key = ASSISTANT_TO_CAPABILITY.get(perm_key)
        if capability_key is None:
            unmapped.append(perm_key)
            continue
        req_state = _requested_state(requested[perm_key])
        if req_state is None:
            continue
        matrix_target[capability_key] = (
            _min_state(req_state, ceiling) if umbrella_present else req_state
        )

    # Le capacita' da rivalutare: quelle chieste esplicitamente dalla matrice,
    # piu' - se l'ombrello e' in questa richiesta - tutte le capacita' di
    # Ryzhuk OS (B3).
    keys_to_check = set(matrix_target)
    if umbrella_present:
        keys_to_check.update(capability.key for capability in permissions.CAPABILITIES)

    to_write: dict[str, str] = {}
    diff: dict[str, dict[str, str]] = {}
    for key in sorted(keys_to_check):
        current_max = before.get(key, permissions.OFF)
        target = matrix_target.get(key, current_max)
        if umbrella_present:
            target = _min_state(target, ceiling)
        global_ceiling = permissions.state(store, None, key)
        final_state = _min_state(target, global_ceiling)
        if final_state != current_max:
            to_write[key] = final_state
            diff[key] = {
                "before": current_max,
                "requested": target,
                "after": final_state,
            }

    applied = before
    if to_write:
        applied = permissions.set_assistant_levels(store, to_write)
    return PermissionSyncResult(
        applied=applied, diff=diff, unmapped=sorted(unmapped), blocked=blocked
    )


# ------------------------------------------------------------------- audit

_ENVELOPE_VALIDATOR = jsonschema.Draft202012Validator(EVENT_ENVELOPE_SCHEMA)


def validate_event_envelope(data: dict) -> None:
    """I vincoli di `rz.event.envelope` 1.1 che contano per l'audit (§2 requisito).

    Revisione Director (decisione 2): validato con lo schema JSON canonico
    reale (`jsonschema`, Draft 2020-12) - non piu' una reimplementazione
    manuale che poteva divergere in silenzio dallo schema vero (es. accettava
    `ai.*` senza `data.cost`, che lo schema invece impone)."""
    if not isinstance(data, dict):
        raise ContractValidationError("l'evento deve essere un oggetto JSON")
    errors = sorted(
        _ENVELOPE_VALIDATOR.iter_errors(data), key=lambda error: list(error.path)
    )
    if errors:
        detail = "; ".join(
            (".".join(str(part) for part in error.path) or "<root>")
            + ": "
            + error.message
            for error in errors
        )
        raise ContractValidationError(
            "evento non conforme a rz.event.envelope 1.1: " + detail
        )
    # Regola di questa rotta soltanto, non dello schema generico (che ammette
    # anche source=ryzhukai.net/api e source=ryzhuk-os): qui scrive solo
    # l'Assistant.
    if data.get("source") != "ryzhuk-assistant":
        raise ContractValidationError(
            'source deve essere "ryzhuk-assistant" per questa rotta'
        )


def annotate_audit(store: Any, envelope: dict) -> dict:
    """Annota l'evento nel registro firmato (`store.note_action`, riusato) con
    attore `ryzhuk-assistant` (§2 requisito). Valida prima (`validate_event_envelope`):
    un evento fuori contratto non entra mai nel registro."""
    validate_event_envelope(envelope)
    detail = str(envelope.get("type", "")) + " · " + str(envelope.get("subject", ""))
    row = store.note_action(
        "assistant_audit",
        str(envelope.get("rzrisk", "low")),
        {"id": "ryzhuk-assistant", "name": "Ryzhuk Assistant"},
        detail,
        why="rzvisibility=" + str(envelope.get("rzvisibility", "")),
        actor="agente",
    )
    return row


# --------------------------------------------------------------------- SSE

RELEVANT_EVENT_KINDS = (
    "tasks",
    "workflowNode",
    "workflowApproval",
    "workflowDone",
    "agents",
    "panel",
)


def is_relevant_event(message: dict) -> bool:
    """Solo gli eventi di Ryzhuk OS che contano per l'Assistant (§2 requisito:
    "eventi di Ryzhuk OS rilevanti", non l'intero flusso interno del pannello)."""
    return message.get("kind") in RELEVANT_EVENT_KINDS


# ------------------------------------------------- chiamata modelli (T-019a)
#
# POST /models/chat (RFC-008 §3 «Agent Runtime», §5; RFC-011 §3.5; ADR-097):
# le missioni dell'Assistant usano un modello SOLO tramite Ryzhuk OS - mai una
# chiave propria lato Assistant (coerente con `PEER_TOKEN`/vault sopra). Il
# thread della missione (`"mission:" + mission_id`) e il `task_id` del
# registro costi condividono lo stesso `mission_id`: e' cosi' che una
# missione ha una sola spesa, leggibile sia come conversazione (`/messages`)
# sia come riga del registro costi (`/api/costs/report?group=task`) - nessun
# secondo registro creato apposta per le missioni.

# Stessa capacita' di `/models/route` e `/context/build` (B3, decisione del
# Director): "scegliere/usare un modello per instradare una richiesta"
# descrive anche questa rotta - far parlare il modello scelto per una
# missione e' l'ultimo passo di quello stesso instradamento.
MODELS_CHAT_CAPABILITY = "instradare"


class MissionBudgetExceeded(ContractValidationError):
    """Il tetto di spesa della missione (`budget_eur`) e' gia' raggiunto, o il
    Cost Governor nega la chiamata (modalita' costi, tetto del giorno,
    escalation senza motivo) - la rotta traduce sempre in 402 (§2 requisito 3:
    "oltre il tetto -> 402 con il totale"), mai in un 200 con una chiamata
    fatta comunque."""

    def __init__(self, reason: str, spent_eur: float, budget_eur: float) -> None:
        super().__init__(reason)
        self.spent_eur = spent_eur
        self.budget_eur = budget_eur


class ModelKeyMissing(ContractValidationError):
    """`model` e' un modello del catalogo dei provider (`provider/model_id`,
    T-019d requisito 1) ma nessuna chiave del vault e' collegata a quel
    provider: 424, mai un ripiego silenzioso su un altro provider o modello.
    `code` stabile (E-18) per il corpo della risposta."""

    code = "model.key_missing"

    def __init__(self, provider: str, model_id: str) -> None:
        super().__init__(
            f"nessuna chiave collegata per «{provider}»: impossibile usare il modello"
            f" del catalogo {provider}/{model_id}"
        )
        self.provider = provider
        self.model_id = model_id


def _parse_catalog_model(model: str) -> tuple[str, str] | None:
    """`model` nella forma `provider/model_id` del catalogo dei provider
    (T-019d requisito 1, per esempio `deepseek/deepseek-v4-pro` o
    `ollama/qwen3.5:9b`) - `None` se non lo e'. L'id di un agente (generato da
    `store.add_agent`, `uuid4().hex`) non contiene mai `/`, quindi non c'e'
    ambiguita' col ramo esistente "model come id di un agente esistente".
    `ollama` e' l'unico provider con catalogo dinamico (`providers.CATALOG`
    lo tiene vuoto apposta: i suoi modelli sono quelli scaricati, non un
    elenco fisso) - per gli altri il modello deve stare nel catalogo
    dichiarato, altrimenti non e' un modello del catalogo ma un typo."""
    provider, sep, model_id = model.partition("/")
    provider = provider.strip()
    model_id = model_id.strip()
    if not sep or not provider or not model_id:
        return None
    if provider not in providers.CATALOG:
        return None
    if provider != "ollama" and model_id not in providers.CATALOG[provider]:
        return None
    return provider, model_id


def _catalog_agent(store: Any, provider: str, model_id: str) -> dict:
    """Agente sintetico per un modello del catalogo dei provider (requisito 1)
    - stessa forma sintetica gia' usata da `router.py` per una destinazione
    trovata senza un agente configurato in tabella (T-012, `deterministic_target`/
    `_valid_target`: `id`/`name` segnaposto, `kind: "api"`, `params: {}`), non
    un secondo modo di rappresentare un agente. La chiave viene dal vault
    esattamente come per ogni agente esistente (`providers.credential_for`,
    prima corrispondenza di `store.credentials()` per il provider); per
    `ollama` non ne serve una."""
    credential_id = providers.credential_for(store, provider)
    if provider != "ollama" and not credential_id:
        raise ModelKeyMissing(provider, model_id)
    return {
        "id": "__catalog__",
        "name": f"{provider}/{model_id}",
        "kind": "api",
        "provider": provider,
        "model": model_id,
        "credentialId": credential_id,
        "params": {},
    }


def _team_role_agent(store: Any, role: str) -> dict | None:
    """Ruolo di missione senza un agente configurato con quel ruolo (requisito
    2): tradotto nel ruolo della squadra locale tramite
    `local_team.choose_for_mission_role` (che chiama `choose_for_role`, nessuna
    seconda logica di scelta) - modalita' costi ed escalation restano quelle
    gia' applicate a valle dal Cost Governor su OGNI chiamata a pagamento
    (`chat_via_models`), qui come per un agente configurato a mano. `None` se
    il ruolo di missione non e' nella mappa, o se la squadra non copre il
    ruolo tradotto, o se la scelta ricade su un provider a pagamento senza
    chiave nel vault (mai un agente inventato su cui la chiamata fallirebbe
    comunque, e qui non e' il caso 424 del requisito 1: quello e' solo per un
    modello del catalogo chiesto esplicitamente)."""
    choice = local_team.choose_for_mission_role(role, store=store)
    if choice is None or not choice.ollama_tag:
        return None
    credential_id = providers.credential_for(store, choice.provider)
    if choice.provider != "ollama" and not credential_id:
        return None
    return {
        "id": "__team_role__",
        "name": f"squadra locale · {role} -> {choice.ollama_tag}",
        "kind": "api",
        "provider": choice.provider,
        "model": choice.ollama_tag,
        "credentialId": credential_id,
        "params": {},
    }


def _role_priority(agent: dict) -> int:
    """Ordine fra piu' agenti con lo stesso ruolo di missione: `params.priority`
    (piu' basso = prima), 100 se assente o non valido; a parita' resta l'ordine
    dell'archivio (stabile)."""
    try:
        return int((agent.get("params") or {}).get("priority", 100))
    except (TypeError, ValueError):
        return 100


def _usable_role_agent(store: Any, role: str) -> dict | None:
    """Il primo agente ABILITATO con quel ruolo di missione che si puo' usare
    adesso (ADR-122): un modello locale (Ollama) sempre; un provider a
    pagamento solo se ha una chiave nel vault - la sua (`credentialId`) o, se
    non ne ha una propria, la chiave del vault per quel provider
    (`providers.credential_for`). Senza chiave l'agente si salta e la ricerca
    prosegue (poi catalogo e squadra locale): cosi' un esecutore DeepSeek si
    puo' predisporre prima che il proprietario inserisca la chiave, e diventa
    attivo da solo quando la chiave arriva - mai una missione che fallisce per
    una chiave mancante su un agente scelto per ruolo."""
    candidates = [
        agent
        for agent in store.agents()
        if (agent.get("role") or "") == role and agent.get("enabled", True)
    ]
    for agent in sorted(candidates, key=_role_priority):
        provider = agent.get("provider") or ""
        if provider == "ollama":
            return agent
        own = agent.get("credentialId") or ""
        if own and store.credential_secret(own):
            return agent
        shared = providers.credential_for(store, provider)
        if shared and store.credential_secret(shared):
            return {**agent, "credentialId": shared}
    return None


def find_agent_for_chat(store: Any, model: str, role: str) -> tuple[dict | None, str]:
    """L'agente da usare per `POST /models/chat` (§2 requisito 1: "`model` o
    `role`"), e come e' stato trovato (`resolved_by`, T-019d requisito 4):

    1. `"agent"` - un agente gia' configurato in Ryzhuk OS (comportamento
       originale di T-019a, invariato): `model` come id di un agente, poi
       come il suo `model` esatto; `role` cerca il campo libero `role` di ogni
       agente (quello che `mission.py` scrive con `crea_agente`/`ruolo`).
    2. `"catalog"` - solo se (1) non ha trovato nulla e `model` e' nella forma
       `provider/model_id` del catalogo dei provider (T-019d requisito 1):
       nessun agente creato a mano per ogni modello, la chiave viene dal
       vault. Solleva `ModelKeyMissing` (-> 424) se il provider non e'
       `ollama` e non ha una chiave collegata - mai un ripiego silenzioso.
    3. `"team_role"` - solo se (1) e (2) non hanno trovato nulla, `role' e'
       dato e nessun agente lo dichiara: si traduce nel ruolo della squadra
       locale (T-019d requisito 2).

    `(None, "")` se nessuno dei tre trova un agente utilizzabile."""
    model = (model or "").strip()
    role = (role or "").strip()
    if model:
        by_id = store.agent(model)
        if by_id is not None:
            return by_id, "agent"
        for agent in store.agents():
            if (agent.get("model") or "") == model:
                return agent, "agent"
    if role:
        usable = _usable_role_agent(store, role)
        if usable is not None:
            return usable, "agent"
    if model:
        parsed = _parse_catalog_model(model)
        if parsed is not None:
            return _catalog_agent(store, *parsed), "catalog"
    if role:
        team_agent = _team_role_agent(store, role)
        if team_agent is not None:
            return team_agent, "team_role"
    return None, ""


def _extract_system(messages: list[dict]) -> tuple[str, list[dict]]:
    """`messages` in forma OpenAI Chat Completions puo' portare il prompt di
    sistema come un messaggio `role=system` in mezzo alla lista (mai piu' di
    uno, per come lo manda un `IChatClient` .NET): qui si separa dal resto,
    perche' `providers.run` lo vuole come parametro a parte (`system: str`,
    lo stesso su ogni provider)."""
    system_parts = [
        providers.text_of(m.get("content"))
        for m in messages
        if (m.get("role") or "") == "system"
    ]
    rest = [m for m in messages if (m.get("role") or "") != "system"]
    return "\n\n".join(part for part in system_parts if part), rest


def chat_via_models(
    store: Any,
    agent: dict,
    messages: list[dict],
    tools: list[dict] | None,
    mission_id: str,
    budget_eur: float = 0.0,
) -> dict:
    """`POST /models/chat` (§2 requisiti 1-3), UNICO punto in cui l'Adapter fa
    parlare un modello per conto di una missione - sempre tramite
    `providers.run` (il "punto unico di invio" di `providers.py`, mai una
    seconda via). Il tetto di spesa (`mission_spent_usd`, dal registro costi
    unico) e' controllato PRIMA della chiamata: oltre budget_eur (se >0,
    requisito 3) o negato dal Cost Governor (modalita' costi/tetto del
    giorno/escalation, stesse regole di ogni altra chiamata a pagamento) solleva
    `MissionBudgetExceeded`, mai una chiamata fatta comunque. Dopo la
    chiamata, la spesa REALE (mai una stima) va nello stesso registro con
    `task_id=mission_id` (requisito 3: "ogni chiamata registrata con
    mission_id") - una chiamata gratuita (Ollama, o un provider senza
    tariffa nota) e' registrata comunque, a costo zero: e' un fatto, non
    un'omissione.

    Solleva `MissionBudgetExceeded` (-> 402) o `providers.ProviderError`
    (-> 502, comprese "strumenti non supportati" quando il provider scelto
    non li accetta - mai un ripiego silenzioso, requisito 2). La chiave
    dell'agente non entra mai nella risposta ne' in un log: resta dentro
    `providers.run`, che la usa solo per l'intestazione HTTP verso il
    provider."""
    provider = agent.get("provider") or ""
    model = agent.get("model") or ""

    spent_before = store.mission_spent(mission_id)
    if budget_eur > 0 and spent_before >= budget_eur:
        raise MissionBudgetExceeded(
            f"tetto di spesa della missione raggiunto: {spent_before:.4f} EUR"
            f" su {budget_eur:.4f} EUR",
            spent_before,
            budget_eur,
        )

    decision = cost_governor.estimate(
        store,
        cost_governor.GovernorRequest(
            provider=provider, model=model, mission_spent_usd=spent_before
        ),
    )
    if decision.decision != "allow":
        raise MissionBudgetExceeded(decision.reason, spent_before, budget_eur)

    credential_id = agent.get("credentialId") or ""
    secret = store.credential_secret(credential_id) if credential_id else ""
    ready, why = providers.probe(agent, secret)
    if not ready:
        raise ContractValidationError(why)

    system, chat_messages = _extract_system(messages)
    collected: list[str] = []

    def on_chunk(text: str, channel: str = "text") -> None:
        if channel == "text" and text:
            collected.append(text)

    usage = providers.run(
        agent,
        secret,
        system,
        chat_messages,
        on_chunk,
        lambda: False,
        lambda _process: None,
        tools=tools,
    )

    text = "".join(collected)
    tool_calls = usage.get("toolCalls") or []
    when = dt.datetime.now(dt.timezone.utc)
    spent, cost_source = pricing.cost(usage, provider, model, when)
    price_window = pricing.calendar_window_for(provider, model, when)
    store.add_message(
        "mission:" + mission_id,
        "agent",
        agent.get("name") or model or provider or "modello",
        text,
        agent_id=str(agent.get("id") or ""),
        tokens_in=int(usage.get("tokensIn") or 0),
        tokens_out=int(usage.get("tokensOut") or 0),
        cache_read=int(usage.get("cacheRead") or 0),
        cache_write=int(usage.get("cacheWrite") or 0),
        cost_usd=spent,
        cost_source=cost_source,
        provider=provider,
        model=model,
        task_id=mission_id,
        price_window=price_window,
    )

    message: dict[str, Any] = {"role": "assistant", "content": text or None}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {
        "message": message,
        "usage": {
            "promptTokens": int(usage.get("tokensIn") or 0),
            "completionTokens": int(usage.get("tokensOut") or 0),
            "totalTokens": int(usage.get("tokensIn") or 0)
            + int(usage.get("tokensOut") or 0),
        },
        # Nessun cambio EUR/USD reale in Ryzhuk OS (`pricing.py` lavora solo in
        # USD): la stessa cifra e' gia' esposta come EUR altrove nel progetto
        # (AI_COST_ROUTING_AND_CLINE.md §9, "Costo stimato ora: 1.20 EUR" sullo
        # stesso numero) - qui si segue la stessa convenzione, non se ne
        # inventa una nuova.
        "cost_eur": round(spent, 6),
        "model": model,
    }
