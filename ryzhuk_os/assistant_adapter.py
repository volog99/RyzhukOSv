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

import hmac
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import assistant_proxy
from .contracts.common import ContractValidationError
from .emergency import EmergencyController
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


class _AllowAllBroker:
    """Nessun capability broker dedicato ancora esiste per l'adattatore: fino
    a quando `permissions.py` (in lavorazione su un'altra sessione) espone un
    broker condiviso, l'EmergencyController dell'adattatore usa questo, che
    non nega mai un'azione di emergenza da solo - la decisione di bloccare le
    scritture resta comunque esplicita (`block_writes()`), non implicita."""

    def check(self, action: str) -> None:
        return None


_EMERGENCY = EmergencyController(_AllowAllBroker())


def emergency_controller() -> EmergencyController:
    """L'EmergencyController dell'adattatore (singleton di modulo)."""
    return _EMERGENCY


def writes_blocked() -> bool:
    """Ryzhuk OS ha bloccato le scritture per l'Assistant (`emergency.py`)?"""
    return bool(_EMERGENCY.state.get("writes_blocked"))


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
    except Exception:  # noqa: BLE001 - un registro illeggibile e' un degrado, non un crash
        ledger_ok = False
    telemetry_ok = bool(store.recent_messages(1))
    verifier_ok = True  # il verificatore (selfedit.run_tests) e' codice in-process, sempre presente
    return GovernanceState(telemetry_ok=telemetry_ok, ledger_ok=ledger_ok, verifier_ok=verifier_ok)


def governor_mode(store: Any) -> GovernorMode:
    """La modalita' del Governor riportata da GET /state (vedi `_governance_state`)."""
    return mode_for(_BASELINE_AUTONOMY, _governance_state(store))


def state_summary(store: Any, version: str) -> dict:
    """Il riepilogo reale di GET /state: salute, versione, Governor, uffici,
    flussi, modelli, tool, task attivi - tutto da registri gia' esistenti."""
    from . import dashboard  # importazione tardiva: evita un giro con server.py

    mode = governor_mode(store)
    tasks = store.tasks()
    active_tasks = sum(1 for task in tasks if task.get("state") != "fatta")
    workflows = store.workflows()
    tool_summary = store.tools.summary()
    staffing_rows = dashboard.staffing(store.agents(), store.credentials())
    checks = [
        HealthCheck("registro_firmato", "healthy" if _last_ledger_ok(store) else "degraded"),
        HealthCheck(
            "governor",
            "healthy" if mode in (GovernorMode.AUTONOMOUS, GovernorMode.SANDBOX) else "degraded",
        ),
        HealthCheck("tool", "degraded" if tool_summary.get("breakerOpen") else "healthy"),
        HealthCheck("emergenza", "unavailable" if writes_blocked() else "healthy"),
    ]
    return {
        "ryzhukOsVersion": version,
        "health": summarize(checks),
        "governorMode": mode.value,
        "emergency": {"writesBlocked": writes_blocked()},
        "offices": {
            "count": len(dashboard.offices()),
            "staffedRoles": dashboard.ready_count(staffing_rows),
        },
        "workflows": {"count": len(workflows)},
        "models": {
            "agentsConfigured": len({(a.get("provider"), a.get("model")) for a in store.agents()}),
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

    def add_edge(edge_id: str, edge_type: str, source: str, target: str, **fields: Any) -> None:
        fields.setdefault("mock", False)
        edges.append(
            {"id": edge_id, "type": edge_type, "source": source, "target": target, **fields}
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
        status="running" if mode in (GovernorMode.AUTONOMOUS, GovernorMode.SANDBOX) else "idle",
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
            add_node(id=model_id, type="model", label=model, owner="ryzhuk_os", status="idle")
        if provider and model:
            add_edge(
                agent_id + "->model", "uses_model", agent_id, "model:" + provider + ":" + model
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

    profile = next((item for item in dashboard.offices() if item["office"] == office), None)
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


def queue_task_for_approval(inbox_enqueue: Any, office: str, title: str, detail: str) -> dict:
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


# ------------------------------------------------------------------- audit

_REQUIRED_ENVELOPE_FIELDS = (
    "specversion",
    "id",
    "source",
    "type",
    "time",
    "subject",
    "datacontenttype",
    "dataschema",
    "data",
    "correlationid",
    "rzactortype",
    "rzactorid",
    "rzvisibility",
    "rzrisk",
    "rzschemaversion",
)


def validate_event_envelope(data: dict) -> None:
    """I vincoli di `rz.event.envelope` 1.1 che contano per l'audit (§2 requisito).

    Reimplementato in Python invece di caricare lo schema JSON a runtime: lo
    schema vive nel repository del sito (`ryzhukai.net`), non in questo
    repository, e questo processo non deve dipendere da un percorso fuori
    dal proprio albero per funzionare in produzione."""
    if not isinstance(data, dict):
        raise ContractValidationError("l'evento deve essere un oggetto JSON")
    missing = [name for name in _REQUIRED_ENVELOPE_FIELDS if name not in data]
    if missing:
        raise ContractValidationError("campi mancanti nell'evento: " + ", ".join(missing))
    if data.get("specversion") != "1.0":
        raise ContractValidationError('specversion deve essere "1.0"')
    if data.get("source") != "ryzhuk-assistant":
        raise ContractValidationError('source deve essere "ryzhuk-assistant" per questa rotta')
    if data.get("datacontenttype") != "application/json":
        raise ContractValidationError('datacontenttype deve essere "application/json"')
    if not isinstance(data.get("data"), dict):
        raise ContractValidationError("data deve essere un oggetto")
    actor_type = data.get("rzactortype")
    if actor_type not in ("client", "ai", "owner", "tool", "system"):
        raise ContractValidationError("rzactortype sconosciuto: " + str(actor_type))
    visibility = data.get("rzvisibility")
    if visibility not in ("client", "owner", "ai", "restricted"):
        raise ContractValidationError("rzvisibility sconosciuta: " + str(visibility))
    risk = data.get("rzrisk")
    if risk not in ("low", "medium", "high", "critical"):
        raise ContractValidationError("rzrisk sconosciuto: " + str(risk))
    if "@" in str(data.get("rzactorid", "")):
        raise ContractValidationError("rzactorid non puo' contenere '@'")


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
