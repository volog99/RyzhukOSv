"""The HTTP face of the hub: a REST API, a live stream, and the page itself.

Everything the page does goes through the same API a script can call, because
"add an agent from the terminal" and "add an agent from the page" have to be the
same operation - otherwise one of the two drifts.

The API needs a token. It lives in data/token.txt, is created on first run and
printed at startup, so the CLI and any curl you write can read it. The server
binds the loopback address only: this is a console for the machine it runs on.
"""

from __future__ import annotations
from .operating_spine import RyzhukOperatingSpine
from .governed_runtime import GovernedAgentRuntime
from .execution_plane import ExecutionRequest
from .work_orders import WorkOrderSubmission, WorkOrderSubmissionConflict

import base64
import binascii
import contextlib
import hashlib
import hmac
import json
import os
import queue
import re
import socket
import sys
import threading
import time
import urllib.parse
import uuid
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

import httpx

from . import (
    __version__,
    a2a,
    alerts,
    assistant_adapter,
    assistant_proxy,
    auth,
    catalog,
    channels,
    code_index,
    completion,
    connectors,
    context_builder,
    control_center,
    dashboard,
    design_tokens,
    division_bundle,
    dogfood_store,
    embeddings,
    events,
    experience,
    feature_flags,
    fs_browser,
    grafica_api,
    greeting,
    guardrails,
    hierarchical_memory,
    intake,
    integration_catalog,
    local_model_profile,
    local_team,
    lsp,
    mcp_server,
    memory_curator,
    mentions,
    model_evaluation,
    model_routing,
    openapi,
    parsers,
    permissions,
    pricing,
    prompt_studio,
    providers,
    quality,
    recipes,
    role_eval,
    router,
    security_state,
    selfedit,
    skills,
    sso,
    stt,
    surfaces,
    team_dev,
    telemetry,
    terminal,
    terminal_sessions,
    tool_catalog,
    tts,
    workflows,
    ws,
)
from . import dataset as datasets
from . import evaluate as evaluations
from . import files as project_files
from . import mission as missions
from . import schedule as schedules
from .agent_orchestrator import AgentSpec, CommunicationPacket, HandoffSubmissionConflict, LeadAgent
from .cognitive_service import SERVICE as cognitive_service
from .compute import api as compute_api
from .compute.control import ControlService
from .contracts.code_memory import CodePieceUsage
from .contracts.common import ContractConflict, ContractValidationError, utc_now
from .contracts.work_order import DataClassification, Office, RiskLevel
from .data_center import SERVICE as data_center
from .failure_memory import lookup_before_fix as _lookup_before_fix
from .hub import Hub
from .organization import OrganizationCoordinator
from .marketplace_discovery import (
    GitHubRepositoryDiscovery,
    MarketplaceDiscoveryError,
    MCPRegistryDiscovery,
    records_as_dict,
)
from .marketplace_installer import GovernedMarketplaceInstaller, MarketplaceInstallError
from .model_gateway import Gateway
from .model_lab import ModelLabService
from .model_lab.contracts import TrainingRecipe
from .model_management import SERVICE as model_service
from .performance import inventory as performance_inventory
from .project_intelligence import ProjectIntelligenceService
from .project_intelligence.contracts import ProjectIntelligenceError
from .promotion import ApprovalToken
from .remote_agency import RemoteAgencyService
from .secure_tool_runtime import SecureToolRuntime
from .skill_plugin_manager import (
    PackageError,
    PackageManifest,
    PackageState,
    SkillPluginManager,
)
from .store import Store, secret_protection

ROOT = Path(__file__).resolve().parents[1]
TOKEN_FILE = ROOT / "data" / "token.txt"
PAGE_FILE = Path(__file__).resolve().parent / "web" / "index.html"
PORT = int(os.environ.get("RYZHUK_OS_PORT", "8801"))


def load_token() -> str:
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    if TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = uuid.uuid4().hex
    TOKEN_FILE.write_text(token, encoding="utf-8")
    return token


TOKEN = load_token()
STORE = Store()
embeddings.configure(STORE)
# T-042: la squadra locale (profili iniziali, embedding vero via Ollama, controllo
# della VRAM) si attiva solo all'avvio vero del server (`_start_local_team` in
# `main`), mai all'import: importare il modulo nei test non deve toccare
# l'Ollama, l'archivio dei profili o la VRAM reali del PC su cui girano.
_LOCAL_TEAM_ACTIVE = False


def _start_local_team() -> None:
    global _LOCAL_TEAM_ACTIVE
    try:
        # Requisito 1: profili iniziali per ruolo per i modelli davvero
        # installati; idempotente, mai bloccante se Ollama e' spento.
        local_team.sync_initial_team_profiles(
            store=STORE,
            installed_tags={
                m["name"]
                for m in providers.installed_models_detailed()
                if m.get("name")
            },
        )
    except Exception:  # noqa: BLE001 - l'avvio del server non si ferma per questo
        pass
    # requisito 4: embedding vero se disponibile
    local_team.configure_embedder(STORE)
    # requisito 3: VRAM prima di ogni chiamata
    local_team.install_vram_guard(STORE)
    _LOCAL_TEAM_ACTIVE = True


def _seed_behavior_profiles() -> None:
    """All'avvio: se il registro dei Behavior Profile e' vuoto, lo si semina
    con i 7 predefiniti (T-008b, punto 2) — nessuna invocazione manuale. Una
    fonte mancante o corrotta non deve mai impedire al server di partire.
    """
    from ryzhuk_os import behavior_profiles

    try:
        behavior_profiles.seed_if_empty()
    except behavior_profiles.ProfileRegistryError:
        pass


_seed_behavior_profiles()


def _index_sync(changes: list[dict] | None = None) -> None:
    """Aggiorna l'indice del codice: tutto il progetto, o solo i file cambiati."""
    try:
        root = project_root()
    except project_files.FileError:
        return
    if changes:
        for change in changes:
            path = change.get("path") or ""
            if change.get("change") == "sparito":
                HUB.code_index.forget(path)
                continue
            try:
                data = project_files.read(root, path)
            except project_files.FileError:
                continue
            if not data.get("binary") and data.get("text"):
                HUB.code_index.index_file(path, data["text"])
        return
    fresh = code_index.CodeIndex()
    for entry in project_files.tree(root):
        if entry.get("dir"):
            continue
        data = project_files.read(root, entry["path"])
        if not data.get("binary") and data.get("text"):
            fresh.index_file(entry["path"], data["text"])
    HUB.code_index = fresh


SUBSCRIBERS: list[queue.Queue] = []
SUBSCRIBERS_LOCK = threading.Lock()
RESYNC = "__resync__"  # sentinella: chiudi questo flusso, il client riparte
RETRY_MS = 2500  # quanto aspetta il browser prima di riconnettersi


def publish(message: dict) -> None:
    if message.get("kind") == "fileChanged":
        _index_sync(message.get("changes") or [])
    payload = json.dumps(message, ensure_ascii=False)
    with SUBSCRIBERS_LOCK:
        channels = list(SUBSCRIBERS)
    for channel in channels:
        try:
            channel.put_nowait(payload)
        except queue.Full:
            # Un osservatore lento non blocca gli altri, ma non puo' nemmeno
            # restare indietro in silenzio: si svuota la sua coda, gli si manda
            # la sentinella, il browser riapre da solo e riparte da uno
            # snapshot completo. Meglio una riconnessione di una pagina che
            # mostra uno stato che non esiste piu'.
            try:
                while True:
                    channel.get_nowait()
            except queue.Empty:
                pass
            try:
                channel.put_nowait(RESYNC)
            except queue.Full:
                pass


HUB = Hub(STORE, publish)
ORGANIZATION = OrganizationCoordinator(STORE, HUB, publish)
LSP = lsp.LspClient()
TERMINAL_SESSIONS = terminal_sessions.TerminalSessionManager()
PROJECT_INTELLIGENCE = ProjectIntelligenceService()

# Il servizio di controllo riusa gate (policy/approvazione) e ledger (audit):
# nessun secondo motore viene introdotto. Lo stato è una proiezione, non una
# seconda fonte di verità. Costruito qui (prima del Model Lab) perché il
# training reale su GPU locale (T-011b) riusa lo stesso lease/watchdog/kill
# switch, mai reimplementati.
COMPUTE_CONTROL = ControlService(
    gate=HUB.gate,
    leases=compute_api.broker().leases,
    executor=compute_api.desktop_executor(HUB.gate),
    store=STORE,
)
MODEL_LAB = ModelLabService(model_service, control_service=COMPUTE_CONTROL)
REMOTE_AGENCY = RemoteAgencyService()
MARKETPLACE_RUNTIME = SecureToolRuntime()
MARKETPLACE_INSTALLER = GovernedMarketplaceInstaller(
    MARKETPLACE_RUNTIME,
    skills_root=skills.ROOT,
)
MARKETPLACE_DISCOVERY = MCPRegistryDiscovery()
MARKETPLACE_GITHUB_DISCOVERY = GitHubRepositoryDiscovery()


def _persist_marketplace(event: dict) -> None:
    """Persist marketplace metadata after every state transition."""
    STORE.set_setting("marketplace.packages.v1", MARKETPLACE.snapshot())
    STORE.note_action(
        "skill_plugin_marketplace",
        event.get("action", "event"),
        None,
        f"{event.get('package', '')}@{event.get('version', '')}",
        event.get("package"),
    )


MARKETPLACE = SkillPluginManager(audit=_persist_marketplace)
MARKETPLACE.restore(STORE.setting("marketplace.packages.v1") or [])

# -- utenti e sessioni -------------------------------------------------

SESSIONS: dict[str, str] = {}  # token di sessione -> id utente
SESSIONS_LOCK = threading.Lock()
_ctx = threading.local()  # l'utente della richiesta in corso
ADMIN_USERNAME = "admin"


def current_user() -> dict | None:
    return getattr(_ctx, "user", None)


def current_headers() -> Any:
    """Le intestazioni della richiesta in corso (T-017): solo le rotte
    dell'adattatore Assistant le leggono (origine dell'azione, D2) - il resto
    del server continua a passare tutto per `match`/`body`/`query`."""
    return getattr(_ctx, "headers", None)


def current_user_id() -> str:
    user = current_user()
    return user["id"] if user else ""


def is_admin() -> bool:
    user = current_user()
    return bool(user and user.get("role") == "admin")


def visible_owner() -> str | None:
    """None = tutto (amministratore); l'id = solo le cose di quell'utente."""
    user = current_user()
    if user is None or user.get("role") == "admin":
        return None
    return user["id"]


def owner_of(body: dict) -> str:
    """Il proprietario di una risorsa che si sta creando."""
    user = current_user()
    if user and user.get("role") == "admin":
        return body.get("owner") or user["id"]
    return user["id"] if user else ""


def owns(resource: dict | None) -> bool:
    """L'utente in corso puo' toccare questa risorsa? L'amministratore puo'."""
    user = current_user()
    if user is None or user.get("role") == "admin":
        return True
    return bool(resource and resource.get("owner") == user["id"])


def _ensure_admin() -> None:
    """Al primo avvio crea l'amministratore; i dati vecchi diventano suoi."""
    if any(u["role"] == "admin" for u in STORE.users()):
        return
    admin = STORE.add_user(ADMIN_USERNAME, auth.hash_password(TOKEN), "admin")
    if admin:
        STORE.adopt_orphans(admin["id"])


def _create_session(user_id: str) -> str:
    token = auth.new_token()
    with SESSIONS_LOCK:
        SESSIONS[token] = user_id
    return token


def agent_view(agent: dict) -> dict:
    """An agent as the page sees it: with whether it can actually be used."""
    secret = (
        STORE.credential_secret(agent["credentialId"])
        if agent.get("credentialId")
        else ""
    )
    ready, why = providers.probe(agent, secret)
    return {**agent, "ready": ready, "why": why}


def server_view(row: dict) -> dict:
    """Un connettore come lo vede la pagina: acceso, quanti strumenti, perche' no."""
    live = connectors.REGISTRY.get(row["name"])
    return {
        **row,
        "running": bool(live and live.running),
        "tools": [t.get("name") for t in (live.tools if live else [])],
        "why": (live.error if live else ""),
    }


def snapshot() -> dict:
    return {
        "kind": "snapshot",
        "version": __version__,
        "agents": [agent_view(a) for a in STORE.agents()],
        "rooms": STORE.rooms(),
        "organization": ORGANIZATION.organization(),
        "labels": STORE.labels(),
        "servers": [server_view(row) for row in STORE.servers()],
        "missions": [
            {**m, "running": m["id"] in set(missions.running())}
            for m in STORE.missions()
        ],
        "interrupted": [m["id"] for m in missions.interrupted(STORE)],
        "credentials": STORE.credentials(),
        "totals": STORE.totals(),
        "jobs": HUB.running_jobs(),
        "tasks": STORE.tasks(),
        # Le richieste di permesso ancora senza risposta: dopo una
        # riconnessione la pagina deve poterle rimostrare.
        "waiting": HUB.gate.waiting(),
        "comparisons": STORE.comparisons(20),
        "arena": STORE.ratings(),
        "arenaModels": STORE.ratings("model"),
        "schedules": STORE.schedules(),
        "catalog": providers.CATALOG,
        "integrations": [
            {
                "id": item.id,
                "name": item.name,
                "category": item.category,
                "level": item.level.value,
                "transport": item.transport,
                "auth": item.auth,
                "description": item.description,
                "tags": list(item.tags),
            }
            for item in integration_catalog.integrations()
        ],
        "onlineSkillLibraries": [
            {
                "id": item.id,
                "name": item.name,
                "url": item.url,
                "kind": item.kind,
                "trust": item.trust,
                "licenseRule": item.license_rule,
            }
            for item in integration_catalog.online_skill_libraries()
        ],
        "marketplace": [
            {
                "packageId": item.manifest.package_id,
                "name": item.manifest.name,
                "version": item.manifest.version,
                "kind": item.manifest.kind,
                "state": item.state.value,
                "securityOk": item.security_ok,
                "licenseOk": item.license_ok,
                "approved": item.approved,
                "installedVersion": item.installed_version,
            }
            for item in MARKETPLACE.list()
        ],
        "protection": secret_protection(),
        "serverTime": time.time(),
    }


def _announce_agents() -> None:
    publish({"kind": "agents", "agents": [agent_view(a) for a in STORE.agents()]})


def _announce_rooms() -> None:
    publish({"kind": "rooms", "rooms": STORE.rooms()})


def _announce_tasks(why: str = "") -> None:
    """La coda va annunciata a ogni movimento: e' sempre sotto gli occhi."""
    publish({"kind": "tasks", "tasks": STORE.tasks(), "why": [why] if why else []})


def _announce_missions() -> None:
    publish(
        {
            "kind": "missions",
            "missions": [
                {**m, "running": m["id"] in set(missions.running())}
                for m in STORE.missions()
            ],
            "interrupted": [m["id"] for m in missions.interrupted(STORE)],
        }
    )


# ------------------------------------------------------------- routing

# Governed operating spine: one composition boundary for execution,
# memory, connectors, improvement, release and observability.

OPERATING_SPINE = RyzhukOperatingSpine.build(
    production=os.environ.get("RYZHUK_OS_PRODUCTION", "0") == "1"
)
GOVERNED_RUNTIME = GovernedAgentRuntime(
    STORE.contracts,
    authorize=lambda _request: is_admin(),
    observability=OPERATING_SPINE.observability,
    memory=OPERATING_SPINE.memory,
    gateway=Gateway(),
    cost_store=STORE,
    workflow_store=STORE.workflow_store,
)

ROUTES: list[tuple[str, re.Pattern, Callable[..., Any]]] = []


def route(method: str, pattern: str):
    def wrap(function):
        ROUTES.append((method, re.compile("^" + pattern + "$"), function))
        return function

    return wrap


@route("GET", "/api/state")
def _state(_match, _body, _query):
    return snapshot()


@route("GET", "/api/operating/health")
def _operating_health(_match, _body, _query):
    return OPERATING_SPINE.health()


@route("GET", "/api/operating/observability")
def _operating_observability(_match, _body, _query):
    return OPERATING_SPINE.observability.export()


def _operating_owned_agent(agent_id: str) -> dict | None:
    agent = STORE.agent(agent_id)
    if agent and agent.get("owner") == current_user_id():
        return agent
    return None


def _operating_text(body: dict, key: str, limit: int) -> str:
    if not isinstance(body, dict):
        raise ValueError("Richiesta non valida.")
    value = body.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Campo «{key}» obbligatorio (massimo {limit} caratteri).")
    return value.strip()


@route("GET", "/api/operating/handoffs")
def _operating_handoff_list(_match, _body, _query):
    if not is_admin():
        return {"error": "Solo il proprietario può gestire le consegne."}, 403
    orders = GOVERNED_RUNTIME.work_orders
    bus = GOVERNED_RUNTIME.bus
    agents = {
        a["id"]: {"id": a["id"], "name": a["name"], "enabled": a["enabled"]}
        for a in STORE.agents(owner=current_user_id())
        if a["owner"] == current_user_id()
    }
    visible = sorted(
        (o for o in orders.list() if o.assigned_agent in agents),
        key=lambda o: o.updated_at,
        reverse=True,
    )[:60]
    proposals = []
    for order in visible:
        for message in reversed(bus.handoffs_for(order.id)):
            if message.recipient not in agents or message.project_id != order.project_id:
                continue
            status = bus.status(message.message_id)
            stale = message.work_order_revision != order.revision or order.state != "assigned"
            proposals.append({
                **message.to_dict(),
                "status": "stale" if stale and status in {"pending", "acknowledged"} else status,
            })
            if len(proposals) >= 60:
                break
        if len(proposals) >= 60:
            break
    return {
        "agents": list(agents.values()),
        "orders": [
            {
                **o.to_dict(),
                "lastExecution": STORE.workflow_store.work_execution_status(o.id),
            }
            for o in visible
        ],
        "proposals": proposals,
    }


@route("GET", "/api/operating/handoffs/order/([^/]+)/memory-references")
def _operating_order_memory_references(match, _body, query):
    """Sole fonti del progetto locale dell'operatore, su richiesta esplicita."""
    if not is_admin():
        return {"error": "Solo il proprietario può leggere le fonti dell’incarico."}, 403
    try:
        order = GOVERNED_RUNTIME.work_orders.get(match.group(1))
    except ValueError:
        return {"error": "Incarico non trovato."}, 404
    if order.project_id != "locale-" + current_user_id() or not _operating_owned_agent(
        order.assigned_agent
    ):
        return {"error": "Incarico non trovato."}, 404

    q = (query.get("q") or [""])[0].strip()
    if len(q) > 160:
        return {"error": "La ricerca può avere al massimo 160 caratteri."}, 400
    notes = STORE.shared_memory.search(
        current_user(), q, levels=["project"], scope_id=order.project_id, limit=20
    )
    return {
        "scopeId": order.project_id,
        "references": [
            {
                **{k: row[k] for k in (
                    "id", "revision", "title", "sourceKind", "sourceRef", "actor", "status",
                )},
                "reference": f"memoria:{row['id']}@{row['revision']}",
            }
            for row in notes
        ],
    }


@route("POST", "/api/operating/handoffs/order")
def _operating_handoff_create_order(_match, body, _query):
    if not is_admin():
        return {"error": "Solo il proprietario può gestire le consegne."}, 403
    try:
        title = _operating_text(body, "titolo", 120)
        objective = _operating_text(body, "obiettivo", 2000)
        agent_id = _operating_text(body, "agente", 80)
        agent = _operating_owned_agent(agent_id)
        if not agent or not agent["enabled"]:
            return {"error": "Scegli un tuo agente attivo."}, 400
        if isinstance(body.get("budgetUsd"), bool):
            raise ValueError("Il tetto di spesa deve essere un numero non negativo.")
        budget_usd = float(body.get("budgetUsd") or 0)
        classification = DataClassification(body.get("riservatezza", "confidential"))
        owner_id = current_user_id()
        submission = None
        if "submissionId" in body:
            nonce = body["submissionId"]
            if not isinstance(nonce, str) or not re.fullmatch(r"[a-f0-9]{32}", nonce):
                raise ValueError("Identificatore dell’invio non valido.")
            order_id = "wo_" + hashlib.sha256(
                f"work-order:{owner_id}:{nonce}".encode()
            ).hexdigest()[:32]
            fields = json.dumps(
                [title, objective, agent_id, budget_usd, classification.value],
                ensure_ascii=True, separators=(",", ":"), allow_nan=False,
            )
            digest_data = (order_id + "\0" + fields).encode()
            fingerprint = hmac.new(TOKEN.encode(), digest_data, "sha256").hexdigest()
            submission = WorkOrderSubmission(order_id, owner_id, fingerprint)
        order = GOVERNED_RUNTIME.work_orders.create(
            project_id="locale-" + owner_id,
            title=title,
            objective=objective,
            assigned_agent=agent_id,
            budget_usd=budget_usd,
            data_classification=classification,
            submission=submission,
        )
        if not _operating_owned_agent(order.assigned_agent):
            return {"error": "L’incarico registrato non è più visibile per questo account."}, 409
    except WorkOrderSubmissionConflict as exc:
        return {"error": str(exc)}, 409
    except (TypeError, ValueError) as exc:
        return {"error": str(exc)}, 400
    return {"order": order.to_dict()}, 201


@route("POST", "/api/operating/handoffs")
def _operating_handoff_propose(_match, body, _query):
    if not is_admin():
        return {"error": "Solo il proprietario può gestire le consegne."}, 403
    if not isinstance(body, dict):
        return {"error": "Richiesta non valida."}, 400
    try:
        orders = GOVERNED_RUNTIME.work_orders
        order = orders.get(_operating_text(body, "incarico", 80))
        explicit_revision = "expectedRevision" in body
        revision = body.get("expectedRevision", order.revision)
        if type(revision) is not int or revision < 1:
            return {"error": "Versione dell’incarico non valida."}, 400
        sender = _operating_owned_agent(order.assigned_agent)
        recipient = _operating_owned_agent(_operating_text(body, "destinatario", 80))
        if not sender or not recipient or not recipient["enabled"]:
            return {"error": "Scegli un tuo agente attivo."}, 400
        nonce = body.get("submissionId", "")
        if "submissionId" in body and (
            not isinstance(nonce, str) or not re.fullmatch(r"[a-f0-9]{32}", nonce)
        ):
            return {"error": "Identificatore dell’invio non valido."}, 400
        coordinator = LeadAgent(
            work_orders=orders, bus=GOVERNED_RUNTIME.bus, context=GOVERNED_RUNTIME.context_broker,
            agents=tuple(AgentSpec(a["id"], a["name"], ()) for a in (sender, recipient)),
        )
        proposal_id = coordinator.send_from_panel(CommunicationPacket(
            sender="lead", recipient=recipient["id"], work_order_id=order.id,
            summary=_operating_text(body, "riepilogo", 240),
            requested_action=_operating_text(body, "prossimo passo", 500),
            artifact_refs=(_operating_text(body, "riferimento", 400),),
        ), operator_id=current_user_id(), expected_revision=revision, submission_id=nonce,
            require_original_revision=explicit_revision)
    except HandoffSubmissionConflict as exc:
        return {"error": str(exc)}, 409
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"proposalId": proposal_id}, 201


@route("POST", "/api/operating/handoffs/(msg_[a-f0-9]+)/decide")
def _operating_handoff_decide(match, body, _query):
    if not is_admin():
        return {"error": "Solo il proprietario può gestire le consegne."}, 403
    if not isinstance(body, dict):
        return {"error": "Richiesta non valida."}, 400
    bus, orders = GOVERNED_RUNTIME.bus, GOVERNED_RUNTIME.work_orders
    proposal_id = match.group(1)
    message = bus.message(proposal_id)
    if message is None or message.type != "handoff":
        return {"error": "Consegna non trovata."}, 404
    try:
        order = orders.get(message.task_id)
        recipient = _operating_owned_agent(message.recipient)
        if (not recipient or not _operating_owned_agent(order.assigned_agent)
                or order.project_id != message.project_id):
            return {"error": "Consegna non trovata."}, 404
        if body.get("azione") == "accetta":
            if not recipient["enabled"]:
                return {"error": "L’agente destinatario non è più attivo."}, 409
            updated = orders.accept_handoff(
                proposal_id, message.recipient, operator_id=current_user_id(),
            )
            return {"status": "accepted", "order": updated.to_dict()}
        if body.get("azione") == "rifiuta":
            reason = _operating_text(body, "motivo", 300)
            bus.reject(proposal_id, message.recipient, reason=reason, operator_id=current_user_id())
            return {"status": "rejected"}
        return {"error": "Azione sconosciuta."}, 400
    except ValueError:
        return {"error": "La consegna non è più disponibile. Ricarica e verifica lo stato."}, 409


@route("POST", "/api/operating/handoffs/order/([^/]+)/finish-saved")
def _operating_finish_saved(match, body, _query):
    if not is_admin():
        return {"error": "Solo il proprietario può registrare un risultato."}, 403
    position = body.get("position") if isinstance(body, dict) else None
    if type(position) is not int or position < 1:
        return {"error": "Posizione del salvataggio non valida."}, 400
    order_id = match.group(1)
    try:
        order = GOVERNED_RUNTIME.work_orders.get(order_id)
    except ValueError:
        return {"error": "Incarico non trovato."}, 404
    if not _operating_owned_agent(order.assigned_agent):
        return {"error": "Incarico non trovato."}, 404
    if GOVERNED_RUNTIME.durable is None:
        return {"error": "Ripresa non disponibile."}, 409
    try:
        saved = GOVERNED_RUNTIME.durable.finish_saved_execution(
            order_id, position, operator_id=current_user_id(),
        )
    except ValueError as error:
        return {"error": str(error)}, 409
    return {"status": saved.status, "position": saved.position}


@route("POST", "/api/operating/work-orders/([^/]+)/prepare")
def _operating_work_order_prepare(match, body, _query):
    if not is_admin():
        return {"error": "owner/admin approval required"}, 403
    if not isinstance(body, dict):
        return {"error": "Richiesta non valida."}, 400
    try:
        order = GOVERNED_RUNTIME.work_orders.get(match.group(1))
        if not _operating_owned_agent(order.assigned_agent):
            return {"error": "Incarico non trovato."}, 404
        preview_only = body.get("previewOnly") is True
        local_catalog = local_team.LocalPreviewCatalog("not_checked")
        if preview_only and order.data_classification in {
            DataClassification.PUBLIC, DataClassification.INTERNAL,
        }:
            local_catalog = local_team.preview_catalog()
        prepared = GOVERNED_RUNTIME.prepare(
            match.group(1),
            model_alias=str(body.get("modelAlias", "")).strip(),
            role=str(body.get("role", "")).strip(),
            include_context=not preview_only,
            preview_models=local_catalog.entries,
        )
        return {
            "workOrderId": prepared.work_order_id,
            "agentId": prepared.agent_id,
            "context": prepared.context,
            "modelId": prepared.model_id,
            "routeAllowed": prepared.route_allowed,
            "routeReason": prepared.route_reason,
            "routeDecision": prepared.route_decision,
            "estimatedCostUsd": prepared.estimated_cost_usd,
            "localInventory": any(e.model_id == prepared.model_id for e in local_catalog.entries),
            "localInventoryStatus": local_catalog.status,
        }
    except (RuntimeError, TypeError, ValueError) as exc:
        return {"error": str(exc)}, 400


@route("POST", "/api/operating/execute")
def _operating_execute(_match, body, _query):
    if not is_admin():
        return {"error": "owner/admin approval required"}, 403
    if not isinstance(body, dict):
        return {"error": "Richiesta non valida."}, 400
    try:
        order = GOVERNED_RUNTIME.work_orders.get(str(body.get("workOrderId", "")).strip())
    except ValueError:
        return {"error": "Incarico non trovato."}, 404
    if not _operating_owned_agent(order.assigned_agent):
        return {"error": "Incarico non trovato."}, 404
    try:
        if order.data_classification in {
            DataClassification.CONFIDENTIAL, DataClassification.RESTRICTED,
        }:
            return {"error": "Incarico riservato: questa rotta non attesta un modello isolato."}, 409
        request = ExecutionRequest(
            work_order_id=order.id,
            agent_id=order.assigned_agent,
            objective=order.objective,
            action=str(body.get("action") or order.objective),
            model_id=str(body.get("modelId", "")),
            connector_id=str(body.get("connectorId", "")),
            target=str(body.get("target", "local")),
            budget_usd=order.budget_usd,
            risk_level=str(body.get("riskLevel", "low")),
            expected_result="; ".join(order.acceptance_criteria),
            correlation_id=order.correlation_id or order.id,
            metadata=dict(body.get("metadata") or {}),
        )
        return OPERATING_SPINE.execution.submit(request).to_dict()
    except (TypeError, ValueError) as exc:
        return {"error": str(exc)}, 400


# ------------------------------------------------- terminal sessions (Task 2)


def _terminal_owner_only() -> tuple[dict, int] | None:
    """Una shell e il suo output sono del proprietario, come il WebSocket `/terminal`."""
    if not is_admin():
        return {"error": "solo il proprietario puo' usare i terminali"}, 403
    return None


@route("GET", "/api/terminal-sessions")
def _terminal_sessions_list(_match, _body, _query):
    if (denied := _terminal_owner_only()) is not None:
        return denied
    return {
        "sessions": TERMINAL_SESSIONS.list_sessions(),
        "profiles": terminal_sessions.available_profiles(),
    }


@route("POST", "/api/terminal-sessions")
def _terminal_sessions_create(_match, body, _query):
    if (denied := _terminal_owner_only()) is not None:
        return denied
    default_profile = "powershell" if os.name == "nt" else "default"
    profile = (body.get("profile") or default_profile).strip()
    cwd = (body.get("cwd") or "").strip() or str(project_root())
    if not Path(cwd).is_dir():
        return {"error": f"la cartella «{cwd}» non esiste o non e' una cartella"}, 400
    try:
        session_id = TERMINAL_SESSIONS.create(profile, cwd=cwd)
    except terminal.TerminalError as error:
        return {"error": str(error)}, 503
    return {"id": session_id, "profile": profile, "cwd": cwd}


@route("DELETE", "/api/terminal-sessions/([a-f0-9]+)")
def _terminal_sessions_close(match, _body, _query):
    if (denied := _terminal_owner_only()) is not None:
        return denied
    TERMINAL_SESSIONS.close(match.group(1))
    return {"closed": match.group(1)}


@route("GET", "/api/terminal-sessions/([a-f0-9]+)/reconnect")
def _terminal_sessions_reconnect(match, _body, _query):
    if (denied := _terminal_owner_only()) is not None:
        return denied
    session = TERMINAL_SESSIONS.get(match.group(1))
    if session is None:
        return {"error": "sessione sconosciuta"}, 404
    return {
        "id": match.group(1),
        "cursor": session.reconnect_cursor,
        "exitCode": session.exit_code,
        "alive": session.alive,
    }


# ---------------------------------- selettore di percorso e dati grafica (T-102)


def _fs_owner_only() -> tuple[dict, int] | None:
    """Le rotte `/api/fs/*` leggono il disco del computer: solo il proprietario."""
    if not is_admin():
        return {"error": "solo il proprietario puo' sfogliare il disco"}, 403
    return None


def _fs_authorized_roots() -> list[Path]:
    """Le cartelle «autorizzate»: progetto scelto, cartella dati, cartella del pacchetto."""
    return [
        project_root().resolve(strict=False),
        TOKEN_FILE.parent.resolve(strict=False),
        ROOT,
    ]


def _fs_query(query: dict, name: str) -> str:
    return (query.get(name) or [""])[0]


@route("GET", "/api/fs/places")
def _fs_places(_match, _body, _query):
    """Posizioni rapide del selettore: progetti, home/Desktop/Documenti/Download, unita', recenti."""
    if (denied := _fs_owner_only()) is not None:
        return denied
    return fs_browser.places(
        [
            ("Cartella progetto", project_root()),
            ("Dati di Ryzhuk OS", TOKEN_FILE.parent),
            ("Ryzhuk OS", ROOT),
        ]
    )


@route("GET", "/api/fs/list")
def _fs_list(_match, _body, query):
    """Il contenuto di una cartella (solo nomi e metadati, mai contenuto di file)."""
    if (denied := _fs_owner_only()) is not None:
        return denied
    try:
        return fs_browser.list_dir(
            _fs_query(query, "path"),
            files=_fs_query(query, "files") == "1",
            hidden=_fs_query(query, "hidden") == "1",
            extensions=fs_browser.parse_extensions(_fs_query(query, "ext")),
        )
    except fs_browser.FsError as error:
        return {"error": str(error)}, error.status


@route("GET", "/api/fs/check")
def _fs_check(_match, _body, query):
    """Un percorso e' usabile? Esiste, tipo, scrivibile, nel perimetro, ramo git."""
    if (denied := _fs_owner_only()) is not None:
        return denied
    try:
        result = fs_browser.check(
            _fs_query(query, "path"),
            "file" if _fs_query(query, "kind") == "file" else "dir",
            _fs_authorized_roots(),
        )
    except fs_browser.FsError as error:
        return {"error": str(error)}, error.status
    if result["ok"]:
        fs_browser.RECENTS.add(
            result["path"] if result["kind"] == "dir" else Path(result["path"]).parent
        )
    return result


@route("POST", "/api/fs/mkdir")
def _fs_mkdir(_match, body, _query):
    """Crea UNA cartella (il genitore deve esistere) e lo scrive nel registro."""
    if (denied := _fs_owner_only()) is not None:
        return denied
    try:
        result = fs_browser.make_dir(str(body.get("path") or ""))
    except fs_browser.FsError as error:
        return {"error": str(error)}, error.status
    STORE.note_action("cartella", "creata", None, result["path"])
    fs_browser.RECENTS.add(result["path"])
    return result


@route("GET", "/api/health")
def _health(_match, _body, _query):
    """Salute dei componenti di Ryzhuk OS, ciascuno con la sua frase."""
    return grafica_api.health_report(
        STORE, COMPUTE_CONTROL, scheduler=SCHEDULER, terminals=TERMINAL_SESSIONS
    )


@route("GET", "/api/errors")
def _errors(_match, _body, _query):
    """Il pannello errori: avvisi gravi, componenti non sani, passi di flusso falliti."""
    health = grafica_api.health_report(
        STORE, COMPUTE_CONTROL, scheduler=SCHEDULER, terminals=TERMINAL_SESSIONS
    )
    with RUNS_LOCK:
        runs = list(RUNS.values())
    return grafica_api.errors_report(health, alerts.recent(), runs)


@route("GET", "/api/models/active")
def _models_active(_match, _body, _query):
    """Il modello che la plancia sta usando ora (ultima chiamata registrata)."""
    return grafica_api.active_model(STORE)


@route("GET", "/api/compute/inventory")
def _compute_inventory(_match, _body, _query):
    return performance_inventory.collect_inventory().to_dict()


@route("GET", "/api/compute/profiles")
def _compute_profiles(_match, _body, _query):
    return compute_api.profiles_state()


# ------------------------------------------------- compute control (Task 17b)
#
# COMPUTE_CONTROL è costruito piu' in alto (prima di MODEL_LAB): qui restano
# solo le rotte che lo usano.


def _audit_control(action: str, outcome: str, detail: str) -> None:
    """Scrive sull'audit esistente senza mai impedire l'azione richiesta."""
    try:
        STORE.ledger.write(action, outcome, actor="operatore", detail=detail)
    except Exception:  # noqa: BLE001 - l'audit non blocca un arresto d'emergenza
        pass


def _confirmed(body) -> bool:
    """`_body()` può restituire qualsiasi JSON: solo un oggetto con confirm=True conta."""
    return isinstance(body, dict) and body.get("confirm") is True


@route("GET", "/api/compute/control-state")
def _compute_control_state(_match, _body, _query):
    return COMPUTE_CONTROL.control_state()


@route("POST", "/api/compute/kill-switch")
def _compute_kill_switch(_match, body, _query):
    if not _confirmed(body):
        return {"error": "il kill switch richiede confirm=true"}, 400
    reason = str(body.get("reason") or "arresto dal Control Center").strip()
    _audit_control("comando/kill-switch", "attivato", reason)
    return COMPUTE_CONTROL.kill_switch(reason=reason)


@route("POST", "/api/compute/kill-switch/release")
def _compute_kill_switch_release(_match, body, _query):
    if not _confirmed(body):
        return {"error": "la riabilitazione richiede confirm=true"}, 400
    COMPUTE_CONTROL.release_kill_switch()
    _audit_control("comando/kill-switch", "riabilitato", "")
    return {"active": False}


@route("GET", "/api/compute/recovery")
def _compute_recovery(_match, _body, query):
    scenario = (query.get("scenario") or [""])[0]
    if not scenario:
        return {"scenarios": COMPUTE_CONTROL.control_state()["recovery"]}
    try:
        return COMPUTE_CONTROL.recover(scenario)
    except Exception as error:  # noqa: BLE001 - scenario sconosciuto
        return {"error": str(error)}, 400


@route("GET", "/api/compute/watchdog")
def _compute_watchdog(_match, _body, _query):
    """Stato del tick autonomo: la sorveglianza non dipende dal client."""
    return COMPUTE_CONTROL.watchdog_status()


@route("POST", "/api/compute/watchdog/tick")
def _compute_watchdog_tick(_match, body, _query):
    """Forza un giro di sorveglianza con l'orologio indicato (operatore)."""
    hours = 0.0
    if isinstance(body, dict):
        try:
            hours = float(body.get("elapsedHours") or 0.0)
        except (TypeError, ValueError):
            return {"error": "elapsedHours deve essere un numero"}, 400
    outcome = COMPUTE_CONTROL.sweep(elapsed_hours=max(hours, 0.0))
    _audit_control("comando/watchdog", "giro", str(outcome))
    return outcome


@route("GET", "/api/compute/leases")
def _compute_leases(_match, _body, _query):
    """Le lease del processo, con costo, budget e stato di fatturazione."""
    state = COMPUTE_CONTROL.control_state()
    return {
        "leases": state["leases"],
        "persistent": state["persistent"],
        "billingStates": state["billingStates"],
    }


@route("POST", "/api/compute/leases")
def _compute_lease_register(_match, body, _query):
    """Iscrive una lease esistente alla sorveglianza del watchdog."""
    if not isinstance(body, dict) or not str(body.get("leaseId") or "").strip():
        return {"error": "serve leaseId"}, 400
    lease_id = str(body["leaseId"]).strip()
    try:
        hourly = Decimal(str(body.get("hourlyUsd") or "0"))
        budget = Decimal(str(body.get("budgetUsd") or "0"))
    except (InvalidOperation, ValueError):
        return {"error": "hourlyUsd e budgetUsd devono essere numeri"}, 400
    if budget <= 0:
        return {
            "error": "budgetUsd deve essere positivo: senza budget non c'e' sorveglianza"
        }, 400
    try:
        # La sorveglianza deve poter muovere una lease vera: se il broker non la
        # conosce, la iscrive ora invece di sorvegliare un fantasma.
        lease = COMPUTE_CONTROL.ensure_lease(
            lease_id,
            hourly_usd=hourly,
            budget_usd=budget,
            provider=str(body.get("provider") or "manual"),
            owner_id=str(body.get("ownerId") or "operatore"),
        )
    except Exception as error:  # noqa: BLE001 - nessun manager = rifiuto esplicito
        return {"error": str(error)}, 503
    watched = COMPUTE_CONTROL.register_lease(
        lease_id, hourly_usd=hourly, budget_usd=budget
    )
    _audit_control("comando/lease", "sorvegliata", lease_id)
    return {
        "leaseId": watched.lease_id,
        "budgetUsd": str(watched.watchdog.budget_usd),
        "state": lease.state.value,
    }


@route("GET", "/api/messages")
def _messages(_match, _body, query):
    thread = (query.get("thread") or [""])[0]
    rows = STORE.messages(thread)
    attached = STORE.attachments_in(thread)
    for row in rows:
        if row["id"] in attached:
            row["attachments"] = attached[row["id"]]
    if permissions.setting(STORE, "redazione_pii"):
        for row in rows:
            row["text"] = guardrails.redact(row.get("text") or "")
    return {"thread": thread, "messages": rows}


@route("POST", "/api/credentials")
def _add_credential(_match, body, _query):
    if not body.get("secret"):
        return {"error": "manca la chiave"}, 400
    credential = STORE.add_credential(
        body.get("provider") or "custom",
        body.get("label") or "",
        body["secret"],
        body.get("baseUrl") or "",
    )
    publish({"kind": "credentials", "credentials": STORE.credentials()})
    return {"credential": credential}


@route("DELETE", "/api/credentials/([a-f0-9]+)")
def _delete_credential(match, _body, _query):
    STORE.delete_credential(match.group(1))
    publish({"kind": "credentials", "credentials": STORE.credentials()})
    _announce_agents()
    return {"deleted": match.group(1)}


@route("GET", "/api/organization")
def _organization(_match, _body, _query):
    return ORGANIZATION.organization()


@route("PATCH", "/api/organization/director")
def _organization_director(_match, body, _query):
    try:
        agent = ORGANIZATION.configure_director(str(body.get("agentId") or "").strip())
    except ValueError as error:
        return {"error": str(error)}, 400
    return {"director": agent}


@route("PATCH", "/api/rooms/([a-f0-9]+)/leader")
def _room_leader(match, body, _query):
    if not owns(STORE.room(match.group(1))):
        return {"error": "stanza sconosciuta"}, 404
    try:
        agent = ORGANIZATION.configure_room_lead(match.group(1), str(body.get("agentId") or "").strip())
    except ValueError as error:
        return {"error": str(error)}, 400
    _announce_rooms()
    return {"leader": agent, "room": STORE.room(match.group(1))}


@route("GET", "/api/director/messages")
def _director_messages(_match, _body, _query):
    director = ORGANIZATION.director()
    if not director:
        return {"messages": [], "configured": False}
    return {"messages": STORE.messages("director:" + director["id"], 100), "configured": True}


def _accept_chat_submission(target: str, body: dict, deliver: Callable[[], dict]):
    """Give a repeated browser submission a receipt, not another model call."""
    if "submissionId" not in body:
        result = deliver()
        return (result, 400) if result.get("error") else result
    key = body["submissionId"]
    owner = current_user_id()
    if not owner:
        return {"error": "Manca l’identità dell’operatore."}, 401
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key):
        return {"error": "Identificatore dell’invio non valido."}, 400

    digest = hmac.new(TOKEN.encode(), digestmod="sha256")
    encoder = json.JSONEncoder(sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    for part in encoder.iterencode({k: v for k, v in body.items() if k != "submissionId"}):
        digest.update(part.encode())
    state = STORE.reserve_chat_submission(owner, key, target, digest.hexdigest())
    if state == "mismatch":
        return {"error": "L’identificatore è già legato a un altro invio."}, 409
    if state == "pending":
        return {"submission": "pending"}, 202
    if state == "accepted":
        return {"submission": "accepted", "duplicate": True}
    if state == "rejected":
        return {"submission": "rejected", "error": "L’invio precedente è stato rifiutato."}, 400

    result = deliver()
    accepted = not result.get("error")
    STORE.finish_chat_submission(owner, key, accepted=accepted)
    response = {**result, "submission": "accepted" if accepted else "rejected"}
    return response if accepted else (response, 400)


@route("POST", "/api/director/say")
def _director_say(_match, body, _query):
    if not isinstance(body, dict):
        return {"error": "Messaggio non valido."}, 400
    text = (body.get("text") or "").strip()
    wanted = body.get("attachments") or []
    if not text and not wanted:
        return {"error": "messaggio vuoto"}, 400
    attach = (lambda message_id: _save_attachments(message_id, wanted)) if wanted else None
    return _accept_chat_submission(
        "director", body, lambda: ORGANIZATION.director_chat(text or "(vedi allegati)", attach),
    )


@route("GET", "/api/agents")
def _list_agents(_match, _body, _query):
    return {"agents": [agent_view(a) for a in STORE.agents(owner=visible_owner())]}


@route("POST", "/api/agents")
def _add_agent(_match, body, _query):
    if not body.get("name"):
        return {"error": "manca il nome dell'agente"}, 400
    body = dict(body)
    body["owner"] = owner_of(body)
    agent = STORE.add_agent(**body)
    _announce_agents()
    return {"agent": agent_view(agent)}


@route("PATCH", "/api/agents/([a-f0-9]+)")
def _update_agent(match, body, _query):
    current = STORE.agent(match.group(1))
    if not owns(current):
        return {"error": "agente sconosciuto"}, 404
    new_provider = (body.get("provider") or "").strip()
    new_model = (body.get("model") or "").strip()
    if new_provider or new_model:
        # Escalation scelta apposta (cambio modello via PATCH), non il failover
        # automatico per errore del provider: il Governor chiede un motivo se
        # il modello richiesto costa piu' di quello attuale (T-008, punto
        # aperto di T-006).
        denial = HUB.check_model_escalation(
            current or {},
            new_provider or (current or {}).get("provider") or "",
            new_model or (current or {}).get("model") or "",
            reason=str(body.get("escalationReason") or "").strip(),
        )
        if denial:
            return {"error": denial}, 400
    agent = STORE.update_agent(match.group(1), **body)
    if not agent:
        return {"error": "agente sconosciuto"}, 404
    _announce_agents()
    return {"agent": agent_view(agent)}


@route("DELETE", "/api/agents/([a-f0-9]+)")
def _delete_agent(match, _body, _query):
    if not owns(STORE.agent(match.group(1))):
        return {"error": "agente sconosciuto"}, 404
    STORE.delete_agent(match.group(1))
    _announce_agents()
    _announce_rooms()
    return {"deleted": match.group(1)}


ALLEGATI = ROOT / "data" / "allegati"
MAX_ALLEGATO = 8 * 1024 * 1024  # 8 MB: oltre, non e' un allegato di chat
MAX_ALLEGATI = 6  # per messaggio


def _save_attachments(message_id: str, wanted: list[dict]) -> list[dict]:
    """Scrive i file sul disco e li lega al messaggio.

    Il contenuto sta in una cartella, non nel database: un database che
    ingrassa di immagini diventa lento per tutto il resto. Nel database resta
    il nome, il tipo, la misura e dove trovarlo.
    """
    saved = []
    folder = ALLEGATI / message_id
    for item in (wanted or [])[:MAX_ALLEGATI]:
        name = re.sub(r"[^A-Za-z0-9._\- ]", "_", (item.get("name") or "file"))[:120]
        mime = (item.get("mime") or "").strip()[:80]
        try:
            raw = base64.b64decode(item.get("data") or "", validate=False)
        except (ValueError, binascii.Error):
            continue
        if not raw or len(raw) > MAX_ALLEGATO:
            continue
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(raw)
        text = ""
        if not mime.startswith("image/"):
            # Un file di testo costa molto meno come testo che come figura,
            # e si legge meglio: viene messo nel messaggio, non allegato.
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = ""
        saved.append(
            STORE.add_attachment(message_id, name, mime, len(raw), str(path), text)
        )
    return saved


@route("POST", "/api/agents/([a-f0-9]+)/say")
def _say(match, body, _query):
    if not owns(STORE.agent(match.group(1))):
        return {"error": "agente sconosciuto"}, 404
    if not isinstance(body, dict):
        return {"error": "Messaggio non valido."}, 400
    text = (body.get("text") or "").strip()
    wanted = body.get("attachments") or []
    if not text and not wanted:
        return {"error": "messaggio vuoto"}, 400
    attach = (
        (lambda message_id: _save_attachments(message_id, wanted)) if wanted else None
    )
    agent_id = match.group(1)
    return _accept_chat_submission(
        "agent:" + agent_id, body,
        lambda: HUB.say_to_agent(agent_id, text or "(vedi allegati)", attach),
    )


@route("POST", "/api/rooms")
def _add_room(_match, body, _query):
    room = STORE.add_room(
        body.get("name") or "stanza",
        body.get("topic") or "",
        body.get("mode") or "manual",
        owner_of(body),
    )
    if body.get("members"):
        STORE.set_room_members(room["id"], body["members"])
        room = STORE.room(room["id"]) or room
    _announce_rooms()
    return {"room": room}


@route("PATCH", "/api/rooms/([a-f0-9]+)")
def _update_room(match, body, _query):
    if not owns(STORE.room(match.group(1))):
        return {"error": "stanza sconosciuta"}, 404
    room = STORE.update_room(match.group(1), **body)
    if room is None:
        return {"error": "stanza sconosciuta"}, 404
    if "members" in body:
        room = STORE.set_room_members(match.group(1), body["members"] or [])
    _announce_rooms()
    return {"room": room}


@route("DELETE", "/api/rooms/([a-f0-9]+)")
def _delete_room(match, _body, _query):
    if not owns(STORE.room(match.group(1))):
        return {"error": "stanza sconosciuta"}, 404
    STORE.delete_room(match.group(1))
    _announce_rooms()
    return {"deleted": match.group(1)}


@route("POST", "/api/rooms/([a-f0-9]+)/say")
def _room_say(match, body, _query):
    if not owns(STORE.room(match.group(1))):
        return {"error": "stanza sconosciuta"}, 404
    if not isinstance(body, dict):
        return {"error": "Messaggio non valido."}, 400
    text = (body.get("text") or "").strip()
    wanted = body.get("attachments") or []
    if not text and not wanted:
        return {"error": "messaggio vuoto"}, 400
    attach = (
        (lambda message_id: _save_attachments(message_id, wanted)) if wanted else None
    )
    room_id = match.group(1)

    def deliver():
        room = STORE.room(room_id)
        if room and ORGANIZATION.room_lead(room):
            return ORGANIZATION.room_chat(room_id, text or "(vedi allegati)", attach)
        result = HUB.room_say(room_id, text or "(vedi allegati)", attach)
        if not result.get("error") and body.get("thenTurn"):
            HUB.room_turn(room_id, body.get("speakers"), body.get("rounds") or 1)
        return result

    return _accept_chat_submission("room:" + room_id, body, deliver)


@route("POST", "/api/rooms/([a-f0-9]+)/turn")
def _room_turn(match, body, _query):
    if not owns(STORE.room(match.group(1))):
        return {"error": "stanza sconosciuta"}, 404
    result = HUB.room_turn(
        match.group(1), body.get("speakers"), body.get("rounds") or 1
    )
    return (result, 400) if result.get("error") else result


@route("POST", "/api/rooms/([a-f0-9]+)/stop")
def _room_stop(match, _body, _query):
    return HUB.stop_room(match.group(1))


@route("POST", "/api/jobs/([a-f0-9]+)/stop")
def _job_stop(match, _body, _query):
    return HUB.stop(match.group(1))


# ------------------------------------------- autenticazione e utenti


@route("POST", "/api/login")
def _login(_match, body, _query):
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    row = STORE.user_by_username(username)
    if not row or not auth.verify_password(password, row["password"]):
        return {"error": "nome utente o password errati"}, 401
    token = _create_session(row["id"])
    return {"token": token, "user": STORE.user(row["id"])}


@route("POST", "/api/logout")
def _logout(_match, body, _query):
    token = body.get("token") or ""
    with SESSIONS_LOCK:
        SESSIONS.pop(token, None)
    return {"ok": True}


@route("GET", "/api/session")
def _session(_match, _body, _query):
    return {"user": current_user()}


# ------------------------------------------------------------- SSO (OIDC)
#
# L'ingresso con un provider esterno. Lo stato e il nonce vivono in memoria
# con una scadenza breve: sono l'anello che lega la richiesta di authorize
# alla risposta del provider, e non devono sopravvivere a lungo.

SSO_STATES: dict[str, dict] = {}
SSO_STATES_LOCK = threading.Lock()
SSO_STATE_TTL = 600.0  # secondi: dieci minuti per completare il giro


class _Redirect:
    def __init__(self, location: str, status: int = 302):
        self.location = location
        self.status = status


def _redirect_uri() -> str:
    return (
        os.environ.get("RYZHUK_OS_OIDC_REDIRECT_URI")
        or f"http://localhost:{PORT}/api/sso/callback"
    )


@route("GET", "/api/sso/status")
def _sso_status(_match, _body, _query):
    cfg = sso.configured()
    return {"configured": bool(cfg), "issuer": (cfg or {}).get("issuer", "")}


@route("GET", "/api/sso/authorize")
def _sso_authorize(_match, _body, _query):
    cfg = sso.configured()
    if not cfg:
        return {
            "error": "SSO non configurato: imposta RYZHUK_OS_OIDC_ISSUER,"
            " _CLIENT_ID e _CLIENT_SECRET"
        }, 400
    try:
        config = sso.discover(cfg["issuer"])
    except Exception as error:  # noqa: BLE001
        return {"error": "discovery fallita: " + str(error)}, 502
    state = auth.new_token()
    nonce = auth.new_token()
    with SSO_STATES_LOCK:
        SSO_STATES[state] = {"nonce": nonce, "issuer": cfg["issuer"], "at": time.time()}
    url = sso.authorization_url(config, cfg["clientId"], _redirect_uri(), state, nonce)
    return {"authorizationUrl": url, "state": state}


@route("GET", "/api/sso/callback")
def _sso_callback(_match, _body, query):
    code = (query.get("code") or [""])[0]
    state = (query.get("state") or [""])[0]
    with SSO_STATES_LOCK:
        entry = SSO_STATES.pop(state, None)
    if not entry or time.time() - entry["at"] > SSO_STATE_TTL:
        return {"error": "stato SSO sconosciuto o scaduto"}, 400
    cfg = sso.configured()
    if not cfg:
        return {"error": "SSO non piu' configurato"}, 400
    try:
        config = sso.discover(cfg["issuer"])
        tokens = sso.exchange(
            config, cfg["clientId"], cfg["clientSecret"], code, _redirect_uri()
        )
    except Exception as error:  # noqa: BLE001
        return {"error": "scambio codice fallito: " + str(error)}, 502
    id_token = tokens.get("id_token") or ""
    if not id_token:
        return {"error": "il provider non ha restituito id_token"}, 502
    alg = sso.alg_of(id_token)
    try:
        public_key = None
        if alg == "RS256":
            jwks = sso.fetch_jwks(config)
            public_key = sso.jwks_to_pem(jwks, sso.kid_of(id_token))
        claims = sso.verify_id_token(
            id_token,
            client_id=cfg["clientId"],
            issuer=cfg["issuer"],
            nonce=entry["nonce"],
            secret=cfg["clientSecret"] if alg == "HS256" else None,
            public_key_pem=public_key,
        )
    except Exception as error:  # noqa: BLE001
        return {"error": "id_token non valido: " + str(error)}, 401
    username = sso.username_from_claims(claims)
    if not username:
        return {"error": "il provider non ha fornito un identificativo"}, 401
    user = STORE.user_by_username(username)
    if not user:
        user = STORE.add_user(
            username, auth.hash_password(auth.new_token()), "operator"
        )
        if not user:
            return {"error": "impossibile creare l'utente " + username}, 500
    token = _create_session(user["id"])
    if (query.get("json") or [""])[0] == "1":
        return {"token": token, "user": STORE.user(user["id"])}
    return _Redirect("/?token=" + token)


@route("GET", "/api/keys")
def _api_keys(_match, _body, _query):
    user = current_user()
    if user is None:
        return {"keys": []}
    if user.get("role") == "admin":
        return {"keys": [k for u in STORE.users() for k in STORE.api_keys(u["id"])]}
    return {"keys": STORE.api_keys(user["id"])}


@route("POST", "/api/keys")
def _add_api_key(_match, body, _query):
    user = current_user()
    if user is None:
        return {"error": "non autenticato"}, 401
    name = (body.get("name") or "").strip()
    scopes = body.get("scopes") or ["all"]
    if not isinstance(scopes, list):
        return {"error": "scopes deve essere una lista"}, 400
    token = auth.new_token()
    key = STORE.add_api_key(user["id"], name, auth.hash_token(token), scopes)
    return {"key": {**key, "token": token}}  # il token si vede una volta sola


@route("DELETE", "/api/keys/([a-f0-9]+)")
def _delete_api_key(match, _body, _query):
    user = current_user()
    key = STORE.api_key(match.group(1))
    if not key:
        return {"error": "chiave sconosciuta"}, 404
    if user is None or (user.get("role") != "admin" and key["userId"] != user["id"]):
        return {"error": "non e' la tua chiave"}, 403
    STORE.delete_api_key(match.group(1))
    return {"deleted": match.group(1)}


@route("GET", "/api/labels")
def _labels(_match, _body, _query):
    return {"labels": STORE.labels()}


@route("POST", "/api/labels")
def _set_label(_match, body, _query):
    resource = (body.get("resource") or "").strip()
    if not resource:
        return {"error": "manca la risorsa (agent:<id> o room:<id>)"}, 400
    return {
        "label": STORE.set_label(
            resource, pinned=body.get("pinned"), tags=body.get("tags")
        )
    }


@route("POST", "/api/export")
def _export(_match, body, _query):
    fmt = body.get("format") or "json"
    if fmt not in ("json", "csv"):
        return {"error": "formato sconosciuto (json o csv)"}, 400
    thread = (body.get("thread") or "").strip()
    content = datasets.conversation_export(STORE, thread, fmt)
    return {
        "content": content,
        "format": fmt,
        "filename": (thread.replace(":", "_") or "tutte") + "." + fmt,
    }


@route("POST", "/api/stt")
def _stt(_match, body, _query):
    timeout = float((body or {}).get("timeout") or 8.0)
    return stt.listen(timeout)


@route("GET", "/api/users")
def _users(_match, _body, _query):
    if not is_admin():
        return {"error": "solo l'amministratore vede gli utenti"}, 403
    return {"users": STORE.users()}


@route("POST", "/api/users")
def _add_user(_match, body, _query):
    if not is_admin():
        return {"error": "solo l'amministratore crea gli utenti"}, 403
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return {"error": "servono nome utente e password"}, 400
    user = STORE.add_user(
        username, auth.hash_password(password), body.get("role") or "operator"
    )
    if not user:
        return {"error": "nome utente gia' in uso"}, 409
    return {"user": user}


@route("PATCH", "/api/users/([a-f0-9]+)")
def _update_user(match, body, _query):
    if not is_admin():
        return {"error": "solo l'amministratore modifica gli utenti"}, 403
    fields = {}
    if body.get("password"):
        fields["password"] = auth.hash_password(body["password"])
    if body.get("role") in ("admin", "operator"):
        fields["role"] = body["role"]
    user = STORE.update_user(match.group(1), **fields)
    if not user:
        return {"error": "utente sconosciuto"}, 404
    return {"user": user}


@route("DELETE", "/api/users/([a-f0-9]+)")
def _delete_user(match, _body, _query):
    if not is_admin():
        return {"error": "solo l'amministratore elimina gli utenti"}, 403
    if match.group(1) == current_user_id():
        return {"error": "non puoi eliminare te stesso"}, 400
    if not STORE.delete_user(match.group(1)):
        return {"error": "utente sconosciuto"}, 404
    return {"deleted": match.group(1)}


# ------------------------------------------- flussi di lavoro

RUNS: dict[str, workflows.Run] = {}
RUNS_LOCK = threading.Lock()


def _finish_run(run: workflows.Run) -> None:
    try:
        run.run()
    finally:
        with RUNS_LOCK:
            RUNS.pop(run.id, None)


@route("GET", "/api/workflows")
def _workflows(_match, _body, _query):
    return {"workflows": STORE.workflows(owner=visible_owner())}


@route("GET", "/api/workflows/presets")
def _workflow_presets(_match, _body, _query):
    """I flussi pronti da cui partire: nome, descrizione e grafo da riempire."""
    return {"presets": workflows.list_presets()}


@route("POST", "/api/workflows")
def _add_workflow(_match, body, _query):
    name = (body.get("name") or "").strip()
    if not name:
        return {"error": "manca il nome del flusso"}, 400
    graph = body.get("graph") or {}
    try:
        workflows.validate(graph)
    except workflows.InvalidGraph as error:
        return {"error": str(error)}, 400
    return {"workflow": STORE.add_workflow(name, graph, owner_of(body))}


@route("PATCH", "/api/workflows/([a-f0-9]+)")
def _update_workflow(match, body, _query):
    if not owns(STORE.workflow(match.group(1))):
        return {"error": "flusso sconosciuto"}, 404
    fields = {}
    if "name" in body:
        fields["name"] = (body.get("name") or "").strip()
    if "graph" in body:
        try:
            workflows.validate(body["graph"])
        except workflows.InvalidGraph as error:
            return {"error": str(error)}, 400
        fields["graph"] = body["graph"]
    workflow = STORE.update_workflow(match.group(1), **fields)
    if not workflow:
        return {"error": "flusso sconosciuto"}, 404
    return {"workflow": workflow}


@route("DELETE", "/api/workflows/([a-f0-9]+)")
def _delete_workflow(match, _body, _query):
    if not owns(STORE.workflow(match.group(1))):
        return {"error": "flusso sconosciuto"}, 404
    STORE.delete_workflow(match.group(1))
    return {"deleted": match.group(1)}


@route("POST", "/api/workflows/([a-f0-9]+)/run")
def _run_workflow(match, _body, _query):
    workflow = STORE.workflow(match.group(1))
    if not workflow or not owns(workflow):
        return {"error": "flusso sconosciuto"}, 404
    try:
        workflows.validate(workflow["graph"])
    except workflows.InvalidGraph as error:
        return {"error": str(error)}, 400
    run = workflows.Run(STORE, HUB, publish, workflow["graph"])
    with RUNS_LOCK:
        RUNS[run.id] = run
    threading.Thread(target=_finish_run, args=(run,), daemon=True).start()
    return {"runId": run.id}


@route("POST", "/api/workflows/([a-f0-9]+)/trigger")
def _trigger_workflow(match, body, _query):
    """Webhook: avvia il flusso da fuori, con un testo in ingresso ({{INPUT}})."""
    workflow = STORE.workflow(match.group(1))
    if not workflow or not owns(workflow):
        return {"error": "flusso sconosciuto"}, 404
    try:
        workflows.validate(workflow["graph"])
    except workflows.InvalidGraph as error:
        return {"error": str(error)}, 400
    inputs = dict(body.get("inputs") or {})
    if body.get("text"):
        inputs["INPUT"] = body.get("text")
    run = workflows.Run(STORE, HUB, publish, workflow["graph"], inputs=inputs)
    with RUNS_LOCK:
        RUNS[run.id] = run
    threading.Thread(target=_finish_run, args=(run,), daemon=True).start()
    return {"runId": run.id}


@route("POST", "/api/openapi/discover")
def _openapi_discover(_match, body, _query):
    """Dalla specifica OpenAPI (JSON o URL) all'elenco delle operazioni."""
    spec = body.get("spec")
    url = (body.get("url") or "").strip()
    if spec is None and url:
        try:
            spec = openapi.fetch(url)
        except Exception as error:  # noqa: BLE001 - rete fuori, risposta chiara
            return {"error": f"scarico fallito: {error}"}, 502
    if not isinstance(spec, dict):
        return {"error": "serve una specifica OpenAPI (spec o url)"}, 400
    return {"tools": openapi.parse(spec)}


@route("POST", "/api/workflows/runs/([a-f0-9]+)/approve")
def _approve_workflow(match, body, _query):
    with RUNS_LOCK:
        run = RUNS.get(match.group(1))
    if not run:
        return {"error": "esecuzione sconosciuta"}, 404
    run.approve(bool(body.get("approved", True)))
    return {"ok": True}


@route("POST", "/api/workflows/runs/([a-f0-9]+)/stop")
def _stop_workflow(match, _body, _query):
    with RUNS_LOCK:
        run = RUNS.get(match.group(1))
    if not run:
        return {"error": "esecuzione sconosciuta"}, 404
    run.stop()
    return {"ok": True}


@route("POST", "/api/missions")
def _mission(_match, body, _query):
    """Affida un obiettivo a un agente, che si organizza la squadra."""
    boss = STORE.agent(body.get("boss") or "")
    if not boss:
        return {"error": "capo sconosciuto: serve l'id di un agente"}, 400
    objective = (body.get("objective") or "").strip()
    if not objective:
        return {"error": "manca l'obiettivo"}, 400
    limits = missions.Limits(
        max_rounds=body.get("maxRounds") or 0,
        max_agents=body.get("maxAgents") or 0,
        max_room_rounds=body.get("maxRoomRounds") or 0,
        action_timeout=body.get("actionTimeout") or 0.0,
        max_depth=body.get("maxDepth") or 0,
        allow_terminal=bool(body.get("allowTerminal")),
        allow_browser=bool(body.get("allowBrowser")),
    )
    started = missions.start(STORE, HUB, publish, boss, objective, limits)
    _announce_agents()
    _announce_missions()
    return started


@route("POST", "/api/route")
def _route(_match, body, _query):
    """Il router: sceglie a quale modello girare una richiesta e la inoltra."""
    text = (body.get("text") or "").strip()
    if not text:
        return {"error": "manca il testo"}, 400
    router_agent = STORE.agent(body.get("router") or "")
    if not router_agent or not router_agent.get("enabled"):
        router_agent = next(
            (
                a
                for a in STORE.agents()
                if a.get("enabled") and (a.get("role") or "").strip() == "router"
            ),
            None,
        )
    if not router_agent:
        return {
            "error": "nessun agente router: creane uno col ruolo «router»"
            " o indicane l'id con `router`"
        }, 400
    if permissions.state(STORE, router_agent, "instradare") == permissions.OFF:
        return {"error": "il permesso «instradare» e' spento per questo agente"}, 400
    return router.route(STORE, HUB, text, router_agent)


def _announce_servers() -> None:
    publish(
        {"kind": "servers", "servers": [server_view(row) for row in STORE.servers()]}
    )


@route("GET", "/api/servers")
def _servers(_match, _body, _query):
    return {"servers": [server_view(row) for row in STORE.servers()]}


@route("POST", "/api/servers")
def _add_server(_match, body, _query):
    name = (body.get("name") or "").strip()
    command = (body.get("command") or "").strip()
    if not name or not command:
        return {"error": "servono un nome e un comando"}, 400
    if STORE.server(name):
        return {"error": f"esiste gia' un connettore di nome {name}"}, 400
    row = STORE.add_server(
        name, command, body.get("env") or {}, (body.get("cwd") or "").strip()
    )
    _announce_servers()
    return {"server": server_view(row)}


@route("PATCH", "/api/servers/([a-f0-9]+)")
def _update_server(match, body, _query):
    row = STORE.update_server(match.group(1), **body)
    if not row:
        return {"error": "connettore sconosciuto"}, 404
    connectors.forget(row["name"])  # riparte con la configurazione nuova
    _announce_servers()
    return {"server": server_view(row)}


@route("DELETE", "/api/servers/([a-f0-9]+)")
def _delete_server(match, _body, _query):
    row = STORE.server(match.group(1))
    if row:
        connectors.forget(row["name"])
        STORE.delete_server(row["id"])
    _announce_servers()
    return {"deleted": match.group(1)}


@route("POST", "/api/servers/([a-f0-9]+)/probe")
def _probe_server(match, _body, _query):
    """Accende il connettore e chiede l'elenco: e' la prova che funziona."""
    row = STORE.server(match.group(1))
    if not row:
        return {"error": "connettore sconosciuto"}, 404
    connector = connectors.get({**row, "env": STORE.server_env(row["id"])})
    try:
        found = connector.open()
    except connectors.ConnectorError as error:
        _announce_servers()
        return {"error": str(error), "server": server_view(row)}, 200
    _announce_servers()
    return {"tools": found, "server": server_view(row)}


# ------------------------------------------------ materiale per i modelli


def dataset_folder() -> Path:
    return ROOT / "data" / "dataset"


@route("GET", "/api/dataset")
def _dataset(_match, _body, _query):
    """Cosa e' gia' stato esportato, e quanto pesa."""
    folder = dataset_folder()
    files = []
    if folder.exists():
        for path in sorted(folder.iterdir()):
            if path.is_file():
                files.append(
                    {
                        "name": path.name,
                        "size": path.stat().st_size,
                        "at": round(path.stat().st_mtime, 3),
                    }
                )
    return {"folder": str(folder), "files": files, "kinds": list(datasets.FILES)}


@route("POST", "/api/dataset/export")
def _dataset_export(_match, body, _query):
    kinds = body.get("kinds") or None
    result = datasets.export(STORE, dataset_folder(), kinds)
    STORE.note_action(
        "dataset",
        "fatto",
        None,
        "esportato " + ", ".join(f"{k}:{v}" for k, v in result["counts"].items()),
        actor="operatore",
    )
    publish({"kind": "panel"})
    return result


# ----------------------------------------------------- file del progetto


def project_root() -> Path:
    """La cartella scelta nel pannello, o quella di Ryzhuk OS se non ne hai scelta."""
    wanted = (permissions.setting(STORE, "cartella_progetto") or "").strip()
    return Path(wanted) if wanted else ROOT


WATCHER = project_files.Watcher(project_root, publish)
SCHEDULER = schedules.Scheduler(STORE, HUB, publish)
TELEGRAM = channels.Telegram(STORE, HUB)


@route("GET", "/api/files/tree")
def _file_tree(_match, _body, _query):
    try:
        return {
            "root": str(project_root()),
            "entries": project_files.tree(project_root()),
        }
    except project_files.FileError as error:
        return {"error": str(error), "root": str(project_root())}, 400


@route("GET", "/api/files")
def _file_read(_match, _body, query):
    try:
        return project_files.read(project_root(), (query.get("path") or [""])[0])
    except project_files.FileError as error:
        return {"error": str(error)}, 400


@route("POST", "/api/files")
def _file_write(_match, body, _query):
    """Salvataggio dal pannello: sei tu, e resta scritto nel registro."""
    try:
        saved = project_files.write(
            project_root(),
            body.get("path") or "",
            body.get("text") or "",
            body.get("mtime"),
            body.get("sha256") or None,
        )
    except project_files.FileError as error:
        return {"error": str(error)}, 409
    STORE.note_action("file", "fatto", None, f"salvato { body.get('path')}", actor="operatore")
    publish(
        {
            "kind": "fileChanged",
            "changes": [
                {"path": saved["path"], "change": "modificato", "by": "operatore"}
            ],
        }
    )
    return saved


@route("GET", "/api/ledger")
def _ledger(_match, _body, query):
    """Il registro firmato: si legge, non si scrive."""
    limit = int((query.get("limit") or ["200"])[0])
    actor = (query.get("actor") or [""])[0]
    return {
        "rows": STORE.ledger.read(limit, actor),
        "head": STORE.ledger.head(),
        "file": str(STORE.ledger.path),
    }


@route("GET", "/api/ledger/verify")
def _ledger_verify(_match, _body, _query):
    return STORE.ledger.verify()


# ------------------------------------------------- pannello di controllo


@route("GET", "/api/panel")
def _panel(_match, _body, _query):
    """Tutto cio' che si puo' accendere, spegnere, regolare o rivedere."""
    data = permissions.panel(STORE, STORE.agents())
    return {
        **data,
        "me": current_user() or {"username": "admin", "role": "admin"},
        "users": STORE.users() if is_admin() else [],
        "waiting": HUB.gate.waiting(),
        "audit": STORE.audit(60),
        "proposals": STORE.proposals(20),
        "servers": [server_view(row) for row in STORE.servers()],
        "spentToday": STORE.spent_today(),
        "paused": bool(permissions.setting(STORE, "pausa")),
    }


@route("GET", "/api/features")
def _features(_match, _body, _query):
    """I feature flag: stato effettivo, default e se qualcuno li ha toccati."""
    return {"features": feature_flags.all_flags(STORE)}


@route("POST", "/api/features/([a-z_]+)")
def _set_feature(match, body, _query):
    """Accende o spegne un flag: solo il proprietario (admin)."""
    if not is_admin():
        return {"error": "solo il proprietario cambia i feature flag"}, 403
    name = match.group(1)
    if not feature_flags.known(name):
        return {"error": f"flag sconosciuto: {name}"}, 404
    value = bool(body.get("enabled", True))
    feature_flags.set_flag(STORE, name, value)
    return {"flag": name, "enabled": value}


@route("POST", "/api/features/([a-z_]+)/reset")
def _reset_feature(match, _body, _query):
    """Torna al default (rollback): solo il proprietario."""
    if not is_admin():
        return {"error": "solo il proprietario cambia i feature flag"}, 403
    name = match.group(1)
    if not feature_flags.known(name):
        return {"error": f"flag sconosciuto: {name}"}, 404
    feature_flags.reset(STORE, name)
    return {"flag": name, "enabled": feature_flags.enabled(STORE, name)}


@route("GET", "/api/surfaces")
def _surfaces(_match, _body, _query):
    """Il registro unico delle superfici UI: sezioni e pagine.

    Filtrato per ruolo (T-014): una sezione le cui pagine sono tutte
    owner-only (`assistente`, oggi) non compare affatto per chi non e' il
    proprietario, invece di restare visibile ma con la pagina inaccessibile.
    """
    role = "owner" if is_admin() else "staff"
    return {"sections": surfaces.sections_for(role)}


def _assistant_forward(method: str, match, body: dict, query: dict) -> tuple[dict, int]:
    """Un solo posto per le 4 rotte proxy sotto (T-014): stessa politica di
    accesso, stesso degrado a 503 quando il servizio non risponde o non e'
    configurato (D7 - mai un errore bloccante per il pannello)."""
    if not is_admin():
        return {"error": "solo il proprietario puo' usare Ryzhuk Assistant"}, 403
    sub_path = match.group(1)
    payload = (
        json.dumps(body, ensure_ascii=False).encode("utf-8")
        if method in ("POST", "PATCH") and body
        else None
    )
    try:
        status, _headers, content = assistant_proxy.forward(
            method, sub_path, payload, query
        )
    except assistant_proxy.InvalidPath:
        return {"error": "invalid_path"}, 400
    except assistant_proxy.AssistantNotConfigured:
        return {"state": "assistant_not_configured"}, 503
    except assistant_proxy.AssistantOffline:
        return {"state": "assistant_offline"}, 503
    if not content:
        return {}, status
    try:
        return json.loads(content.decode("utf-8")), status
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"error": "risposta non valida dal servizio Assistant"}, 502


@route("GET", "/api/assistant/v1/(.+)")
def _assistant_proxy_get(match, body, query):
    """Inoltra a GET /v1/assistant/<resto> del servizio .NET separato (T-013).

    Nessuna logica dell'assistente qui (ADR-077): solo proprietario, solo
    inoltro (`assistant_proxy.py`). Copre /status, /config, /graph, /models,
    ecc. - tutto cio' che T-013 e i blocchi successivi (T-015...T-020)
    espongono sotto lo stesso prefisso, senza una nuova rotta per ciascuno.
    """
    return _assistant_forward("GET", match, body, query)


@route("POST", "/api/assistant/v1/(.+)")
def _assistant_proxy_post(match, body, query):
    """Inoltra a POST /v1/assistant/<resto> (start/pause/stop e successivi)."""
    return _assistant_forward("POST", match, body, query)


@route("PATCH", "/api/assistant/v1/(.+)")
def _assistant_proxy_patch(match, body, query):
    """Inoltra a PATCH /v1/assistant/<resto> (config e successivi)."""
    return _assistant_forward("PATCH", match, body, query)


@route("DELETE", "/api/assistant/v1/(.+)")
def _assistant_proxy_delete(match, body, query):
    """Inoltra a DELETE /v1/assistant/<resto> (blocchi successivi, T-016+)."""
    return _assistant_forward("DELETE", match, body, query)


@route("GET", "/api/design-tokens")
def _design_tokens(_match, _body, _query):
    """I preset di design token riusabili e verificati."""
    return {"presets": design_tokens.list_presets()}


# --------------------------------- Ryzhuk Assistant Adapter (T-017/AS-5) --
#
# Direzione opposta al proxy T-013/T-014 qui sopra: li' e' il pannello
# (browser, token/sessione del proprietario) a inoltrare verso l'Assistant
# Service; qui e' l'Assistant Service a osservare/usare/comandare Ryzhuk OS
# (RFC-008 §3.2, §5). Autenticazione diversa e gestita in `_dispatch`
# (token peer, `Authorization: Bearer`, mai il token del pannello): nessuna
# di queste funzioni chiama `is_admin()` o legge `current_user()`. Nessuna
# logica dell'assistente vive qui: solo esposizione controllata di funzioni
# di Ryzhuk OS gia' esistenti (`assistant_adapter.py`).


def _adapter_guard() -> tuple[Any, tuple[dict, int] | None]:
    """Il controllo comune a ogni rotta che scrive: emergenza, poi origine (D2).

    Ritorna `(origin, None)` se la richiesta puo' proseguire, oppure
    `(None, (corpo, status))` con la risposta d'errore gia' pronta - le rotte
    di sola lettura (identity/state/graph) non lo chiamano affatto."""
    if assistant_adapter.writes_blocked(STORE, COMPUTE_CONTROL):
        return None, (
            {"error": "Ryzhuk OS ha bloccato le scritture (emergenza attiva)"},
            423,
        )
    try:
        origin = assistant_adapter.parse_origin(current_headers())
        assistant_adapter.guard_not_untrusted(origin)
    except assistant_adapter.UntrustedOrigin as error:
        return None, ({"error": str(error)}, 403)
    except assistant_adapter.MissingOrigin as error:
        return None, ({"error": str(error)}, 400)
    return origin, None


def _adapter_require_capability(
    capability_key: str, origin: Any
) -> tuple[dict, int] | None:
    """Revisione Director (B3): nessuna rotta dell'Adapter consultava i
    livelli di `ryzhuk-assistant` sincronizzati da `PUT .../permissions` - la
    sincronizzazione non aveva alcun effetto. Le rotte di scrittura/azione
    chiamano questo controllo DOPO `_adapter_guard()`: OFF nega con 403
    `{error, capability}` e finisce nel registro firmato; ASK e ON passano -
    queste rotte sono gia' proposte (task/proposal, mai eseguite qui) o
    letture, quindi non serve una conferma dal vivo in piu' a questo livello.
    Ritorna `None` se la richiesta puo' proseguire."""
    if (
        permissions.assistant_levels(STORE).get(capability_key, permissions.OFF)
        != permissions.OFF
    ):
        return None
    STORE.note_action(
        "permessi_assistant",
        "negato",
        {"id": "ryzhuk-assistant", "name": "Ryzhuk Assistant"},
        f"capacita' «{capability_key}» spenta per Ryzhuk Assistant",
        origin.command_id if origin else "",
    )
    return {
        "error": f"capacita' «{capability_key}» spenta per Ryzhuk Assistant",
        "capability": capability_key,
    }, 403


@route("GET", "/api/assistant-adapter/v1/identity")
def _adapter_identity(_match, _body, _query):
    """La peer card (`rz.integration.peer` 1.0): chi risponde, cosa espone."""
    return assistant_adapter.identity(__version__)


@route("GET", "/api/assistant-adapter/v1/state")
def _adapter_state(_match, _body, _query):
    """Riepilogo reale: salute, Governor, uffici, flussi, modelli, tool, task."""
    return assistant_adapter.state_summary(STORE, __version__, COMPUTE_CONTROL)


@route("GET", "/api/assistant-adapter/v1/graph")
def _adapter_graph(_match, _body, _query):
    """Nodi e archi (`rz.data.neural_core_node`/`edge`) da registri reali."""
    return assistant_adapter.build_graph(STORE, __version__)


@route("POST", "/api/assistant-adapter/v1/tasks")
def _adapter_create_task(_match, body, _query):
    """Crea un task per un ufficio - o, su `self_initiative`, lo mette in
    attesa nell'Owner Inbox invece di eseguirlo (202, D2).

    Capacita' controllata (B3): `compiti` - "aprire compiti, prenderli in
    carico e chiuderli nella coda" e' esattamente cio' che fa questa rotta;
    piu' aderente di `comandi` (che riguarda l'esecuzione di comandi di
    shell, non l'apertura di un task in coda)."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability("compiti", origin)
    if error:
        return error
    office = str(body.get("office") or "").strip()
    title = str(body.get("title") or "").strip()
    detail = str(body.get("detail") or "").strip()
    if not office or not title:
        return {"error": "servono office e title"}, 400
    if origin.type == "self_initiative":
        item = assistant_adapter.queue_task_for_approval(
            cognitive_service.enqueue, office, title, detail
        )
        return {"inbox": item}, 202
    try:
        task = assistant_adapter.create_task(STORE, office, title, detail)
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    _announce_tasks("aperto da Ryzhuk Assistant: " + task["title"])
    return {"task": task}, 201


@route("POST", "/api/assistant-adapter/v1/proposals")
def _adapter_create_proposal(_match, body, _query):
    """Una proposta di miglioramento (`selfedit`), mai applicata da qui.

    Capacita' controllata (B3): `codice` - "leggere il proprio codice
    sorgente, proporre modifiche" e' letteralmente questa rotta (coerente col
    `note_action("codice", ...)` gia' scritto piu' sotto); piu' aderente di
    `comandi`, che non c'entra con una proposta di modifica al sorgente."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability("codice", origin)
    if error:
        return error
    try:
        occurrences = int(body.get("occurrences") or 1)
    except (TypeError, ValueError):
        return {"error": "occurrences deve essere un intero"}, 400
    editor = selfedit.Editor(STORE)
    try:
        proposal = assistant_adapter.create_proposal(
            editor,
            str(body.get("agentName") or ""),
            str(body.get("path") or ""),
            str(body.get("search") or ""),
            str(body.get("replace") or ""),
            why=str(body.get("why") or ""),
            occorrenze=occurrences,
        )
    except selfedit.EditError as error:
        return {"error": str(error)}, 400
    STORE.note_action(
        "codice",
        "proposto",
        {"id": "ryzhuk-assistant", "name": "Ryzhuk Assistant"},
        "proposta di Ryzhuk Assistant: " + proposal["path"],
        origin.command_id,
    )
    publish({"kind": "panel"})
    return {"proposal": proposal}, 201


@route("POST", "/api/assistant-adapter/v1/audit")
def _adapter_audit(_match, body, _query):
    """Riceve un evento `rz.event.envelope` 1.1 e lo annota nel registro firmato."""
    origin, error = _adapter_guard()
    if error:
        return error
    try:
        row = assistant_adapter.annotate_audit(STORE, body or {})
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    return {"audit": row, "commandId": origin.command_id}, 201


@route("POST", "/api/assistant-adapter/v1/models/route")
def _adapter_models_route(match, body, query):
    """Espone `POST /api/models/route` con l'autenticazione dell'Adapter (T-018a2,
    RFC-009 §3.4): stessa origine/emergenza delle altre rotte dell'Adapter,
    STESSA funzione (`_models_route`) della rotta generale - nessuna logica
    duplicata, cosi' la risposta e' per costruzione identica sugli stessi input.

    Capacita' controllata (B3): `instradare` - "far scegliere a un modello
    router a quale altro modello affidare una richiesta" e' esattamente
    questa rotta."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability("instradare", origin)
    if error:
        return error
    return _models_route(match, body, query)


@route("POST", "/api/assistant-adapter/v1/models/chat")
def _adapter_models_chat(_match, body, _query):
    """POST /models/chat (T-019a, RFC-008 §3/§5; RFC-011 §3.5; ADR-097): l'UNICA
    porta con cui una missione dell'Assistant fa parlare un modello - sempre
    tramite Ryzhuk OS (locale con profilo, o API con la chiave del vault),
    mai una chiave propria lato Assistant. `tools`/`tool_calls` nella forma
    OpenAI Chat Completions (T-019b: e' cio' che un `IChatClient` .NET si
    aspetta). Nessuna chiave nella risposta ne' nei log: resta dentro
    `providers.run`, che la usa solo per l'intestazione verso il provider.

    Capacita' controllata: `missioni` ("dirigere una missione"), non `instradare`:
    chi chiama qui e' una missione dell'Assistant che lavora, non un router che
    sceglie un modello (collaudo reale del 28/09: il proprietario abilita le
    missioni senza dover accendere il router per tutti gli agenti)."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability("missioni", origin)
    if error:
        return error
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        return {"error": "servono messages (Chat Completions: role/content)"}, 400
    tools = body.get("tools")
    if tools is not None and not isinstance(tools, list):
        return {"error": "tools deve essere una lista"}, 400
    mission_id = str(body.get("mission_id") or "").strip()
    if not mission_id:
        return {"error": "manca mission_id"}, 400
    try:
        budget_eur = float(body.get("budget_eur") or 0)
    except (TypeError, ValueError):
        return {"error": "budget_eur deve essere un numero"}, 400
    if budget_eur < 0:
        return {"error": "budget_eur non puo' essere negativo"}, 400
    model_name = str(body.get("model") or "").strip()
    role = str(body.get("role") or "").strip()
    if not model_name and not role:
        return {"error": "serve model o role"}, 400
    try:
        agent, resolved_by = assistant_adapter.find_agent_for_chat(
            STORE, model_name, role
        )
    except assistant_adapter.ModelKeyMissing as key_error:
        return {"error": str(key_error), "code": key_error.code}, 424
    if agent is None:
        return {
            "error": "nessun agente configurato corrisponde a model/role indicati"
        }, 400
    try:
        result = assistant_adapter.chat_via_models(
            STORE, agent, messages, tools, mission_id, budget_eur
        )
    except assistant_adapter.MissionBudgetExceeded as budget_error:
        return {
            "error": str(budget_error),
            "missionId": mission_id,
            "spentEur": round(budget_error.spent_eur, 6),
            "budgetEur": budget_error.budget_eur,
        }, 402
    except ContractValidationError as validation_error:
        return {"error": str(validation_error)}, 400
    except providers.ProviderError as provider_error:
        return {"error": str(provider_error)}, 502
    result["resolved_by"] = resolved_by
    STORE.note_action(
        "modelli",
        "fatto",
        {"id": "ryzhuk-assistant", "name": "Ryzhuk Assistant"},
        f"chiamata modello per missione {mission_id}: {result['model']}"
        f" ({result['cost_eur']:.4f} EUR, {resolved_by})",
        origin.command_id,
    )
    publish({"kind": "panel"})
    return result


@route("POST", "/api/assistant-adapter/v1/context/build")
def _adapter_context_build(match, body, query):
    """Espone `POST /api/context/build` con l'autenticazione dell'Adapter (T-018a2,
    RFC-009 §3.3): stessa origine/emergenza delle altre rotte dell'Adapter, STESSA
    funzione (`_context_build`) della rotta generale - il run viene salvato come
    per una chiamata diretta, nessuna logica duplicata.

    Capacita' controllata (B3): `instradare` per direttiva del Director -
    nessuna capacita' di Ryzhuk OS descrive meglio "assemblare il contesto
    per instradare una richiesta a un modello"; la rotta esiste apposta per
    l'Assistant Service in RFC-009 §3.3."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability("instradare", origin)
    if error:
        return error
    return _context_build(match, body, query)


@route("GET", "/api/assistant-adapter/v1/memory/search")
def _adapter_memory_search(_match, _body, query):
    """Ricerca in sola lettura sulla memoria condivisa (T-018b3a, decisione del
    Director): attore dedicato `ryzhuk-assistant` (mai il proprietario), ACL e
    stati rispettati da `HierarchicalMemory.search`, ogni `secret` mascherato.
    Stesso `_adapter_guard()` delle altre rotte dell'Adapter: emergenza reale
    (423) e origine obbligatoria (D2) come ogni chiamata dell'Assistant
    Service, anche di sola lettura.

    Capacita' controllata (B3): `memoria` - questa rotta e' esplicitamente fra
    quelle da controllare secondo la revisione del Director, anche se e' un
    GET: non e' nell'elenco delle rotte di sola lettura esentate
    (identity/state/graph/audit/permissions)."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability("memoria", origin)
    if error:
        return error
    q = (query.get("q") or [""])[0].strip()
    levels_raw = (query.get("levels") or [""])[0]
    levels = [lv.strip() for lv in levels_raw.split(",") if lv.strip()] or None
    status = (query.get("status") or [""])[0].strip() or None
    try:
        limit = int((query.get("limit") or ["20"])[0])
    except ValueError:
        limit = 20
    limit = max(1, min(limit, 200))
    results = assistant_adapter.search_shared_memory(
        STORE, q, levels=levels, status=status, limit=limit
    )
    return {"results": results, "commandId": origin.command_id}


@route("POST", "/api/assistant-adapter/v1/memory/propose")
def _adapter_memory_propose(_match, body, _query):
    """Propone candidati di memoria condivisa (T-018b3a, decisione del
    Director): SEMPRE tramite il Memory Curator, mai una scrittura diretta.
    `self_initiative` -> sempre in coda (`needs_review`), anche se il curatore
    l'avrebbe salvata (ADR-079); `owner_command` -> il curatore decide
    normalmente (un segreto resta comunque in coda, regola 1 invariata).
    `untrusted_content` e' gia' un 403 da `_adapter_guard` (D2), non arriva
    qui.

    Capacita' controllata (B3): `memoria_scrittura` - "aggiungere o togliere i
    propri appunti" e' la stessa cosa che proporre candidati al curatore."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability("memoria_scrittura", origin)
    if error:
        return error
    candidates_in = body.get("candidates")
    if not isinstance(candidates_in, list) or not candidates_in:
        return {"error": "serve candidates: un elenco non vuoto"}, 400
    candidates = [_curator_candidate(item) for item in candidates_in]
    for candidate in candidates:
        if not candidate.get("level") or not candidate.get("scope_id"):
            return {"error": "ogni candidato richiede level e scopeId"}, 400
    actor = current_user() or {"id": "admin", "role": "admin"}
    result = assistant_adapter.propose_shared_memories(
        candidates, _curator_sources(), actor, CURATOR_QUEUE, origin.type
    )
    return {"result": result, "commandId": origin.command_id}, 201


@route("GET", "/api/assistant-adapter/v1/permissions")
def _adapter_get_permissions(_match, _body, _query):
    """Lo stato APPLICATO in `permissions.py` per l'agente `ryzhuk-assistant`,
    dopo l'ultima sincronizzazione (RFC-008 §5). Sola lettura: nessuna origine
    richiesta, coerente con le altre rotte GET dell'Adapter (identity/state/graph)."""
    return {"permissions": permissions.assistant_levels(STORE)}


@route("PUT", "/api/assistant-adapter/v1/permissions")
def _adapter_sync_permissions(_match, body, _query):
    """Riceve lo stato della matrice dell'Assistant (RFC-008 D8/§5: permesso ->
    on/off + scope) e sincronizza i livelli dell'agente `ryzhuk-assistant` in
    `permissions.py` - sempre il minimo fra quanto chiesto e quanto l'agente ha
    gia' (mai piu' permissivo), `governor_manage` mai concesso. Permessi fuori
    dai 19 di D8 sono rifiutati (400) prima di toccare qualunque registro.
    Rispetta l'emergenza reale come ogni altra rotta che scrive (423, via
    `_adapter_guard`); l'origine dichiarata non decide nulla qui in piu' (la
    sincronizzazione non e' un'azione dell'assistente su una risorsa, e' il suo
    stesso passaporto di permessi) ma resta obbligatoria per uniformita' col
    resto dell'Adapter e finisce nel dettaglio del registro."""
    origin, error = _adapter_guard()
    if error:
        return error
    matrix = body.get("permissions")
    if not isinstance(matrix, dict) or not matrix:
        return {
            "error": "serve permissions: un oggetto non vuoto {permesso: stato}"
        }, 400
    unknown = sorted(
        k for k in matrix if k not in assistant_adapter.ASSISTANT_PERMISSIONS
    )
    if unknown:
        return {
            "error": "permessi sconosciuti: " + ", ".join(unknown),
            "unknown": unknown,
        }, 400
    result = assistant_adapter.sync_assistant_permissions(STORE, matrix)
    diff_text = ", ".join(f"{k} { v['before']}→{ v['after']}" for k, v in result.diff.items()) or "nessuna modifica"
    detail = "sync permessi Ryzhuk Assistant: " + diff_text
    if result.blocked:
        detail += " · bloccati (mai concessi): " + ", ".join(result.blocked)
    if result.unmapped:
        detail += " · senza capacita' equivalente: " + ", ".join(result.unmapped)
    STORE.note_action(
        "permessi_assistant",
        "sincronizzato",
        {"id": "ryzhuk-assistant", "name": "Ryzhuk Assistant"},
        detail,
        origin.command_id,
    )
    publish({"kind": "panel"})
    return {
        "applied": result.applied,
        "diff": result.diff,
        "unmapped": result.unmapped,
        "blocked": result.blocked,
        "commandId": origin.command_id,
    }


# ------------------------------------ profili dei modelli locali (T-041b) --
#
# RFC-011 §3.2 «una sola fonte, due pannelli»: Ryzhuk OS resta l'unica fonte
# (`local_model_profile.py`, gia' T-040), l'Assistant legge e modifica i
# profili SOLO tramite queste rotte - mai un secondo archivio scrivibile.
# `GET` (elenco/singolo) e `POST .../diff` sono sola lettura/anteprima, come
# identity/state/graph: nessuna origine, nessun controllo di capacita', nessun
# 423 (non toccano l'archivio ne' il registro firmato). `PUT` e
# `POST .../rollback` SONO le scritture di questo gruppo: stessa
# `_adapter_guard()` (423 durante l'emergenza reale, origine D2 obbligatoria)
# di ogni altra rotta che scrive, piu' il controllo di capacita' sotto.
#
# Capacita' controllata: `instradare` (RFC-008 D8 non ha un permesso "model_manage"-
# equivalente fra le 19 capacita' di `permissions.CAPABILITIES` - decisione gia'
# registrata in `ASSISTANT_TO_CAPABILITY`, che lascia `model_manage` senza
# corrispondenza). Fra le capacita' esistenti, `instradare` ("Usare il router":
# "Far scegliere a un modello router a quale altro modello affidare una
# richiesta") e' quella che gia' governa il sottosistema modelli dell'Adapter
# per l'Assistant - le uniche 2 rotte finora sotto quel controllo sono
# POST .../models/route e POST .../context/build, entrambe RFC-009. RFC-011 §2
# descrive esplicitamente "il gateway dei modelli, il router... e il registro
# modelli" di Ryzhuk OS come lo stesso sottosistema: un profilo e' cio' che il
# router applica a ogni richiesta (T-040, `ollama_payload_fields`), quindi
# riusare `instradare` invece di aggiungere una capacita' nuova tiene un solo
# interruttore per "l'Assistant puo' toccare i modelli locali di Ryzhuk OS",
# coerente col principio "una sola fonte" del §3.2 stesso.
_LOCAL_MODEL_CAPABILITY = "instradare"

# L'attore/agente scritti nel registro firmato da `local_model_profile._audit`
# (via `save_profile`/`rollback_profile`) per ogni scrittura fatta da questa
# rotta: stessa coppia usata altrove nell'Adapter per l'agente sintetico
# (`annotate_audit`, `create_task`) - "agente" distingue nel registro un
# modello da un operatore umano (`ledger.py`), l'id/nome individuano quale.
_ASSISTANT_ACTOR = "agente"
_ASSISTANT_AGENT = {"id": "ryzhuk-assistant", "name": "Ryzhuk Assistant"}


@route("GET", "/api/assistant-adapter/v1/local-models/profiles")
def _adapter_local_model_profiles_list(_match, _body, _query):
    """Elenco profili + revisioni (requisito 1): sola lettura, nessuna origine."""
    return {"profiles": local_model_profile.list_profiles()}


@route("GET", "/api/assistant-adapter/v1/local-models/profiles/([^/]+)")
def _adapter_local_model_profile_get(match, _body, _query):
    """Un profilo per id, con la sua revisione attuale."""
    profile = local_model_profile.get_profile(match.group(1))
    if profile is None:
        return {"error": "profilo sconosciuto: " + match.group(1)}, 404
    return {"profile": profile}


@route("POST", "/api/assistant-adapter/v1/local-models/profiles/([^/]+)/diff")
def _adapter_local_model_profile_diff(match, body, _query):
    """Anteprima: differenza fra il profilo attuale e i campi proposti nel
    corpo, PRIMA di un `PUT` (requisito 5 di RFC-011 §3.1). Non tocca
    l'archivio: nessuna origine richiesta, come le altre rotte di sola
    lettura/anteprima dell'Adapter."""
    profile_id = match.group(1)
    candidate = {**(body or {}), "id": profile_id}
    filled = local_model_profile.apply_profile_defaults(candidate)
    errors = local_model_profile.validate_profile(filled)
    if errors:
        return {"error": "profilo proposto non valido: " + "; ".join(errors)}, 400
    current = local_model_profile.get_profile(profile_id)
    changes = local_model_profile.diff_profiles(current, filled)
    return {
        "profileId": profile_id,
        "currentRevision": current["revision"] if current else None,
        "changes": changes,
    }


@route("PUT", "/api/assistant-adapter/v1/local-models/profiles/([^/]+)")
def _adapter_local_model_profile_put(match, body, _query):
    """Salva un profilo (nuovo o modificato) con controllo di revisione
    ottimistico: `expectedRevision` deve combaciare con la revisione attuale
    (0 se il profilo non esiste ancora), altrimenti 409 - cosi' due modifiche
    concorrenti (pannello di Ryzhuk OS e Assistant) non si sovrascrivono in
    silenzio. Passa da `save_profile` (T-040: valida, calcola la differenza,
    registro firmato, snapshot di storico) con autore = assistente, cosi' nel
    registro firmato si vede chi ha modificato (requisito 1)."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability(_LOCAL_MODEL_CAPABILITY, origin)
    if error:
        return error
    profile_id = match.group(1)
    if "expectedRevision" not in (body or {}):
        return {"error": "serve expectedRevision"}, 400
    try:
        expected_revision = int(body["expectedRevision"])
    except (TypeError, ValueError):
        return {"error": "expectedRevision deve essere un intero"}, 400
    current = local_model_profile.get_profile(profile_id)
    current_revision = int(current["revision"]) if current else 0
    if expected_revision != current_revision:
        return {
            "error": "revisione superata: attuale " + str(current_revision),
            "currentRevision": current_revision,
            "profile": current,
        }, 409
    data = {k: v for k, v in body.items() if k != "expectedRevision"}
    data["id"] = profile_id
    try:
        saved = local_model_profile.save_profile(
            data,
            store=STORE,
            actor=_ASSISTANT_ACTOR,
            agent=_ASSISTANT_AGENT,
            why="Ryzhuk Assistant via Adapter · comando " + origin.command_id,
        )
    except local_model_profile.ProfileError as error:
        return {"error": str(error)}, 400
    publish({"kind": "panel"})
    return {"profile": saved, "commandId": origin.command_id}


@route("POST", "/api/assistant-adapter/v1/local-models/profiles/([^/]+)/rollback")
def _adapter_local_model_profile_rollback(match, body, _query):
    """Ritorno indietro con un clic (requisito 1, RFC-011 §3.2): senza
    `toRevision` torna alla revisione appena precedente. Stessa `save_profile`
    dell'archivio (`rollback_profile`, T-040): registro firmato con autore =
    assistente, mai una nuova revisione (ripristina bit per bit)."""
    origin, error = _adapter_guard()
    if error:
        return error
    error = _adapter_require_capability(_LOCAL_MODEL_CAPABILITY, origin)
    if error:
        return error
    profile_id = match.group(1)
    to_revision_raw = (body or {}).get("toRevision")
    to_revision = None
    if to_revision_raw is not None:
        try:
            to_revision = int(to_revision_raw)
        except (TypeError, ValueError):
            return {"error": "toRevision deve essere un intero"}, 400
    try:
        restored = local_model_profile.rollback_profile(
            profile_id,
            to_revision=to_revision,
            store=STORE,
            actor=_ASSISTANT_ACTOR,
            agent=_ASSISTANT_AGENT,
            why="Ryzhuk Assistant via Adapter · comando " + origin.command_id,
        )
    except local_model_profile.ProfileError as error:
        status = 404 if "sconosciuto" in str(error) else 400
        return {"error": str(error)}, status
    publish({"kind": "panel"})
    return {"profile": restored, "commandId": origin.command_id}


@route("GET", "/api/memory/([a-z]+)/(.+)")
def _memory_recall(match, _body, _query):
    """I ricordi condivisi visibili all'utente in un livello/ambito."""
    actor = current_user() or {"id": "admin", "role": "admin"}
    try:
        return {
            "memories": STORE.shared_memory.recall(
                actor, match.group(1), match.group(2)
            )
        }
    except hierarchical_memory.AccessDenied as error:
        return {"error": str(error)}, 403
    except KeyError as error:
        return {"error": str(error)}, 404


def _memory_note(ref: str, detail: str) -> None:
    """Registra la scrittura gia' avvenuta (`remember`/`patch`/`delete`, RFC-009
    SS3.1) nel registro firmato: `ref` e' lo stesso `audit_ref` salvato sul
    ricordo, incorporato nel `detail` cosi' una verifica ritrova la riga
    esatta con `STORE.ledger.read()`/`STORE.audit()` senza altro."""
    STORE.note_action("memoria", "fatto", None, f"[{ref}] {detail}", actor="operatore")


@route("POST", "/api/memory/([a-z]+)/(.+)")
def _memory_remember(match, body, _query):
    """Scrive un ricordo condiviso, se l'attore ne ha il diritto. Ogni
    scrittura registra l'azione nel registro firmato e salva sul ricordo
    l'`audit_ref` risolvibile (RFC-009 SS3.1)."""
    actor = current_user() or {"id": "admin", "role": "admin"}
    level, scope_id = match.group(1), match.group(2)
    ref = uuid.uuid4().hex[:12]
    try:
        entry = STORE.shared_memory.remember(
            level,
            scope_id,
            (body.get("text") or "").strip(),
            actor,
            kind=body.get("kind") or "note",
            title=body.get("title") or "",
            importance=body.get("importance"),
            confidence=body.get("confidence"),
            sensitivity=body.get("sensitivity") or "internal",
            status=body.get("status") or "active",
            source_kind=body.get("sourceKind") or "",
            source_ref=body.get("sourceRef") or "",
            links=body.get("links"),
            audit_ref=ref,
        )
        if not entry:
            return {"error": "testo mancante"}, 400
    except hierarchical_memory.AccessDenied as error:
        return {"error": str(error)}, 403
    except KeyError as error:
        return {"error": str(error)}, 404
    except ValueError as error:
        return {"error": str(error)}, 400
    _memory_note(ref, f"remember livello={level} ambito={scope_id} id={ entry['id']}")
    return {"memory": entry}


@route("GET", "/api/memory/search")
def _memory_search(_match, _body, query):
    """Ricerca libera su `shared_memory` unita a `knowledge` (RFC-009 SS3.1):
    ogni risultato porta la fonte, livello/ambito (quando c'e') e un
    punteggio; esclude `archived` di default e rispetta le ACL di
    `hierarchical_memory` - `knowledge` non ha ACL propria, e' condivisa."""
    actor = current_user() or {"id": "admin", "role": "admin"}
    q = (query.get("q") or [""])[0].strip()
    scope_id = (query.get("scopeId") or [""])[0].strip() or None
    levels_raw = (query.get("levels") or [""])[0]
    levels = [lv.strip() for lv in levels_raw.split(",") if lv.strip()] or None
    status = (query.get("status") or [""])[0].strip() or None
    try:
        limit = int((query.get("limit") or ["20"])[0])
    except ValueError:
        limit = 20
    limit = max(1, min(limit, 200))

    results = []
    for hit in STORE.shared_memory.search(
        actor, q, levels=levels, status=status, limit=limit, scope_id=scope_id
    ):
        results.append(
            {
                "source": "hierarchical_memory",
                "id": hit["id"],
                "level": hit["level"],
                "scopeId": hit["scopeId"],
                "title": hit["title"],
                "text": hit["text"],
                "status": hit["status"],
                "score": hit["score"],
                # Servono al pannello per modificare in sicurezza (concorrenza
                # ottimistica sulla revisione) e per mostrare il ricordo
                # intero.
                "revision": hit["revision"],
                "importance": hit.get("importance"),
                "confidence": hit.get("confidence"),
                "sensitivity": hit.get("sensitivity"),
                "links": hit.get("links", []),
                "kind": hit.get("kind"),
                "actor": hit.get("actor"),
                "sourceKind": hit.get("sourceKind"),
                "sourceRef": hit.get("sourceRef"),
                "createdAt": hit.get("createdAt"),
                "auditRef": hit.get("auditRef"),
                "updatedAt": hit.get("updatedAt"),
            }
        )
    if q and scope_id is None:
        for hit in STORE.knowledge.search(q, k=limit):
            results.append(
                {
                    "source": "knowledge",
                    "id": hit["id"],
                    "level": None,
                    "scopeId": None,
                    "title": hit["source"],
                    "text": hit["text"],
                    "status": "active",
                    "score": hit["score"],
                }
            )
    results.sort(key=lambda r: r["score"], reverse=True)
    return {"results": results[:limit]}


@route("PATCH", "/api/memory/([a-z]+)/([^/]+)/([^/]+)")
def _memory_patch(match, body, _query):
    """Modifica un ricordo condiviso (RFC-009 SS3.1): concorrenza ottimistica
    sulla `revision` esistente (`Conflict` -> 409), `locked` rifiutato
    (`Locked` -> 423) salvo lo sblocco riservato al proprietario."""
    actor = current_user() or {"id": "admin", "role": "admin"}
    level, scope_id, memory_id = match.group(1), match.group(2), match.group(3)
    try:
        base_revision = int(body.get("revision"))
    except (TypeError, ValueError):
        return {"error": "revision mancante o non numerica"}, 400
    changes = {
        field: body[field]
        for field in (
            "text",
            "title",
            "importance",
            "confidence",
            "sensitivity",
            "status",
            "links",
        )
        if field in body
    }
    ref = uuid.uuid4().hex[:12]
    try:
        entry = STORE.shared_memory.patch(
            level, scope_id, memory_id, actor, base_revision, changes, audit_ref=ref
        )
    except KeyError as error:
        return {"error": str(error)}, 404
    except hierarchical_memory.AccessDenied as error:
        return {"error": str(error)}, 403
    except hierarchical_memory.Conflict as error:
        return {"error": str(error), "current": error.current}, 409
    except hierarchical_memory.Locked as error:
        return {"error": str(error)}, 423
    except ValueError as error:
        return {"error": str(error)}, 400
    _memory_note(
        ref,
        f"patch livello={level} ambito={scope_id} id={memory_id} campi={ ','.join( sorted(changes))}",
    )
    return {"memory": entry}


@route("DELETE", "/api/memory/([a-z]+)/([^/]+)/([^/]+)")
def _memory_delete(match, _body, query):
    """Archivia un ricordo condiviso (RFC-009 SS3.1): mai cancellazione
    fisica, solo `status = 'archived'`; un `locked` non si archivia."""
    actor = current_user() or {"id": "admin", "role": "admin"}
    level, scope_id, memory_id = match.group(1), match.group(2), match.group(3)
    raw_revision = (query.get("revision") or [None])[0]
    try:
        base_revision = int(raw_revision) if raw_revision is not None else None
    except (ValueError, TypeError):
        return {"error": "revision non numerica"}, 400
    ref = uuid.uuid4().hex[:12]
    try:
        entry = STORE.shared_memory.archive(
            level, scope_id, memory_id, actor, audit_ref=ref, base_revision=base_revision
        )
    except KeyError as error:
        return {"error": str(error)}, 404
    except hierarchical_memory.AccessDenied as error:
        return {"error": str(error)}, 403
    except hierarchical_memory.Conflict as error:
        return {"error": str(error), "current": error.current}, 409
    except hierarchical_memory.Locked as error:
        return {"error": str(error)}, 423
    _memory_note(ref, f"archivia livello={level} ambito={scope_id} id={memory_id}")
    return {"memory": entry}


# ------------------------------------------------- Memory Curator (RFC-009 §3.2)

CURATOR_QUEUE = memory_curator.ReviewQueue()


def _curator_sources() -> memory_curator.CuratorSources:
    """Le dipendenze del curatore agganciate a `STORE`/`quality.py`/
    `experience.py` (nessuna duplicazione, T-018b2): l'attore proprietario
    vede tutti i ricordi attivi del livello/ambito da classificare, non solo
    quelli che vedrebbe un utente qualunque."""
    owner = {"id": "admin", "role": "admin"}

    def existing_records(level: str, scope_id: str) -> list[dict]:
        try:
            return STORE.shared_memory.recall(owner, level, scope_id, 1000)
        except (hierarchical_memory.AccessDenied, KeyError):
            return []

    return memory_curator.CuratorSources(
        score_record=quality.score_record,
        exact_duplicate_hashes=quality.exact_duplicate_hashes,
        contains_secret=experience.contains_secret,
        existing_records=existing_records,
        remember=STORE.shared_memory.remember,
        patch=STORE.shared_memory.patch,
        archive=STORE.shared_memory.archive,
    )


def _curator_candidate(body: dict) -> dict:
    """Un candidato dal corpo JSON (camelCase) al `dict` che la pipeline si
    aspetta (snake_case, RFC-009 §3.2)."""
    return {
        "level": body.get("level"),
        "scope_id": body.get("scopeId"),
        "text": body.get("text") or "",
        "title": body.get("title") or "",
        "importance": body.get("importance"),
        "confidence": body.get("confidence"),
        "sensitivity": body.get("sensitivity") or "internal",
        "source_kind": body.get("sourceKind") or "",
        "source_ref": body.get("sourceRef") or "",
        "quality_factors": body.get("qualityFactors") or {},
        "deprecated": bool(body.get("deprecated")),
        "target_id": body.get("targetId") or "",
    }


@route("POST", "/api/memory/curate")
def _memory_curate(_match, body, _query):
    """Esegue il curatore (RFC-009 §3.2) su un insieme di candidati, oppure
    su un livello/ambito esistente (ogni ricordo attivo diventa un candidato
    che ricura se stesso: `target_id` = il proprio id). Riservato al
    proprietario, come le altre azioni riservate di questo server: il
    curatore vede e puo' scrivere ricordi fuori dall'ambito di chi chiama."""
    if not is_admin():
        return {"error": "solo il proprietario puo' eseguire il curatore"}, 403
    actor = current_user() or {"id": "admin", "role": "admin"}
    sources = _curator_sources()

    candidates_in = body.get("candidates")
    if candidates_in is not None:
        candidates = [_curator_candidate(item) for item in candidates_in]
    else:
        level, scope_id = body.get("level"), body.get("scopeId")
        if not level or not scope_id:
            return {"error": "servono candidates oppure level+scopeId"}, 400
        try:
            existing = STORE.shared_memory.recall(actor, level, scope_id, 1000)
        except hierarchical_memory.AccessDenied as error:
            return {"error": str(error)}, 403
        candidates = [
            {
                "level": level,
                "scope_id": scope_id,
                "text": row["text"],
                "title": row["title"],
                "importance": row["importance"],
                "confidence": row["confidence"],
                "sensitivity": row["sensitivity"],
                "quality_factors": {},
                "target_id": row["id"],
            }
            for row in existing
            if row["status"] == "active"
        ]
    for candidate in candidates:
        if not candidate.get("level") or not candidate.get("scope_id"):
            return {"error": "ogni candidato richiede level e scopeId"}, 400
    result = memory_curator.curate_candidates(candidates, sources, actor, CURATOR_QUEUE)
    return result


@route("GET", "/api/memory/review-queue")
def _memory_review_queue(_match, _body, query):
    """La coda di revisione (RFC-009 §3.2): filtra per stato se richiesto.
    I testi mascherati (`sensitive`) restano mascherati anche qui - riservato
    al proprietario, come `/api/memory/curate`."""
    if not is_admin():
        return {"error": "solo il proprietario puo' leggere la coda di revisione"}, 403
    status = (query.get("status") or [""])[0].strip() or None
    return {"queue": CURATOR_QUEUE.list(status)}


@route("POST", "/api/memory/review-queue/([^/]+)/decide")
def _memory_review_decide(match, body, _query):
    """Decisione del proprietario su una voce della coda (RFC-009 §3.2):
    `approve` (salva o applica), `reject` (scarta), `archive` (archivia il
    ricordo di riferimento). Ogni decisione finisce nel registro firmato con
    lo stesso `audit_ref` di ritorno, cosi' si verifica con
    `STORE.ledger.verify()`/`STORE.ledger.read()` senza altro."""
    if not is_admin():
        return {
            "error": "solo il proprietario puo' decidere sulla coda di revisione"
        }, 403
    entry_id = match.group(1)
    action = body.get("action") or ""
    actor = current_user() or {"id": "admin", "role": "admin"}
    ref = uuid.uuid4().hex[:12]
    try:
        entry = CURATOR_QUEUE.decide(
            entry_id, action, actor, _curator_sources(), is_owner=True
        )
    except memory_curator.DecisionDenied as error:
        return {"error": str(error)}, 403
    except KeyError as error:
        return {"error": str(error)}, 404
    except ValueError as error:
        return {"error": str(error)}, 400
    except hierarchical_memory.AccessDenied as error:
        return {"error": str(error)}, 403
    except hierarchical_memory.Conflict as error:
        return {"error": str(error)}, 409
    except hierarchical_memory.Locked as error:
        return {"error": str(error)}, 423
    STORE.ledger.write(
        "memory-curator-decide",
        action,
        actor="operatore",
        detail=f"[{ref}] voce={entry_id} azione={action} esito={entry['status']}",
    )
    return {"entry": entry, "auditRef": ref}


def _seconds_between(earlier_iso: str, later_iso: str) -> float:
    """`later - earlier` in secondi, per confrontare timestamp ISO-8601 UTC
    (OS-5): usata sia per "quanto now si scosta dall'orologio" sia per
    "quanto lontano nel futuro sta expiresAt"."""
    from datetime import datetime

    def _parse(value: str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    return (_parse(later_iso) - _parse(earlier_iso)).total_seconds()


def _division_bundle_parse_body(match, body):
    """Corpo comune a preview ed export (RFC-010 SS4.2, T-BUNDLE-UI-OS): stessa
    validazione di origine/ruoli/versione/goldenPath/now nelle due rotte, in
    un solo posto. Ritorna un dict di campi pronti per `compose_bundle`, o
    `(error_dict, status)` da restituire cosi' com'e' se la validazione fallisce."""
    division = match.group(1)
    origin = str(body.get("origin") or division)
    models = body.get("models") or {}
    try:
        office = Office(origin)
        roles = division_bundle.roles_from_office(office, models)
        origin_id = "office-" + office.value
    except ValueError:
        agent = next(
            (
                a
                for a in STORE.agents()
                if a["id"] == origin or a["name"].lower() == origin.lower()
            ),
            None,
        )
        if agent is None:
            return {"error": "ufficio o agente sconosciuto: " + origin}, 404
        roles = division_bundle.roles_from_agent(agent, models or None)
        origin_id = "agent-" + agent["id"]

    version = str(body.get("version") or "")
    golden_path_raw = str(body.get("goldenPath") or "")
    if not version or not golden_path_raw:
        return {"error": "version e goldenPath sono obbligatori"}, 400

    # OS-7: goldenPath e' un percorso letto dal server su richiesta di un
    # corpo HTTP - mai un attraversamento di percorso o un condiviso di rete
    # (UNC): deve risolvere dentro il repository.
    if golden_path_raw.startswith("\\\\") or golden_path_raw.startswith("//"):
        return {"error": "goldenPath non puo' essere un percorso di rete (UNC)"}, 400
    golden_candidate = Path(golden_path_raw)
    golden_resolved = (
        golden_candidate.resolve()
        if golden_candidate.is_absolute()
        else (division_bundle.ROOT / golden_candidate).resolve()
    )
    repo_root = division_bundle.ROOT.resolve()
    if golden_resolved != repo_root and repo_root not in golden_resolved.parents:
        return {"error": "goldenPath deve stare dentro il repository"}, 400
    golden_path = str(golden_resolved)

    now_real = utc_now()
    now_claimed = body.get("now")
    if now_claimed:
        now_claimed = str(now_claimed)
        if abs(_seconds_between(now_claimed, now_real)) > 5 * 60:
            return {
                "error": "now si scosta troppo dall'orologio del server (oltre 5 minuti)"
            }, 400
    else:
        now_claimed = None

    import subprocess

    commit = (
        subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(division_bundle.ROOT),
            capture_output=True,
            text=True,
        ).stdout.strip()
        or "unknown"
    )
    try:
        import importlib.metadata as metadata

        os_version = metadata.version("ryzhuk-os")
    except Exception:  # noqa: BLE001 - pacchetto non installato in modalita' editabile
        os_version = __version__

    return {
        "division": division,
        "origin_id": origin_id,
        "roles": roles,
        "version": version,
        "golden_path": golden_path,
        "now_real": now_real,
        "now_claimed": now_claimed,
        "os_version": os_version,
        "os_commit": commit,
    }


@route("POST", "/api/division-bundles/([^/]+)/preview")
def _division_bundle_preview(match, body, _query):
    """Anteprima del bundle di divisione (RFC-010 SS4.2, T-BUNDLE-UI-OS): stessa
    composizione e stesso Gate di `.../export`, SENZA scrivere alcun file ne'
    registrare nulla. La condizione di approvazione del Gate viene saltata
    (nessun token esiste ancora prima dell'approvazione) e torna marcata a
    parte come `ok: null` ("in attesa"); le altre condizioni sono quelle
    vere. Riservato al proprietario, come `.../export`. Il `contentHash`
    restituito e' quello che `.../export` accetta come `approvalToken.hash`
    - a patto di rimandarle indietro anche lo stesso `now` qui restituito,
    cosi' `created_at`/`approved_at` (che entrano nell'hash) restano
    identici tra le due chiamate invece di leggere l'orologio due volte."""
    if not is_admin():
        return {
            "error": "solo il proprietario puo' vedere l'anteprima di un bundle di divisione"
        }, 403

    parsed = _division_bundle_parse_body(match, body)
    if isinstance(parsed, tuple):
        return parsed

    approved_at = parsed["now_claimed"] or parsed["now_real"]
    try:
        bundle = division_bundle.compose_bundle(
            division=parsed["division"],
            version=parsed["version"],
            origin_id=parsed["origin_id"],
            os_version=parsed["os_version"],
            os_commit=parsed["os_commit"],
            roles=parsed["roles"],
            intake_instructions=str(body.get("intakeInstructions") or ""),
            golden_path=parsed["golden_path"],
            evaluation=body.get("evaluation") or {},
            costs=body.get("costs") or [],
            migration_note=body.get("migrationNote") or None,
            created_at=approved_at,
        )
    except ContractValidationError as error:
        return {"error": str(error)}, 422

    actor = current_user() or {"id": "admin", "role": "admin", "username": "admin"}
    approved_by = actor.get("username") or actor.get("id") or "admin"
    # approved_by/approved_at PRIMA dell'hash, come in export_bundle: stesso
    # ordine, stesso hash a parita' di input (si veda export_bundle).
    bundle["approved_by"] = approved_by
    bundle["approved_at"] = approved_at

    report = division_bundle.run_gate(bundle, approval_token=None, now=approved_at)
    content_hash = division_bundle.compute_content_hash(bundle)

    return {
        "contentHash": content_hash,
        "now": approved_at,
        "approvedBy": approved_by,
        "checks": report.checks,
        "readyToApprove": all(
            check["ok"] is not False
            for name, check in report.checks.items()
            if name != "approval"
        ),
        "summary": {
            "division": parsed["division"],
            "version": parsed["version"],
            "originId": parsed["origin_id"],
            "roles": [role["role"] for role in parsed["roles"]],
            "models": {role["role"]: role["model"] for role in parsed["roles"]},
            "costs": body.get("costs") or [],
            "goldenCases": len(bundle.get("golden") or []),
        },
    }


@route("POST", "/api/division-bundles/([^/]+)/export")
def _division_bundle_export(match, body, _query):
    """Esporta il bundle firmato `rz.integration.division_bundle` di una
    divisione (RFC-010 SS4.2, T-010-OS): stessa composizione/Gate/firma di
    `ryzhuk-os bundle export`, raggiungibile dal pannello. Riservato al
    proprietario, come le altre rotte riservate di questo server. Nessun
    file esce se il Gate rifiuta anche una sola condizione (422, coi
    motivi); ogni esportazione riuscita finisce nel registro firmato.
    `now` nel corpo e' opzionale (come `--now` della CLI, solo per le date
    DEL CONTENUTO): rifiutato se si scosta piu' di 5 minuti dall'orologio
    reale (OS-5) - la scadenza del token si confronta sempre con l'orologio
    reale, mai con `now`. `approvalToken.id` nel corpo viene ignorato:
    `approved_by` e' sempre l'utente autenticato (o la chiave API) di questa
    richiesta, mai un valore che il chiamante puo' scegliere."""
    if not is_admin():
        return {
            "error": "solo il proprietario puo' esportare un bundle di divisione"
        }, 403

    parsed = _division_bundle_parse_body(match, body)
    if isinstance(parsed, tuple):
        return parsed
    division = parsed["division"]
    origin_id = parsed["origin_id"]
    roles = parsed["roles"]
    version = parsed["version"]
    golden_path = parsed["golden_path"]
    now_real = parsed["now_real"]
    now_claimed = parsed["now_claimed"]
    os_version = parsed["os_version"]
    commit = parsed["os_commit"]

    approval = body.get("approvalToken") or {}
    if not (approval.get("hash") and approval.get("expiresAt")):
        return {"error": "approvalToken richiede hash ed expiresAt"}, 400
    expires_at = str(approval["expiresAt"])
    if _seconds_between(now_real, expires_at) > 24 * 3600:
        return {"error": "expiresAt non puo' stare oltre 24 ore da ora"}, 400

    actor = current_user() or {"id": "admin", "role": "admin", "username": "admin"}
    approved_by = actor.get("username") or actor.get("id") or "admin"
    token = ApprovalToken(
        id=str(approved_by),
        artifact_hash=str(approval["hash"]),
        expires_at=expires_at,
    )

    out_path = (
        division_bundle.ROOT
        / "data"
        / "division_bundle_exports"
        / f"{division}@{version}.json"
    )
    try:
        bundle, report = division_bundle.export_bundle(
            division=division,
            version=version,
            origin_id=origin_id,
            os_version=os_version,
            os_commit=commit,
            roles=roles,
            intake_instructions=str(body.get("intakeInstructions") or ""),
            golden_path=golden_path,
            evaluation=body.get("evaluation") or {},
            costs=body.get("costs") or [],
            approval_token=token,
            out_path=out_path,
            migration_note=body.get("migrationNote") or None,
            now=now_claimed,
        )
    except division_bundle.GateError as error:
        return {"error": str(error)}, 422
    except ContractValidationError as error:
        return {"error": str(error)}, 422

    try:
        revision = division_bundle.register_bundle(bundle, STORE.contracts)
    except Exception as error:  # noqa: BLE001 - risposta, non un crash del server
        # OS-6: se la registrazione fallisce, il file appena scritto non
        # deve restare come un'esportazione "riuscita" fantasma sul disco.
        with contextlib.suppress(OSError):
            out_path.unlink()
        return {"error": "registrazione nel contract_store fallita: " + str(error)}, 500

    ref = uuid.uuid4().hex[:12]
    STORE.ledger.write(
        "division-bundle-export",
        "esportato",
        actor="operatore",
        detail=(
            f"[{ref}] utente={approved_by} divisione={division} versione={version} "
            f"hash={bundle['content_hash']} revisione={revision}"
        ),
    )
    return {
        "bundle": bundle,
        "contentHash": bundle["content_hash"],
        "approvedBy": approved_by,
        "outPath": str(out_path),
        "revision": revision,
        "auditRef": ref,
        "gate": report.checks,
    }


@route("POST", "/api/permissions")
def _set_permission(_match, body, _query):
    """Cambia un permesso: globale, o solo per un agente."""
    key = body.get("key") or ""
    state = body.get("state")
    if key not in permissions.BY_KEY:
        return {"error": f"potere sconosciuto: {key}"}, 400
    agent_id = body.get("agent") or ""
    if not agent_id:
        if state not in permissions.STATES:
            return {"error": "stato non valido"}, 400
        STORE.set_setting("cap." + key, state)
        STORE.note_action(key, "impostato", None, f"globale → {state}")
    else:
        agent = STORE.agent(agent_id)
        if not agent:
            return {"error": "agente sconosciuto"}, 404
        own = dict((agent.get("params") or {}).get("permessi") or {})
        if state in permissions.STATES:
            own[key] = state
        else:
            own.pop(key, None)  # torna a seguire il generale
        params = {**(agent.get("params") or {}), "permessi": own}
        STORE.update_agent(agent_id, params=params)
        STORE.note_action(key, "impostato", agent, f"{ agent['name']} → { state or 'come il generale'}")
        _announce_agents()
    publish({"kind": "panel"})
    return {"ok": True}


@route("POST", "/api/settings")
def _set_setting(_match, body, _query):
    key = body.get("key") or ""
    if key not in permissions.SETTINGS_BY_KEY:
        return {"error": f"impostazione sconosciuta: {key}"}, 400
    STORE.set_setting(key, body.get("value"))
    STORE.note_action("impostazioni", "impostato", None, f"{key} = { body.get('value')}")
    if key.startswith("embedding_"):
        # il modello di embedding si aggancia subito
        embeddings.configure(STORE)
        if _LOCAL_TEAM_ACTIVE:
            # se svuotato, torna al profilo locale (T-042)
            local_team.configure_embedder(STORE)
    publish({"kind": "panel"})
    return {"ok": True, "key": key, "value": permissions.setting(STORE, key)}


@route("POST", "/api/approvals/([a-f0-9]+)")
def _answer_approval(match, body, _query):
    return HUB.gate.answer(match.group(1), bool(body.get("approved")))


@route("GET", "/api/tasks")
def _tasks(_match, _body, _query):
    return {"tasks": STORE.tasks()}


@route("POST", "/api/tasks")
def _add_task(_match, body, _query):
    try:
        task = STORE.add_task(
            body.get("title") or "",
            body.get("detail") or "",
            state=body.get("state") or "da fare",
            owner_id=body.get("ownerId") or "",
            owner_name=body.get("ownerName") or "",
        )
    except ValueError as error:
        return {"error": str(error)}, 400
    STORE.note_action("compito", "fatto", None, f"aperto: { task['title']}", task["id"])
    _announce_tasks("aperto: " + task["title"])
    return {"task": task}


@route("PATCH", "/api/tasks/([a-f0-9]+)")
def _patch_task(match, body, _query):
    task = STORE.update_task(match.group(1), **body)
    if not task:
        return {"error": "compito sconosciuto"}, 404
    STORE.note_action("compito", "fatto", None, f"{ task['title']} → { task['state']}")
    _announce_tasks(f"{task['title']} → {task['state']}")
    return {"task": task}


@route("DELETE", "/api/tasks/([a-f0-9]+)")
def _delete_task(match, _body, _query):
    task = STORE.task(match.group(1))
    if not task:
        return {"error": "compito sconosciuto"}, 404
    if not STORE.delete_task(match.group(1)):
        return {"error": "compito sconosciuto"}, 404
    STORE.note_action("compito", "fatto", None, f"tolto: {task['title']}")
    _announce_tasks("tolto: " + task["title"])
    return {"ok": True}


@route("POST", "/api/tasks/clear")
def _clear_tasks(_match, _body, _query):
    removed = STORE.clear_done_tasks()
    if removed:
        STORE.note_action("compito", "fatto", None, f"tolti {removed} compiti fatti")
    _announce_tasks(f"tolti {removed} compiti fatti")
    return {"removed": removed}


@route("POST", "/api/missions/([a-f0-9]+)/resume")
def _resume_mission(match, _body, _query):
    outcome = missions.resume(STORE, HUB, publish, match.group(1))
    if outcome.get("error"):
        return outcome, 400
    STORE.note_action(
        "missione", "fatto", None, "ripresa dopo interruzione", match.group(1)
    )
    _announce_missions()
    return outcome


@route("POST", "/api/missions/([a-f0-9]+)/stop")
def _stop_mission(match, _body, _query):
    """Ferma una missione in corso: niente altre mosse, quelle fatte restano."""
    outcome = missions.stop(HUB, match.group(1))
    if outcome.get("error"):
        return outcome, 400
    STORE.note_action(
        "missione", "fermata", None, "fermata dall'operatore", match.group(1)
    )
    _announce_missions()
    return outcome


@route("GET", "/api/evaluations")
def _evaluations(_match, _body, query):
    eval_type = (query.get("eval_type") or [""])[0].strip()
    return {"evaluations": STORE.evaluations(eval_type=eval_type)}


@route("GET", "/api/evaluations/([a-f0-9]+)")
def _evaluation(match, _body, _query):
    row = STORE.evaluation(match.group(1))
    if not row:
        return {"error": "prova sconosciuta"}, 404
    return {"evaluation": row, "table": evaluations.summarise(row["results"])}


@route("POST", "/api/evaluations")
def _start_evaluation(_match, body, _query):
    wanted = body.get("agentIds") or []
    chosen = [a for a in (STORE.agent(x) for x in wanted) if a is not None]
    chosen = [a for a in chosen if a.get("enabled")]
    criteria = (body.get("criteria") or "").strip()
    eval_type = (
        body.get("evalType") or body.get("eval_type") or "general"
    ).strip() or "general"
    if eval_type not in evaluations.EVAL_TYPES:
        return {"error": "eval_type sconosciuto: " + eval_type}, 400
    judge = None
    if body.get("judgeId"):
        candidate = STORE.agent(body["judgeId"])
        if candidate and candidate.get("enabled") is not False:
            judge = candidate
    tasks = body.get("tasks")
    if body.get("datasetId"):
        dataset = STORE.eval_dataset(body["datasetId"])
        if not dataset:
            return {"error": "dataset sconosciuto"}, 400
        tasks = dataset["tasks"]
        criteria = criteria or dataset["criteria"]
    if not tasks:
        tasks = evaluations.load_tasks(
            dataset_folder() / "valutazione.jsonl", int(body.get("limit") or 5)
        )
    outcome = evaluations.start(
        STORE,
        HUB,
        publish,
        tasks,
        chosen,
        judge=judge,
        criteria=criteria,
        eval_type=eval_type,
    )
    if outcome.get("error"):
        return outcome, 400
    STORE.note_action(
        "valutazione",
        "fatto",
        None,
        f"{ outcome['tasks']} compiti su { ', '.join( outcome['agents'])} ({eval_type})",
    )
    return outcome


@route("POST", "/api/evaluations/([a-f0-9]+)/annotate")
def _annotate_evaluation(match, body, _query):
    """Un giudizio umano su una risposta gia' raccolta: la qualita' la decidi tu."""
    updated = STORE.annotate_evaluation(
        match.group(1), body.get("index"), body.get("score"), body.get("comment") or ""
    )
    if not updated:
        return {"error": "prova o risposta sconosciuta"}, 404
    return {"evaluation": updated, "table": evaluations.summarise(updated["results"])}


@route("POST", "/api/evaluations/promote")
def _promote_evaluation(match, body, query):
    """Endpoint unificato di promozione (RFC-009 SS3.5, T-018c1): instrada in base
    al tipo di artefatto verso il percorso gia' esistente, senza duplicarne la
    logica — modello -> `_model_promote` (promozione modelli); proposta/
    configurazione -> `_governor_propose` (governor.propose). Per un modello,
    una regressione su benchmark critico blocca la promozione anche da qui,
    prima di chiamare il percorso esistente."""
    if not is_admin():
        return {"error": "solo il proprietario promuove"}, 403
    body = body if isinstance(body, dict) else {}
    artifact_type = (body.get("artifactType") or "").strip()
    if artifact_type == "model":
        stable = body.get("stableBenchmarks")
        candidate = body.get("candidateBenchmarks")
        if isinstance(stable, dict) and isinstance(candidate, dict):
            try:
                stable_scores = {str(k): float(v) for k, v in stable.items()}
                candidate_scores = {str(k): float(v) for k, v in candidate.items()}
            except (TypeError, ValueError):
                return {"error": "i punteggi benchmark devono essere numeri"}, 400
            comparison = model_evaluation.compare(stable_scores, candidate_scores)
            if model_evaluation.blocks_promotion(comparison):
                return {
                    "error": "regressione su benchmark critico: promozione bloccata",
                    "criticalRegressions": comparison["critical_regressions"],
                }, 409
        return _model_promote(match, body, query)
    if artifact_type in ("proposal", "config", "configuration", "configurazione"):
        return _governor_propose(match, body, query)
    return {"error": "artifactType sconosciuto: usa 'model' o 'proposal'"}, 400


@route("GET", "/api/eval-datasets")
def _eval_datasets(_match, _body, _query):
    return {"datasets": STORE.eval_datasets(visible_owner())}


@route("POST", "/api/eval-datasets")
def _add_eval_dataset(_match, body, _query):
    name = (body.get("name") or "").strip()
    tasks = [t for t in (body.get("tasks") or []) if str(t).strip()]
    if not name:
        return {"error": "serve un nome per il dataset"}, 400
    if not tasks:
        return {"error": "serve almeno un compito nel dataset"}, 400
    row = STORE.add_eval_dataset(
        name, tasks, body.get("criteria") or "", owner_of(body)
    )
    return {"dataset": row}


@route("DELETE", "/api/eval-datasets/([a-f0-9]+)")
def _delete_eval_dataset(match, _body, _query):
    row = STORE.eval_dataset(match.group(1))
    if not row:
        return {"error": "dataset sconosciuto"}, 404
    if not owns(row):
        return {"error": "non e' tuo"}, 403
    STORE.delete_eval_dataset(row["id"])
    return {"deleted": row["id"]}


@route("GET", "/api/traces")
def _traces(_match, _body, _query):
    return {"traces": STORE.traces()}


@route("GET", "/api/traces/([a-f0-9]+)")
def _trace(match, _body, _query):
    spans = STORE.spans_for_trace(match.group(1))
    if not spans:
        return {"error": "traccia sconosciuta"}, 404
    return {"traceId": match.group(1), "spans": spans}


@route("GET", "/api/otel/traces")
def _otel_traces(_match, _body, _query):
    """Le tracce nel formato OTLP/JSON delle semantic conventions GenAI."""
    return {"otel": telemetry.build_otlp(STORE, 100)}


@route("POST", "/api/otel/export")
def _otel_export(_match, body, _query):
    endpoint = ((body or {}).get("endpoint") or "").strip()
    if not endpoint:
        return {"error": "serve un endpoint OTLP (es. http://localhost:4318)"}, 400
    limit = int((body or {}).get("limit") or 50)
    try:
        result = telemetry.export(STORE, endpoint, limit)
    except Exception as error:  # noqa: BLE001 - la rete puo' fallire in mille modi
        return {"error": str(error)}, 502
    return result


@route("GET", "/api/schedules")
def _schedules(_match, _body, _query):
    return {"schedules": STORE.schedules()}


@route("POST", "/api/schedules")
def _add_schedule(_match, body, _query):
    agent = STORE.agent(body.get("agentId") or "")
    if not agent:
        return {"error": "agente sconosciuto"}, 400
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return {"error": "serve la richiesta da fargli a quell'ora"}, 400
    kind = (body.get("kind") or "").strip()
    if kind == "economy":
        provider = (body.get("provider") or "").strip()
        model = (body.get("model") or "").strip()
        if not provider or not model:
            return {
                "error": "un lavoro in fascia economica richiede provider e modello"
            }, 400
        row = STORE.add_schedule(
            agent["id"],
            prompt,
            kind="economy",
            priority=schedules.valid_priority(body.get("priority")),
            deadline_utc=(body.get("deadlineUtc") or "").strip(),
            provider=provider,
            model=model,
            max_estimated_cost=float(body.get("maxEstimatedCost") or 0),
            user_timezone=(body.get("userTimezone") or "Europe/Rome").strip(),
        )
        row = SCHEDULER.schedule_economy(row)
        STORE.note_action(
            "orario",
            "fatto",
            agent,
            f"in fascia economica: {prompt[:100]}",
            row.get("status", ""),
        )
        return {"schedule": row}
    every = int(body.get("everyMin") or 0)
    clock = (body.get("atHhmm") or "").strip()
    if not clock and every < schedules.MIN_MINUTI:
        return {"error": "serve un orario (HH:MM) oppure ogni quanti minuti"}, 400
    row = STORE.add_schedule(agent["id"], prompt, every, clock)
    STORE.update_schedule(row["id"], nextRun=schedules.next_run(row))
    row = STORE.schedule(row["id"]) or row
    STORE.note_action(
        "orario", "fatto", agent, f"{schedules.describe(row)}: {prompt[:100]}"
    )
    publish({"kind": "schedules", "schedules": STORE.schedules()})
    return {"schedule": row}


@route("PATCH", "/api/schedules/([a-f0-9]+)")
def _patch_schedule(match, body, _query):
    row = STORE.update_schedule(match.group(1), **body)
    if not row:
        return {"error": "orario sconosciuto"}, 404
    if row.get("kind") == "economy":
        # I campi propri dell'economy scheduling non toccano nextRun/everyMin:
        # un ricalcolo esplicito passa da schedule_economy, non da qui.
        if (
            body.get("provider")
            or body.get("model")
            or body.get("deadlineUtc")
            or body.get("priority")
        ):
            row = SCHEDULER.schedule_economy(row)
        publish({"kind": "schedules", "schedules": STORE.schedules()})
        return {"schedule": row}
    if "everyMin" in body or "atHhmm" in body or body.get("enabled"):
        row = STORE.update_schedule(row["id"], nextRun=schedules.next_run(row))
    publish({"kind": "schedules", "schedules": STORE.schedules()})
    return {"schedule": row}


@route("DELETE", "/api/schedules/([a-f0-9]+)")
def _delete_schedule(match, _body, _query):
    if not STORE.delete_schedule(match.group(1)):
        return {"error": "orario sconosciuto"}, 404
    publish({"kind": "schedules", "schedules": STORE.schedules()})
    return {"ok": True}


@route("POST", "/api/schedules/([a-f0-9]+)/now")
def _run_schedule(match, _body, _query):
    row = STORE.schedule(match.group(1))
    if not row:
        return {"error": "orario sconosciuto"}, 404
    return {"why": SCHEDULER.fire(row)}


@route("GET", "/api/comparisons")
def _comparisons(_match, _body, _query):
    return {"comparisons": STORE.comparisons()}


@route("POST", "/api/comparisons")
def _add_comparison(_match, body, _query):
    outcome = HUB.compare(body.get("prompt") or "", body.get("agentIds") or [])
    if outcome.get("error"):
        return outcome, 400
    return outcome


@route("POST", "/api/comparisons/([a-f0-9]+)/choose")
def _choose(match, body, _query):
    decided = STORE.decide_comparison(
        match.group(1), body.get("winnerId") or "", body.get("why") or ""
    )
    if not decided:
        return {"error": "confronto sconosciuto"}, 404
    STORE.note_action("confronto", "fatto", None, f"scelto { decided['winnerName'] or '(nessuno)'}", decided["why"])
    publish({"kind": "comparisons", "comparisons": STORE.comparisons()})
    publish(
        {"kind": "arena", "ratings": STORE.ratings(), "models": STORE.ratings("model")}
    )
    return {"comparison": decided}


@route("GET", "/api/arena")
def _arena(_match, _body, query):
    kind = (query.get("kind") or ["agent"])[0]
    if kind not in ("agent", "model"):
        kind = "agent"
    return {"ratings": STORE.ratings(kind), "kind": kind}


@route("GET", "/api/search")
def _search(_match, _body, query):
    return {
        "results": STORE.search_messages(
            (query.get("q") or [""])[0],
            int((query.get("limit") or ["60"])[0]),
            (query.get("thread") or [""])[0],
            (query.get("author") or [""])[0],
            (query.get("role") or [""])[0],
        )
    }


@route("GET", "/api/alerts")
def _alerts(_match, _body, _query):
    return {"alerts": alerts.recent()}


@route("POST", "/api/alerts/clear")
def _alerts_clear(_match, _body, _query):
    alerts.clear()
    return {"ok": True}


# Webhook in uscita: un gancio per evento, con firma HMAC facoltativa.


@route("GET", "/api/events/hooks")
def _event_hooks(_match, _body, _query):
    return {"hooks": STORE.event_hooks()}


@route("POST", "/api/events/hooks")
def _add_event_hook(_match, body, _query):
    event = (body.get("event") or "").strip()
    url = (body.get("url") or "").strip()
    if not event or not url:
        return {"error": "servono evento e indirizzo"}, 400
    hook = STORE.add_event_hook(event, url, (body.get("secret") or "").strip())
    return {"hook": hook}


@route("DELETE", "/api/events/hooks/([a-f0-9]+)")
def _delete_event_hook(match, _body, _query):
    if not STORE.delete_event_hook(match.group(1)):
        return {"error": "gancio sconosciuto"}, 404
    return {"deleted": match.group(1)}


@route("POST", "/api/events/emit")
def _emit_event(_match, body, _query):
    """Prova il bus: emette un evento senza aspettare che capiti da solo."""
    event = (body.get("event") or "").strip()
    if not event:
        return {"error": "manca l'evento"}, 400
    events.dispatch(STORE, event, body.get("payload") or {})
    return {"emitted": event}


# Guardrail: mascherare i dati personali e segnalare i contenuti vietati.


@route("POST", "/api/guardrails/redact")
def _guardrails_redact(_match, body, _query):
    return {"text": guardrails.redact(body.get("text") or "")}


@route("POST", "/api/guardrails/check")
def _guardrails_check(_match, body, _query):
    extra = tuple(body.get("patterns") or [])
    return {"violations": guardrails.blocked(body.get("text") or "", extra)}


@route("GET", "/api/audit")
def _audit(_match, _body, query):
    return {
        "audit": STORE.audit(
            int((query.get("limit") or ["200"])[0]), (query.get("kind") or [""])[0]
        )
    }


@route("GET", "/api/proposals")
def _proposals(_match, _body, query):
    path = (query.get("path") or [""])[0]
    state = (query.get("state") or [""])[0]
    proposals = STORE.proposals(200)
    if path:
        proposals = [p for p in proposals if p["path"] == path]
    if state:
        proposals = [p for p in proposals if p["state"] == state]
    return {"proposals": proposals}


@route("GET", "/api/proposals/([a-f0-9]+)/hunks")
def _proposal_hunks(match, _body, _query):
    proposal = STORE.proposal(match.group(1))
    if not proposal:
        return {"error": "proposta sconosciuta"}, 404
    return {
        "id": proposal["id"],
        "path": proposal["path"],
        "state": proposal["state"],
        "why": proposal["why"],
        "agentName": proposal["agentName"],
        "hunks": selfedit.parse_hunks(proposal["diff"]),
    }


@route("POST", "/api/proposals/([a-f0-9]+)/apply-hunks")
def _apply_hunks(match, body, _query):
    editor = selfedit.Editor(STORE)
    try:
        keep = [int(index) for index in (body.get("keep") or [])]
        outcome = editor.apply_hunks(match.group(1), keep)
    except (selfedit.EditError, ValueError) as error:
        return {"error": str(error)}, 400
    STORE.note_action(
        "codice",
        "fatto" if outcome["applied"] else "rifiutato",
        None,
        f"applica hunk {match.group(1)}",
        "" if outcome["applied"] else "i test non passavano",
    )
    publish({"kind": "panel"})
    return outcome


@route("POST", "/api/proposals/([a-f0-9]+)/apply")
def _apply_proposal(match, _body, _query):
    editor = selfedit.Editor(STORE)
    try:
        outcome = editor.apply(match.group(1))
    except selfedit.EditError as error:
        return {"error": str(error)}, 400
    STORE.note_action(
        "codice",
        "fatto" if outcome["applied"] else "rifiutato",
        None,
        f"applica {match.group(1)}",
        "" if outcome["applied"] else "i test non passavano",
    )
    publish({"kind": "panel"})
    return outcome


@route("POST", "/api/proposals/([a-f0-9]+)/rollback")
def _rollback_proposal(match, _body, _query):
    editor = selfedit.Editor(STORE)
    try:
        outcome = editor.rollback(match.group(1))
    except selfedit.EditError as error:
        return {"error": str(error)}, 400
    STORE.note_action("codice", "fatto", None, f"ritira {match.group(1)}")
    publish({"kind": "panel"})
    return outcome


@route("GET", "/api/costs")
def _costs(_match, _body, _query):
    """Il conto: per agente, per giorno, e da dove vengono i numeri."""
    return {**STORE.spending(), "pricing": pricing.state()}


@route("GET", "/api/costs/report")
def _costs_report(_match, _body, query):
    """AI Cost Governor (T-006): spesa, quota gratis e risparmio mancato."""
    group = (query.get("group") or ["provider"])[0]
    if group not in STORE.REPORT_GROUPS:
        return {"error": "group deve essere task, role, provider, model o window"}, 400
    start = float((query.get("from") or ["0"])[0] or 0)
    end = float((query.get("to") or ["0"])[0] or 0)
    return STORE.costs_report(group, start, end)


@route("GET", "/api/metrics")
def _metrics(_match, _body, _query):
    """La salute del lavoro: costo, latenza, qualita' ed errori, in un colpo."""
    return STORE.metrics()


@route("POST", "/api/pricing/refresh")
def _refresh_pricing(_match, _body, _query):
    learned = pricing.refresh()
    publish({"kind": "pricing", "pricing": pricing.state()})
    return {"learned": learned, "pricing": pricing.state()}


@route("GET", "/api/pricing/calendar")
def _pricing_calendar(_match, _body, _query):
    """Il Pricing Calendar (T-006): righe in configurazione, non nel codice."""
    return pricing.calendar_state()


@route("POST", "/api/pricing/calendar/verify")
def _pricing_calendar_verify(_match, body, _query):
    """Segna oggi come data di verifica per le righe indicate (o tutte)."""
    state = pricing.verify_calendar(
        str(body.get("provider") or ""), str(body.get("model") or "")
    )
    publish({"kind": "pricingCalendar", "calendar": state})
    return state


@route("GET", "/api/memories")
def _memories(_match, _body, query):
    agent_id = (query.get("agent") or [""])[0]
    if not STORE.agent(agent_id):
        return {"error": "agente sconosciuto"}, 404
    return {
        "agent": agent_id,
        "memories": STORE.memory.all_of(agent_id),
        "searchable": STORE.memory.searchable,
    }


@route("POST", "/api/memories")
def _remember(_match, body, _query):
    agent_id = body.get("agent") or ""
    if not STORE.agent(agent_id):
        return {"error": "agente sconosciuto"}, 404
    text = (body.get("text") or "").strip()
    if not text:
        return {"error": "manca il testo"}, 400
    kind = (
        body.get("kind") if body.get("kind") in ("appunto", "archivio") else "appunto"
    )
    row = STORE.memory.add(agent_id, text, kind=kind)
    publish({"kind": "memory", "agentId": agent_id, "done": ["aggiunto a mano"]})
    return {"memory": row}


@route("POST", "/api/memories/forget")
def _forget(_match, body, _query):
    agent_id = body.get("agent") or ""
    if not STORE.agent(agent_id):
        return {"error": "agente sconosciuto"}, 404
    gone = STORE.memory.forget(agent_id, body.get("text") or "")
    publish({"kind": "memory", "agentId": agent_id, "done": [f"tolte {gone}"]})
    return {"forgotten": gone}


@route("POST", "/api/threads/clear")
def _clear(_match, body, _query):
    thread = body.get("thread") or ""
    if not thread:
        return {"error": "manca il thread"}, 400
    STORE.clear_thread(thread)
    publish({"kind": "cleared", "thread": thread})
    return {"cleared": thread}


@route("GET", "/api/models")
def _models(_match, _body, query):
    """The models an endpoint actually offers, asked to the endpoint itself."""
    provider = (query.get("provider") or [""])[0]
    base = (query.get("baseUrl") or [""])[0]
    if provider == "ollama":
        models = providers.installed_models(base)
        return (
            {"models": models}
            if models
            else {
                "models": [],
                "error": "Ollama non risponde su "
                + (base or providers.DEFAULT_BASE["ollama"]),
            }
        )
    return {"models": providers.CATALOG.get(provider) or []}


@route("GET", "/api/models/table")
def _models_table(_match, _body, _query):
    """Ogni servizio con i suoi modelli e il prezzo, se e' nel listino."""
    rows = []
    for provider in providers.provider_options():
        models = []
        for model in provider["models"]:
            rate = pricing.rates(provider["id"], model)
            models.append(
                {
                    "id": model,
                    "in": rate["in"] if rate else None,
                    "out": rate["out"] if rate else None,
                    "cacheRead": rate["cacheRead"] if rate else None,
                }
            )
        rows.append(
            {
                "id": provider["id"],
                "label": provider["label"],
                "needsKey": provider["needsKey"],
                "models": models,
            }
        )
    return {"providers": rows, "asOf": pricing.state()["asOf"]}


_OLLAMA_RESTART_INSTRUCTIONS = (
    "Le impostazioni sono salvate ma non ancora attive: Ollama va riavviato a "
    "mano (OLLAMA_MAX_LOADED_MODELS, OLLAMA_NUM_PARALLEL, OLLAMA_FLASH_ATTENTION, "
    "OLLAMA_KV_CACHE_TYPE nell'ambiente, poi 'ollama serve' di nuovo)."
)


# ------------------------------------------------- modelli locali (T-041a)
#
# Pannello "Modelli locali" (RFC-011 SS3.1-SS3.4) sopra l'archivio di
# `local_model_profile.py` (T-040). Riservate al proprietario, come le altre
# rotte di controllo del sistema (bundle di divisione, Cognitive, Data
# Center): un profilo tocca system prompt, regole e limiti di un modello che
# risponde per conto del sistema.


def _local_models_forbidden():
    return {"error": "solo il proprietario puo' gestire i modelli locali"}, 403


def _local_model_installed_by_tag() -> dict[str, dict]:
    return {
        m["name"]: m for m in providers.installed_models_detailed() if m.get("name")
    }


def _lmp_dest_dir() -> Path:
    """Letto ogni volta dall'attributo del modulo (non un default legato
    all'importazione): le prove possono isolare l'archivio sovrascrivendo
    `local_model_profile.DEFAULT_ARCHIVE_DIR`, come `division_bundle.ROOT`."""
    return Path(local_model_profile.DEFAULT_ARCHIVE_DIR)


def _lmp_settings_path() -> Path:
    return Path(local_model_profile.DEFAULT_SERVER_SETTINGS_PATH)


@route("GET", "/api/local-model-profiles")
def _local_model_profiles_list(_match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    profiles = local_model_profile.list_profiles(_lmp_dest_dir())
    profiled_tags = {p.get("ollama_tag") for p in profiles}
    unprofiled = [
        {"ollamaTag": tag, "sizeBytes": model.get("size"), "profiled": False}
        for tag, model in _local_model_installed_by_tag().items()
        if tag not in profiled_tags
    ]
    return {"profiles": profiles, "unprofiled": unprofiled}


@route("GET", "/api/local-model-profiles/([^/]+)")
def _local_model_profile_detail(match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    profile_id = match.group(1)
    dest_dir = _lmp_dest_dir()
    profile = local_model_profile.get_profile(profile_id, dest_dir)
    if profile is None:
        return {"error": f"profilo sconosciuto: {profile_id}"}, 404
    history = []
    for revision in local_model_profile.history_revisions(profile_id, dest_dir):
        snapshot = local_model_profile.get_profile_revision(
            profile_id, revision, dest_dir
        )
        if snapshot is not None:
            history.append(
                {
                    "revision": revision,
                    "updatedAt": snapshot.get("updated_at"),
                    "current": revision == profile.get("revision"),
                }
            )
    history.sort(key=lambda h: int(h.get("revision") or 0), reverse=True)
    return {"profile": profile, "history": history}


@route("POST", "/api/local-model-profiles")
def _local_model_profile_create(_match, body, _query):
    """Crea un profilo iniziale (solo i default del contratto) per un
    modello installato in Ollama ma non ancora profilato (requisito 1,
    "senza profilo")."""
    if not is_admin():
        return _local_models_forbidden()
    ollama_tag = (body.get("ollamaTag") or "").strip()
    if not ollama_tag:
        return {"error": "manca 'ollamaTag'"}, 400
    dest_dir = _lmp_dest_dir()
    profile_id = local_model_profile.profile_id_for_tag(ollama_tag)
    if local_model_profile.get_profile(profile_id, dest_dir) is not None:
        return {"error": f"esiste gia' un profilo per '{ollama_tag}'"}, 409
    data: dict = {"id": profile_id, "ollama_tag": ollama_tag, "roles": {"assigned": []}}
    try:
        saved = local_model_profile.save_profile(
            data,
            dest_dir=dest_dir,
            store=STORE,
            actor=current_user_id() or "admin",
            why="creato dal pannello per un modello senza profilo",
        )
    except local_model_profile.ProfileError as error:
        return {"error": str(error)}, 422
    return {"profile": saved}


def _local_model_profile_body(match, body) -> dict:
    data = dict(body)
    data.pop("revision", None)
    data["id"] = match.group(1)
    return data


@route("POST", "/api/local-model-profiles/([^/]+)/diff")
def _local_model_profile_diff(match, body, _query):
    """Anteprima della differenza (requisito 5), senza salvare nulla."""
    if not is_admin():
        return _local_models_forbidden()
    profile_id = match.group(1)
    data = _local_model_profile_body(match, body)
    filled = local_model_profile.apply_profile_defaults(data)
    errors = local_model_profile.validate_profile(filled)
    if errors:
        return {"error": "profilo non valido: " + "; ".join(errors)}, 422
    existing = local_model_profile.get_profile(profile_id, _lmp_dest_dir())
    changes = local_model_profile.diff_profiles(existing, filled)
    return {"diff": changes, "currentRevision": (existing or {}).get("revision")}


@route("PUT", "/api/local-model-profiles/([^/]+)")
def _local_model_profile_save(match, body, _query):
    """Salva un profilo (requisiti 1, 3, 5, 6): validazione sullo schema ->
    422 con errori leggibili; controllo di revisione ottimistico -> 409 se
    la revisione inviata non e' l'ultima (stesso principio del B21 della
    memoria: chi ha aperto il profilo rimanda la revisione che ha visto)."""
    if not is_admin():
        return _local_models_forbidden()
    profile_id = match.group(1)
    dest_dir = _lmp_dest_dir()
    existing = local_model_profile.get_profile(profile_id, dest_dir)
    if existing is not None:
        try:
            sent_revision = int(body.get("revision"))
        except (TypeError, ValueError):
            sent_revision = None
        if sent_revision != int(existing["revision"]):
            return {
                "error": "il profilo e' stato modificato nel frattempo",
                "currentRevision": existing["revision"],
                "current": existing,
            }, 409
    data = _local_model_profile_body(match, body)
    try:
        saved = local_model_profile.save_profile(
            data,
            dest_dir=dest_dir,
            store=STORE,
            actor=current_user_id() or "admin",
            why=str(body.get("why") or ""),
        )
    except local_model_profile.ProfileError as error:
        return {"error": str(error)}, 422
    return {"profile": saved}


@route("POST", "/api/local-model-profiles/([^/]+)/rollback")
def _local_model_profile_rollback(match, body, _query):
    """Ritorno indietro con un clic (requisito 5)."""
    if not is_admin():
        return _local_models_forbidden()
    profile_id = match.group(1)
    raw_revision = body.get("toRevision")
    try:
        to_revision = int(raw_revision) if raw_revision is not None else None
    except (TypeError, ValueError):
        return {"error": "'toRevision' non numerica"}, 400
    try:
        restored = local_model_profile.rollback_profile(
            profile_id,
            dest_dir=_lmp_dest_dir(),
            to_revision=to_revision,
            store=STORE,
            actor=current_user_id() or "admin",
            why=str(body.get("why") or ""),
        )
    except local_model_profile.ProfileError as error:
        return {"error": str(error)}, 404
    return {"profile": restored}


@route("POST", "/api/local-model-profiles/([^/]+)/quick-test")
def _local_model_profile_quick_test(match, body, _query):
    """Prova rapida (requisito 2): mai un crash, 503 se Ollama non risponde."""
    if not is_admin():
        return _local_models_forbidden()
    profile_id = match.group(1)
    try:
        result = providers.ollama_quick_test(
            profile_id, str(body.get("prompt") or ""), dest_dir=_lmp_dest_dir()
        )
    except providers.ProviderError as error:
        return {"error": str(error)}, 503
    return result


# ---- valutazione per ruolo e promozione a `stable` (T-043a, RFC-011 §8 punto 4)
#
# Stesso schema di autorizzazione delle rotte del pannello: solo proprietario.
# `role_eval.default_ask`/`default_embedder` sono il punto in cui le prove
# iniettano un Ollama finto (`mock.patch.object(role_eval, "default_ask",
# ...)`).


@route("POST", "/api/local-model-profiles/([^/]+)/role-eval")
def _local_model_profile_role_eval_run(match, body, _query):
    """Avvia la valutazione del modello di un profilo per un ruolo; scrive il
    report e applica la regola inversa (stable sotto soglia -> recovery)."""
    if not is_admin():
        return _local_models_forbidden()
    profile_id = match.group(1)
    role = str(body.get("role") or "")
    if role not in role_eval.ROLES:
        return {"error": f"ruolo non valutabile: { role!r} (validi: { ', '.join( role_eval.ROLES)})"}, 400
    dest_dir = _lmp_dest_dir()
    if local_model_profile.get_profile(profile_id, dest_dir) is None:
        return {"error": f"profilo sconosciuto: {profile_id}"}, 404
    try:
        report = role_eval.run_role_eval(profile_id, role, dest_dir=dest_dir)
        demoted = role_eval.register_evaluation(
            report, dest_dir=dest_dir, store=STORE, actor=current_user_id() or "admin"
        )
    except role_eval.RoleEvalError as error:
        return {"error": str(error)}, 422
    except (httpx.HTTPError, OSError) as error:
        return {"error": f"Ollama non risponde: {error}"}, 503
    report.pop("reportPath", None)
    return {"report": report, "demoted": demoted is not None, "profile": demoted}


@route("GET", "/api/local-model-profiles/([^/]+)/role-eval/([a-z_]+)")
def _local_model_profile_role_eval_latest(match, _body, _query):
    """L'ultimo report di valutazione del modello per un ruolo."""
    if not is_admin():
        return _local_models_forbidden()
    profile_id, role = match.group(1), match.group(2)
    if role not in role_eval.ROLES:
        return {"error": f"ruolo non valutabile: {role!r}"}, 400
    path = role_eval.latest_report_path(profile_id, role)
    if path is None:
        return {"error": f"nessun report di '{role}' per {profile_id}"}, 404
    try:
        return {"report": role_eval.read_report(path), "reportFile": path.name}
    except role_eval.RoleEvalError as error:
        return {"error": str(error)}, 422


@route("POST", "/api/local-model-profiles/([^/]+)/role-eval/([a-z_]+)/promote")
def _local_model_profile_role_eval_promote(match, body, _query):
    """Richiesta di promozione a `stable`: il corpo deve portare
    `approvedByOwner: true` (booleano esatto); usa l'ultimo report del ruolo."""
    if not is_admin():
        return _local_models_forbidden()
    profile_id, role = match.group(1), match.group(2)
    if body.get("approvedByOwner") is not True:
        return {
            "error": "serve l'approvazione esplicita del proprietario (approvedByOwner: true)"
        }, 400
    if role not in role_eval.ROLES:
        return {"error": f"ruolo non valutabile: {role!r}"}, 400
    dest_dir = _lmp_dest_dir()
    if local_model_profile.get_profile(profile_id, dest_dir) is None:
        return {"error": f"profilo sconosciuto: {profile_id}"}, 404
    path = role_eval.latest_report_path(profile_id, role)
    if path is None:
        return {"error": f"nessun report di '{role}': avvia prima una valutazione"}, 404
    try:
        saved = role_eval.promote_to_stable(
            profile_id,
            role,
            path,
            True,
            dest_dir=dest_dir,
            store=STORE,
            actor=current_user_id() or "admin",
            why=str(body.get("why") or ""),
        )
    except role_eval.RoleEvalError as error:
        return {"error": str(error)}, 422
    return {"profile": saved}


# ------------------------------------------------- auto-sviluppo della squadra (T-044a)
#
# Ciclo osserva -> propone -> sperimenta -> applica -> annulla sui soli PARAMETRI del
# profilo (RFC-011 SS3.6). Solo proprietario, come le rotte dei modelli locali. Un
# esperimento parte in un thread di background (202) e si legge con GET; applicare
# richiede `approvedByOwner: true`. L'Ollama finto delle prove entra da
# `role_eval.default_ask`, come per la valutazione per ruolo.

_TEAM_DEV_STATUS = {
    "not_found": 404,
    "conflict": 409,
    "busy": 409,
    "forbidden": 403,
    "invalid": 400,
}


def _team_dev_dir() -> Path:
    """Letto ogni volta dall'attributo del modulo, cosi' le prove possono isolarlo."""
    return Path(team_dev.DEFAULT_DATA_DIR)


def _team_dev_error(error: "team_dev.TeamDevError"):
    return {"error": str(error)}, _TEAM_DEV_STATUS.get(error.kind, 400)


def _team_dev_actor() -> str:
    return current_user_id() or "admin"


@route("GET", "/api/team-dev/observation")
def _team_dev_observation(_match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    try:
        return {
            "observation": team_dev.observe_team(
                dest_dir=_lmp_dest_dir(), data_dir=_team_dev_dir()
            )
        }
    except team_dev.TeamDevError as error:
        return {"error": str(error)}, 422


@route("GET", "/api/team-dev/settings")
def _team_dev_settings_get(_match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    try:
        return {"settings": team_dev.get_settings(_team_dev_dir())}
    except team_dev.TeamDevError as error:
        return {"error": str(error)}, 422


@route("PUT", "/api/team-dev/settings")
def _team_dev_settings_put(_match, body, _query):
    if not is_admin():
        return _local_models_forbidden()
    try:
        saved = team_dev.save_settings(
            dict(body),
            _team_dev_dir(),
            store=STORE,
            actor=_team_dev_actor(),
            why=str(body.get("why") or ""),
        )
    except team_dev.TeamDevError as error:
        return {"error": str(error)}, 400
    return {"settings": saved}


@route("POST", "/api/team-dev/propose")
def _team_dev_propose(_match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    try:
        result = team_dev.propose_changes(
            dest_dir=_lmp_dest_dir(), data_dir=_team_dev_dir()
        )
    except team_dev.TeamDevError as error:
        return {"error": str(error)}, 422
    return {
        "created": result["created"],
        "existing": result["existing"],
        "skipped": result["skipped"],
    }


@route("GET", "/api/team-dev/proposals")
def _team_dev_proposals_list(_match, _body, query):
    if not is_admin():
        return _local_models_forbidden()
    status = (query.get("status") or [""])[0] or None
    role = (query.get("role") or [""])[0] or None
    return {
        "proposals": team_dev.list_proposals(_team_dev_dir(), status=status, role=role)
    }


@route("GET", "/api/team-dev/proposals/([^/]+)")
def _team_dev_proposal_detail(match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    try:
        return {"proposal": team_dev.get_proposal(match.group(1), _team_dev_dir())}
    except team_dev.TeamDevError as error:
        return _team_dev_error(error)


@route("POST", "/api/team-dev/proposals/([^/]+)/experiment")
def _team_dev_proposal_experiment(match, _body, _query):
    """Controlli subito (404/409), poi l'esperimento gira in un thread: risposta 202."""
    if not is_admin():
        return _local_models_forbidden()
    proposal_id, data_dir, dest_dir = match.group(1), _team_dev_dir(), _lmp_dest_dir()
    actor = _team_dev_actor()
    try:
        proposal = team_dev.begin_experiment(
            proposal_id, dest_dir=dest_dir, data_dir=data_dir, store=STORE, actor=actor
        )
    except team_dev.TeamDevError as error:
        return _team_dev_error(error)

    def _run():
        try:
            team_dev.execute_experiment(
                proposal_id,
                dest_dir=dest_dir,
                data_dir=data_dir,
                store=STORE,
                actor=actor,
            )
        except (
            Exception
        ) as error:  # il lock e' gia' rilasciato; lo stato va reso leggibile
            with contextlib.suppress(Exception):
                stuck = team_dev.get_proposal(proposal_id, data_dir)
                if stuck["status"] == "running":
                    team_dev._fail(
                        stuck, f"errore interno: {error}", data_dir, STORE, actor
                    )

    threading.Thread(target=_run, daemon=True, name=f"team-dev-{proposal_id}").start()
    return {"proposal": proposal, "status": "running"}, 202


@route("POST", "/api/team-dev/proposals/([^/]+)/apply")
def _team_dev_proposal_apply(match, body, _query):
    if not is_admin():
        return _local_models_forbidden()
    if body.get("approvedByOwner") is not True:
        return {
            "error": "serve l'approvazione esplicita del proprietario (approvedByOwner: true)"
        }, 400
    try:
        proposal = team_dev.apply_proposal(
            match.group(1),
            True,
            dest_dir=_lmp_dest_dir(),
            data_dir=_team_dev_dir(),
            store=STORE,
            approved_by=_team_dev_actor(),
        )
    except team_dev.TeamDevError as error:
        return _team_dev_error(error)
    return {"proposal": proposal}


@route("POST", "/api/team-dev/proposals/([^/]+)/undo")
def _team_dev_proposal_undo(match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    try:
        proposal = team_dev.undo_proposal(
            match.group(1),
            dest_dir=_lmp_dest_dir(),
            data_dir=_team_dev_dir(),
            store=STORE,
            actor=_team_dev_actor(),
        )
    except team_dev.TeamDevError as error:
        return _team_dev_error(error)
    return {"proposal": proposal}


@route("POST", "/api/team-dev/proposals/([^/]+)/reject")
def _team_dev_proposal_reject(match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    try:
        proposal = team_dev.reject_proposal(
            match.group(1),
            data_dir=_team_dev_dir(),
            store=STORE,
            actor=_team_dev_actor(),
        )
    except team_dev.TeamDevError as error:
        return _team_dev_error(error)
    return {"proposal": proposal}


@route("GET", "/api/ollama-server-settings")
def _ollama_server_settings_get(_match, _body, _query):
    if not is_admin():
        return _local_models_forbidden()
    return {"settings": local_model_profile.get_server_settings(_lmp_settings_path())}


@route("PUT", "/api/ollama-server-settings")
def _ollama_server_settings_save(_match, body, _query):
    """Salva le impostazioni server: stessa concorrenza ottimistica dei
    profili -> 409 se la revisione non e' l'ultima. Non riavvia Ollama
    (fuori da T-041a): solo il salvataggio e le istruzioni per il riavvio
    manuale (requisito 1)."""
    if not is_admin():
        return _local_models_forbidden()
    settings_path = _lmp_settings_path()
    existing = local_model_profile.get_server_settings(settings_path)
    existing_revision = existing.get("revision")
    if existing_revision is not None:
        try:
            sent_revision = int(body.get("revision"))
        except (TypeError, ValueError):
            sent_revision = None
        if sent_revision != int(existing_revision):
            return {
                "error": "le impostazioni sono state modificate nel frattempo",
                "currentRevision": existing_revision,
                "current": existing,
            }, 409
    data = dict(body)
    data.pop("revision", None)
    try:
        saved = local_model_profile.save_server_settings(
            data,
            path=settings_path,
            store=STORE,
            actor=current_user_id() or "admin",
            why=str(body.get("why") or ""),
        )
    except local_model_profile.ProfileError as error:
        return {"error": str(error)}, 422
    return {"settings": saved, "instructions": _OLLAMA_RESTART_INSTRUCTIONS}


@route("POST", "/api/ollama-server-settings/apply")
def _ollama_server_settings_apply(_match, _body, _query):
    """Registra la richiesta di applicare le impostazioni correnti e mostra
    cosa fare: il riavvio automatico di Ollama resta fuori da T-041a."""
    if not is_admin():
        return _local_models_forbidden()
    settings = local_model_profile.get_server_settings(_lmp_settings_path())
    STORE.ledger.write(
        action="ollama_server_settings.apply_requested",
        outcome="ok",
        actor=current_user_id() or "admin",
        agent={},
        detail=f"revisione {settings.get('revision')}",
        why="richiesta di applicazione dal pannello",
    )
    return {"registered": True, "instructions": _OLLAMA_RESTART_INSTRUCTIONS}


@route("GET", "/api/observability")
def _observability(_match, _body, query):
    """Il tracciato: le ultime risposte con tempo, token e costo."""
    limit = int((query.get("limit") or ["100"])[0])
    messages = STORE.recent_messages(limit)
    answered = [m for m in messages if m.get("ms")]
    summary = {
        "count": len(messages),
        "costUsd": round(sum(m["costUsd"] or 0 for m in messages), 6),
        "tokensOut": sum(m["tokensOut"] or 0 for m in messages),
        "avgMs": (
            round(sum(m["ms"] or 0 for m in answered) / len(answered))
            if answered
            else 0
        ),
    }
    return {"messages": messages, "summary": summary}


@route("GET", "/api/observability/events")
def _observability_events(_match, _body, query):
    """Eventi discreti e tipizzati (RFC-009 SS3.6, T-018c1): filtro lato
    database su `kind`/`risk_level`/`since`, con paginazione a limite massimo."""
    kind = (query.get("kind") or [""])[0].strip()
    risk_level = (query.get("risk_level") or [""])[0].strip()
    since_raw = (query.get("since") or [""])[0].strip()
    try:
        since = float(since_raw) if since_raw else 0.0
    except ValueError:
        return {"error": "since deve essere un timestamp numerico (secondi Unix)"}, 400
    limit = int((query.get("limit") or ["100"])[0])
    return {
        "events": STORE.events(
            kind=kind, risk_level=risk_level, since=since, limit=limit
        )
    }


@route("GET", "/api/prompts")
def _prompts(_match, _body, _query):
    return {"prompts": STORE.prompts(owner=visible_owner())}


@route("POST", "/api/prompts")
def _add_prompt(_match, body, _query):
    text = (body.get("text") or "").strip()
    if not text:
        return {"error": "manca il testo del prompt"}, 400
    title = (body.get("title") or "").strip()
    return {"prompt": STORE.add_prompt(title, text, owner_of(body))}


@route("DELETE", "/api/prompts/([a-f0-9]+)")
def _delete_prompt(match, _body, _query):
    if not owns(STORE.prompt(match.group(1))):
        return {"error": "prompt sconosciuto"}, 404
    if not STORE.delete_prompt(match.group(1)):
        return {"error": "prompt sconosciuto"}, 404
    return {"deleted": match.group(1)}


@route("GET", "/api/prompts/([a-f0-9]+)/versions")
def _prompt_versions(match, _body, _query):
    if not owns(STORE.prompt(match.group(1))):
        return {"error": "prompt sconosciuto"}, 404
    return {"versions": STORE.prompt_versions(match.group(1))}


@route("POST", "/api/prompts/([a-f0-9]+)/versions")
def _save_prompt_version(match, body, _query):
    prompt_id = match.group(1)
    if not owns(STORE.prompt(prompt_id)):
        return {"error": "prompt sconosciuto"}, 404
    text = (body.get("text") or "").strip()
    if not text:
        return {"error": "manca il testo della versione"}, 400
    version = STORE.save_prompt_version(
        prompt_id,
        text,
        (body.get("note") or "").strip(),
        deploy=bool(body.get("deploy", True)),
    )
    return {"version": version}


@route("POST", "/api/prompts/([a-f0-9]+)/deploy")
def _deploy_prompt_version(match, body, _query):
    prompt_id = match.group(1)
    if not owns(STORE.prompt(prompt_id)):
        return {"error": "prompt sconosciuto"}, 404
    if not STORE.deploy_prompt_version(prompt_id, int(body.get("version") or 0)):
        return {"error": "versione sconosciuta"}, 404
    return {"deployed": STORE.deployed_version(prompt_id)}


@route("GET", "/api/prompts/([a-f0-9]+)/metrics")
def _prompt_metrics(match, _body, _query):
    if not owns(STORE.prompt(match.group(1))):
        return {"error": "prompt sconosciuto"}, 404
    return {"metrics": STORE.prompt_metrics(match.group(1))}


@route("GET", "/api/prompt-templates")
def _prompt_templates(_match, _body, _query):
    """La libreria di template del Prompt Studio, con le variabili richieste."""
    return {"templates": prompt_studio.list_templates()}


@route("POST", "/api/prompt-templates/([a-z]+)/render")
def _prompt_template_render(match, body, _query):
    """Compila un template coi valori del contesto."""
    name = match.group(1)
    if name not in prompt_studio.TEMPLATES:
        return {"error": f"template sconosciuto: {name}"}, 404
    return {"text": prompt_studio.build(name, body.get("context") or {})}


def _playground_agent(body: dict) -> dict | None:
    """L'agente da usare nel playground: uno esistente, o uno costruito al volo."""
    if body.get("agentId"):
        return STORE.agent(body["agentId"])
    model = (body.get("model") or "").strip()
    if not model:
        return None
    return {
        "id": "playground",
        "name": "playground",
        "kind": body.get("kind") or "api",
        "provider": (body.get("provider") or "").strip(),
        "model": model,
        "params": body.get("params") or {},
        "credentialId": body.get("credentialId") or "",
    }


@route("POST", "/api/playground")
def _playground(_match, body, _query):
    """Prova un prompt su un modello, senza creare un agente ne' sporcare una chat."""
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return {"error": "manca il prompt da provare"}, 400
    agent = _playground_agent(body)
    if agent is None:
        return {"error": "indica un agentId, oppure provider e model"}, 400
    secret = STORE.credential_secret(agent.get("credentialId") or "")
    ready, why = providers.probe(agent, secret)
    if not ready:
        return {"error": why}, 400
    started = time.time()
    parts: list[str] = []

    def on_chunk(text: str, channel: str = "text") -> None:
        if channel == "text":
            parts.append(text)

    try:
        usage = providers.run(
            agent,
            secret,
            (body.get("system") or "").strip(),
            [{"role": "user", "content": [{"text": prompt}]}],
            on_chunk,
            lambda: False,
            lambda _p: None,
        )
    except providers.ProviderError as error:
        return {"error": str(error)}, 502
    latency_ms = int((time.time() - started) * 1000)
    tokens_in = int(usage.get("tokensIn") or 0)
    tokens_out = int(usage.get("tokensOut") or 0)
    cost_usd = float(usage.get("costUsd") or 0)
    result = {
        "text": "".join(parts),
        "latencyMs": latency_ms,
        "tokensIn": tokens_in,
        "tokensOut": tokens_out,
        "costUsd": cost_usd,
    }
    prompt_id = body.get("promptId") or ""
    if prompt_id and STORE.prompt(prompt_id):
        result["run"] = STORE.add_prompt_run(
            prompt_id,
            int(body.get("version") or 0),
            agent.get("model") or agent.get("kind") or "",
            latency_ms,
            tokens_in,
            tokens_out,
            cost_usd,
        )
    return result


@route("GET", "/api/knowledge")
def _knowledge(_match, _body, _query):
    return {"documents": STORE.knowledge.documents()}


def _can_read_contract(record) -> bool:
    if is_admin():
        return True
    return getattr(record, "data_classification", None) not in {
        DataClassification.CONFIDENTIAL, DataClassification.RESTRICTED,
    }


@route("GET", "/api/contracts/([a-z-]+)")
def _list_contracts(match, _body, _query):
    if match.group(1) in {"execution-work-order", "dogfood-change"} and not is_admin():
        return {"error": "Solo il proprietario può leggere questo tipo di contratto."}, 403
    return {"contracts": [
        c.to_dict() for c in STORE.contracts.list(match.group(1)) if _can_read_contract(c)
    ]}


@route("GET", "/api/contracts/([a-z-]+)/([^/]+)")
def _get_contract(match, _body, _query):
    if match.group(1) in {"execution-work-order", "dogfood-change"} and not is_admin():
        return {"error": "Solo il proprietario può leggere questo tipo di contratto."}, 403
    contract = STORE.contracts.get(match.group(1), match.group(2))
    if not contract or not _can_read_contract(contract):
        return {"error": "contratto sconosciuto"}, 404
    return {"contract": contract.to_dict()}


@route("POST", "/api/intake")
def _intake(_match, body, _query):
    try:
        result = intake.intake_from_request(body or {})
    except ValueError as error:
        return {"error": str(error)}, 400
    STORE.contracts.save(result.work_order)
    return {
        "requestId": result.request_id,
        "requirements": result.requirements,
        "brief": result.brief,
        "workOrderId": result.work_order.id,
    }


@route("POST", "/api/knowledge")
def _add_knowledge(_match, body, _query):
    text = (body.get("text") or "").strip()
    if not text:
        return {"error": "manca il testo del documento"}, 400
    doc = STORE.knowledge.ingest(body.get("title") or "", text)
    STORE.note_action("conoscenza", "fatto", None, f"caricato «{ doc['title']}» ({ doc['chunks']} pezzi)", doc["id"])
    return {"document": doc}


@route("POST", "/api/knowledge/import")
def _import_knowledge(_match, body, _query):
    path = (body.get("path") or "").strip()
    if not path:
        return {"error": "manca il percorso del file"}, 400
    try:
        text = parsers.parse_file(path)
    except FileNotFoundError:
        return {"error": "file non trovato: " + path}, 404
    except Exception as error:  # noqa: BLE001
        return {"error": str(error)}, 422
    text = (text or "").strip()
    if not text:
        return {"error": "dal file non esce testo leggibile"}, 422
    title = (body.get("title") or "").strip() or Path(path).stem
    doc = STORE.knowledge.ingest(title, text)
    STORE.note_action(
        "conoscenza",
        "fatto",
        None,
        f"importato «{ doc['title']}» da { Path(path).name} ({ doc['chunks']} pezzi)",
        doc["id"],
    )
    return {"document": doc}


@route("POST", "/api/knowledge/ingest")
def _ingest_url(_match, body, _query):
    """Scarica una pagina web e la indicizza, con la fonte scritta accanto."""
    urls = body.get("urls") or (body.get("url") and [body.get("url")]) or []
    title = (body.get("title") or "").strip()
    if isinstance(urls, str):
        urls = [urls]
    if not urls:
        return {"error": "manca un indirizzo da scaricare"}, 400
    documents, errors = [], []
    for url in urls:
        try:
            doc = STORE.knowledge.ingest_url(url, title)
            documents.append(doc)
            STORE.note_action(
                "conoscenza",
                "fatto",
                None,
                f"ingestito «{doc['title']}» da {url} ({doc['chunks']} pezzi)",
                doc["id"],
            )
        except (
            Exception
        ) as error:  # noqa: BLE001 - un indirizzo rotto non ferma gli altri
            errors.append({"url": url, "error": str(error)})
    return {"documents": documents, "errors": errors}


@route("GET", "/api/knowledge/parsers")
def _parsers(_match, _body, _query):
    return {"parsers": parsers.capabilities()}


# ------------------------------------------------------------- A2A (agenti)
#
# Ryzhuk OS espone i suoi agenti con una AgentCard e risponde a message/send;
# cosi' un altro programma A2A puo' farli parlare senza sapere come sono fatti.


def _public_url() -> str:
    return os.environ.get("RYZHUK_OS_PUBLIC_URL") or f"http://localhost:{PORT}"


@route("GET", "/api/a2a/cards")
def _a2a_cards(_match, _body, _query):
    base = _public_url()
    return {"agents": [a2a.agent_card(a, base) for a in STORE.agents()]}


@route("POST", "/api/a2a/rpc")
def _a2a_rpc(_match, body, _query):
    call_id = body.get("id")
    method = body.get("method") or ""
    params = body.get("params") or {}
    if method != "message/send":
        return {
            "jsonrpc": "2.0",
            "id": call_id,
            "error": {"code": -32601, "message": "metodo sconosciuto"},
        }
    text = a2a.text_of_message(params.get("message") or {})
    if not text:
        return {
            "jsonrpc": "2.0",
            "id": call_id,
            "error": {"code": -32602, "message": "messaggio vuoto"},
        }
    agent = STORE.agent(params.get("agentId") or "")
    if not agent and params.get("agent"):
        wanted = (params.get("agent") or "").lower()
        agent = next((a for a in STORE.agents() if a["name"].lower() == wanted), None)
    if not agent:
        return {
            "jsonrpc": "2.0",
            "id": call_id,
            "error": {"code": -32602, "message": "agente sconosciuto"},
        }
    reply = HUB.say_to_agent_now(agent["id"], text)
    if reply.get("error"):
        return {
            "jsonrpc": "2.0",
            "id": call_id,
            "error": {"code": -32000, "message": reply["error"]},
        }
    return {
        "jsonrpc": "2.0",
        "id": call_id,
        "result": {
            "message": {
                "role": "agent",
                "parts": [{"kind": "text", "text": reply.get("text") or ""}],
            }
        },
    }


# Ryzhuk OS come server MCP: un client esterno (Claude Desktop, Cursor, un altro
# Ryzhuk OS) puo' chiamare gli agenti e le stanze come strumenti. Stesso
# trasporto del client (`HttpConnector`): JSON-RPC 2.0, una richiesta per POST.


@route("GET", "/api/mcp/status")
def _mcp_status(_match, _body, _query):
    return {
        "enabled": bool(permissions.setting(STORE, "mcp_server")),
        "url": _public_url().rstrip("/") + "/api/mcp/rpc",
        "tools": [tool["name"] for tool in mcp_server.tools_list()],
    }


@route("POST", "/api/mcp/rpc")
def _mcp_rpc(_match, body, _query):
    call_id = body.get("id")
    if not permissions.setting(STORE, "mcp_server"):
        return {
            "jsonrpc": "2.0",
            "id": call_id,
            "error": {"code": -32000, "message": "il server MCP e' spento"},
        }
    method = body.get("method") or ""
    params = body.get("params") or {}
    try:
        result = mcp_server.dispatch(STORE, HUB, method, params)
    except mcp_server.McpError as error:
        return {
            "jsonrpc": "2.0",
            "id": call_id,
            "error": {"code": error.code, "message": error.message},
        }
    return {"jsonrpc": "2.0", "id": call_id, "result": result}


@route("DELETE", "/api/knowledge/([a-f0-9]+)")
def _delete_knowledge(match, _body, _query):
    if not STORE.knowledge.delete(match.group(1)):
        return {"error": "documento sconosciuto"}, 404
    return {"deleted": match.group(1)}


@route("POST", "/api/knowledge/search")
def _search_knowledge(_match, body, _query):
    query = (body.get("query") or "").strip()
    if not query:
        return {"error": "manca la domanda"}, 400
    mode = body.get("mode") or "ibrida"
    return {
        "results": STORE.knowledge.search(query, int(body.get("k") or 5), mode=mode)
    }


@route("POST", "/api/knowledge/context")
def _knowledge_context(_match, body, _query):
    """Il blocco pronto per il prompt: i pezzi piu' pertinenti, o tutto."""
    if body.get("full"):
        return {"context": STORE.knowledge.full_context()}
    query = (body.get("query") or "").strip()
    if not query:
        return {"error": "manca la domanda"}, 400
    return {"context": STORE.knowledge.context_for(query, int(body.get("k") or 5))}


# ------------------------------------------------- Context Builder (RFC-009 §3.3)


def _context_sources() -> context_builder.ContextSources:
    """Le 4 fonti gia' esistenti, agganciate a STORE/HUB (nessuna duplicazione)."""
    actor = current_user() or {"id": "admin", "role": "admin"}

    def _recall(level: str, scope_id: str, k: int) -> list[dict]:
        try:
            return STORE.shared_memory.recall(actor, level, scope_id, k)
        except (hierarchical_memory.AccessDenied, KeyError):
            return []

    return context_builder.ContextSources(
        search_files=lambda q, k: HUB.code_index.search(q, k),
        search_knowledge=lambda q, k: STORE.knowledge.context_for(q, k),
        recall_memories=_recall,
        list_tools=lambda: [s["name"] for s in skills.list_skills()],
    )


def _run_context_build(body: dict) -> dict | tuple[dict, int]:
    query = (body.get("query") or "").strip()
    if not query:
        return {"error": "manca la domanda"}, 400
    scopes_in = body.get("memoryScopes") or []
    try:
        memory_scopes = [(str(item[0]), str(item[1])) for item in scopes_in]
    except (TypeError, IndexError):
        return {
            "error": "memoryScopes deve essere una lista di coppie [livello, ambito]"
        }, 400
    constraints = [str(item) for item in (body.get("constraints") or [])]
    try:
        token_budget_max = int(body.get("tokenBudgetMax") or 4000)
        k_files = int(body.get("kFiles") or 5)
        k_memories = int(body.get("kMemories") or 10)
    except (TypeError, ValueError):
        return {"error": "tokenBudgetMax/kFiles/kMemories devono essere interi"}, 400
    return context_builder.build_context(
        query,
        _context_sources(),
        memory_scopes=memory_scopes,
        constraints=constraints,
        token_budget_max=token_budget_max,
        k_files=k_files,
        k_memories=k_memories,
    )


@route("POST", "/api/context/build")
def _context_build(_match, body, _query):
    """Costruisce e salva un context build: codice + conoscenza + skill + memoria."""
    result = _run_context_build(body)
    if isinstance(result, tuple):
        return result
    saved = context_builder.save_run(body.get("query") or "", result)
    return {"run": saved}


@route("POST", "/api/context/preview")
def _context_preview(_match, body, _query):
    """Lo stesso calcolo di `/api/context/build`, senza salvare nessun run."""
    result = _run_context_build(body)
    if isinstance(result, tuple):
        return result
    return {"run": result}


@route("GET", "/api/context/runs/([a-f0-9]+)")
def _context_run(match, _body, _query):
    """Un context build salvato in precedenza, per id."""
    run = context_builder.get_run(match.group(1))
    if run is None:
        return {"error": "run sconosciuto"}, 404
    return {"run": run}


@route("GET", "/api/channels/status")
def _channels_status(_match, _body, _query):
    return {
        "telegram": {
            "configured": TELEGRAM.configured(),
            "running": TELEGRAM.running(),
            "agent": TELEGRAM.target_agent(),
        }
    }


# I suggerimenti di "capacita'" per il multi-select della pagina: i tag piu'
# comuni, ma non una lista chiusa — l'operatore puo' sempre scriverne uno suo.
CAPABILITY_SUGGESTIONS = [
    "analisi",
    "python",
    "scrittura",
    "ricerca",
    "web",
    "sicurezza",
    "test",
    "revisione",
    "traduzione",
    "dati",
    "shell",
    "browser",
]

# I parametri avanzati per tipo di agente, con il modo giusto di mostrarli.
# La pagina li disegna come una sezione «avanzate» collassata: chi non li tocca
# non li vede, chi li vuole li ha tutti, senza scrivere un solo codice.
AGENT_PARAMS = {
    "api": [
        {
            "key": "temperature",
            "label": "Temperatura",
            "type": "number",
            "placeholder": "lasciata al servizio",
            "help": "0 = risposte prevedibili, oltre 1 = piu' inventive.",
        },
        {
            "key": "maxTokens",
            "label": "Token in uscita",
            "type": "number",
            "placeholder": "lasciati al servizio",
            "help": "Tetto alla lunghezza della risposta.",
        },
        {
            "key": "contextBudget",
            "label": "Budget di contesto",
            "type": "number",
            "placeholder": "24000",
            "help": "Quanto passato arriva a ogni turno, in token.",
        },
        {
            "key": "cache",
            "label": "Cache del prompt",
            "type": "select",
            "options": [
                {"value": "", "label": "si', se conviene"},
                {"value": "no", "label": "no"},
            ],
            "help": "«no» per non chiedere mai la cache del prompt.",
        },
    ],
    "terminal": [
        {
            "key": "timeoutSeconds",
            "label": "Timeout (secondi)",
            "type": "number",
            "placeholder": "600",
            "help": "Dopo quanto un comando che non finisce viene ucciso.",
        },
    ],
    "browser": [],
}


@route("GET", "/api/options")
def _options(_match, _body, _query):
    """Tutto cio' che la pagina mostra nei menu a tendina, in un colpo solo."""
    return {
        "providers": providers.provider_options(),
        "capabilitySuggestions": list(CAPABILITY_SUGGESTIONS),
        "agentParams": AGENT_PARAMS,
        "recipes": recipes.all_recipes(),
        "mcpCatalog": catalog.all_entries(),
        "tts": tts.available(),
        "stt": stt.available(),
        "greeting": greeting.greeting(STORE),
        "dashboard": dashboard.dashboard_options(),
    }


@route("POST", "/api/greeting")
def _set_greeting(_match, body, _query):
    """Imposta il saluto dell'assistente; solo il proprietario."""
    if not is_admin():
        return {"error": "solo il proprietario cambia il saluto"}, 403
    return {"greeting": greeting.set_greeting(STORE, body.get("text") or "")}


@route("GET", "/api/model/state")
def _model_state(_match, _body, _query):
    """Lo stato del Model Self-Management: slot, artefatti, job, dataset."""
    return model_service.state()


@route("POST", "/api/model/candidate")
def _model_candidate(_match, body, _query):
    """Registra un artefatto e lo mette nello slot Candidate."""
    if not is_admin():
        return {"error": "solo il proprietario crea un candidato"}, 403
    artifact = model_service.create_candidate(
        body.get("id") or "",
        body.get("hash") or "",
        body.get("kind") or "lora",
        body.get("baseId") or "",
    )
    return {"artifact": artifact}


@route("POST", "/api/model/promote")
def _model_promote(_match, body, _query):
    """Promuove Candidate a Stable; solo il proprietario, con hash vincolato."""
    if not is_admin():
        return {"error": "solo il proprietario promuove il modello"}, 403
    try:
        return {"slots": model_service.promote(body.get("hash") or "")}
    except ContractValidationError as exc:
        return {"error": str(exc)}, 400


@route("POST", "/api/model/rollback")
def _model_rollback(_match, _body, _query):
    """Ripristina Recovery su Stable; solo il proprietario."""
    if not is_admin():
        return {"error": "solo il proprietario ripristina il modello"}, 403
    try:
        return {"slots": model_service.rollback()}
    except ContractValidationError as exc:
        return {"error": str(exc)}, 400


@route("GET", "/api/model-lab/state")
def _model_lab_state(_match, _body, _query):
    return MODEL_LAB.state()


@route("POST", "/api/model-lab/compute-plan")
def _model_lab_compute_plan(_match, body, _query):
    """Pianifica local/remote senza avviare il workload."""
    if not is_admin():
        return {"error": "solo il proprietario pianifica il compute"}, 403
    body = body if isinstance(body, dict) else {}
    try:
        return MODEL_LAB.plan_compute(
            str(body.get("recipeId") or "").strip(),
            local_vram_gb=float(body.get("localVramGb", 0)),
            local_ram_gb=float(body.get("localRamGb", 0)),
        )
    except (ContractValidationError, ValueError) as exc:
        return {"error": str(exc)}, 400


@route("POST", "/api/model-lab/release-candidate")
def _model_lab_release_candidate(_match, body, _query):
    """Release finale: review + evidenze + approvazione proprietario."""
    if not is_admin():
        return {"error": "solo il proprietario rilascia un candidato"}, 403
    body = body if isinstance(body, dict) else {}
    artifact_id = str(body.get("artifactId") or "").strip()
    if not artifact_id:
        return {"error": "artifactId obbligatorio"}, 400
    try:
        return {
            "slots": MODEL_LAB.release_candidate(
                artifact_id,
                review_approved=bool(body.get("reviewApproved", False)),
                evidence=tuple(
                    str(x) for x in body.get("evidence", ()) if str(x).strip()
                ),
                owner_approved=bool(body.get("ownerApproved", False)),
            )
        }
    except ContractValidationError as exc:
        return {"error": str(exc)}, 400


@route("POST", "/api/model-lab/recipe")
def _model_lab_recipe(_match, body, _query):
    """Salva una ricetta di addestramento; solo il proprietario."""
    if not is_admin():
        return {"error": "solo il proprietario salva una ricetta"}, 403
    try:
        recipe = TrainingRecipe.from_dict(body if isinstance(body, dict) else {})
        return {"recipe": MODEL_LAB.save_recipe(recipe)}
    except ContractValidationError as exc:
        return {"error": str(exc)}, 400


@route("POST", "/api/model-lab/dataset")
def _model_lab_dataset(_match, body, _query):
    """Approva o revoca un dataset per il Model Lab; solo il proprietario."""
    if not is_admin():
        return {"error": "solo il proprietario governa i dataset"}, 403
    dataset_id = str((body or {}).get("id") or "").strip()
    if not dataset_id:
        return {"error": "id dataset mancante"}, 400
    approved = bool((body or {}).get("approved", True))
    revoked = bool((body or {}).get("revoked", False))
    return {
        "dataset": MODEL_LAB.register_dataset(
            dataset_id, approved=approved, revoked=revoked
        )
    }


@route("POST", "/api/model-lab/run")
def _model_lab_run(_match, body, _query):
    """Avvia un esperimento; l'addestramento reale richiede conferma esplicita.

    `executor=local_gpu` avvia il processo figlio in un thread separato: la
    richiesta ritorna subito e l'avanzamento si legge da `GET
    /api/model-lab/state` (regola 00.6: percorso frontend con conferma e
    barra di avanzamento).
    """
    if not is_admin():
        return {"error": "solo il proprietario avvia un esperimento"}, 403
    body = body if isinstance(body, dict) else {}
    recipe_id = str(body.get("recipeId") or "").strip()
    experiment_id = str(body.get("experimentId") or "").strip()
    idempotency_key = str(body.get("idempotencyKey") or experiment_id).strip()
    if not recipe_id or not experiment_id:
        return {"error": "recipeId ed experimentId sono obbligatori"}, 400
    recipe = MODEL_LAB.recipes.get(recipe_id)
    if recipe is not None and recipe.executor == "local_gpu" and not _confirmed(body):
        return {"error": "l'addestramento reale su GPU richiede confirm=true"}, 400
    try:
        seed = int(body.get("seed") or 0)
        if recipe is not None and recipe.executor == "local_gpu":
            _audit_control("model-lab/run", "avviato", experiment_id)
            thread = threading.Thread(
                target=MODEL_LAB.run,
                args=(recipe_id, experiment_id, idempotency_key, seed),
                daemon=True,
            )
            thread.start()
            return {"started": True, "experimentId": experiment_id}
        return {
            "experiment": MODEL_LAB.run(recipe_id, experiment_id, idempotency_key, seed)
        }
    except ContractValidationError as exc:
        return {"error": str(exc)}, 400


@route("POST", "/api/model-lab/export-ollama")
def _model_lab_export_ollama(_match, body, _query):
    """Fonde l'adapter di un esperimento nel base e lo esporta come modello Ollama reale."""
    if not is_admin():
        return {"error": "solo il proprietario esporta in Ollama"}, 403
    body = body if isinstance(body, dict) else {}
    experiment_id = str(body.get("experimentId") or "").strip()
    ollama_name = str(body.get("ollamaName") or "").strip()
    if not experiment_id or not ollama_name:
        return {"error": "experimentId e ollamaName sono obbligatori"}, 400
    try:
        _audit_control("model-lab/export-ollama", "avviato", ollama_name)
        result = MODEL_LAB.export_to_ollama(
            experiment_id,
            ollama_name,
            base_model_id=str(body.get("baseModelId") or "").strip(),
            template=str(body.get("template") or ""),
        )
        _audit_control("model-lab/export-ollama", "ok", ollama_name)
        return result
    except ContractValidationError as exc:
        _audit_control("model-lab/export-ollama", "errore", str(exc))
        return {"error": str(exc)}, 400


@route("POST", "/api/model-lab/export-base-ollama")
def _model_lab_export_base_ollama(_match, body, _query):
    """Esporta solo il modello base come modello Ollama, per il confronto alla pari."""
    if not is_admin():
        return {"error": "solo il proprietario esporta in Ollama"}, 403
    body = body if isinstance(body, dict) else {}
    base_model_id = str(body.get("baseModelId") or "").strip()
    ollama_name = str(body.get("ollamaName") or "").strip()
    if not base_model_id or not ollama_name:
        return {"error": "baseModelId e ollamaName sono obbligatori"}, 400
    try:
        _audit_control("model-lab/export-base-ollama", "avviato", ollama_name)
        result = MODEL_LAB.export_base_to_ollama(
            base_model_id, ollama_name, template=str(body.get("template") or "")
        )
        _audit_control("model-lab/export-base-ollama", "ok", ollama_name)
        return result
    except ContractValidationError as exc:
        _audit_control("model-lab/export-base-ollama", "errore", str(exc))
        return {"error": str(exc)}, 400


@route("POST", "/api/model-lab/evaluate")
def _model_lab_evaluate(_match, body, _query):
    """Valuta base e candidato sui 20 golden RYZHUK; soglia: la media del candidato deve superare quella del base."""
    if not is_admin():
        return {"error": "solo il proprietario valuta un candidato"}, 403
    body = body if isinstance(body, dict) else {}
    base_model = str(body.get("baseModel") or "").strip()
    candidate_model = str(body.get("candidateModel") or "").strip()
    candidate_id = str(body.get("candidateId") or candidate_model).strip()
    if not base_model or not candidate_model:
        return {"error": "baseModel e candidateModel sono obbligatori"}, 400
    try:
        _audit_control("model-lab/evaluate", "avviato", candidate_model)
        report = MODEL_LAB.evaluate_candidate(candidate_id, base_model, candidate_model)
        _audit_control("model-lab/evaluate", report.get("status", ""), candidate_model)
        return report
    except ContractValidationError as exc:
        _audit_control("model-lab/evaluate", "errore", str(exc))
        return {"error": str(exc)}, 400


@route("GET", "/api/remote-agency/state")
def _remote_agency_state(_match, _body, _query):
    """Stato redatto: non include valori, cookie o identificatori di credenziale."""
    return REMOTE_AGENCY.state()


# ----------------------------------------------- Project Intelligence (P7)


@route("GET", "/api/project-intelligence/state")
def _project_intelligence_state(_match, _body, _query):
    return PROJECT_INTELLIGENCE.state()


@route("POST", "/api/project-intelligence/connect")
def _project_intelligence_connect(_match, body, _query):
    if not is_admin():
        return {"error": "solo il proprietario collega un progetto"}, 403
    try:
        project = PROJECT_INTELLIGENCE.connect(
            str(body.get("projectId") or "").strip(),
            str(body.get("root") or "").strip(),
            bool(body.get("readOnly", True)),
            str(body.get("branch") or "main").strip(),
        )
        _audit_control("project-intelligence/connect", "ok", project["id"])
        return {"project": project}
    except (ProjectIntelligenceError, OSError) as exc:
        return {"error": str(exc)}, 400


@route("POST", "/api/project-intelligence/scan")
def _project_intelligence_scan(_match, body, _query):
    try:
        result = PROJECT_INTELLIGENCE.scan(str(body.get("projectId") or ""))
        _audit_control("project-intelligence/scan", "ok", result["project"])
        return result
    except ProjectIntelligenceError as exc:
        return {"error": str(exc)}, 400


@route("POST", "/api/project-intelligence/context")
def _project_intelligence_context(_match, body, _query):
    try:
        return PROJECT_INTELLIGENCE.compile_context(
            str(body.get("projectId") or ""),
            int(body.get("budgetTokens") or 1200),
            str(body.get("branch") or "main"),
        )
    except (ProjectIntelligenceError, TypeError, ValueError) as exc:
        return {"error": str(exc)}, 400


@route("GET", "/api/cognitive/state")
def _cognitive_state(_match, _body, _query):
    """Lo stato del Cognitive Operating Environment: modalità, layout, salute, inbox."""
    return cognitive_service.state()


@route("POST", "/api/cognitive/command")
def _cognitive_command(_match, body, _query):
    """Esegue un comando tipizzato (Ctrl+K / voce) passando dal broker."""
    return cognitive_service.run_command(body.get("text") or "")


@route("POST", "/api/cognitive/layout")
def _cognitive_layout(_match, body, _query):
    """Imposta e normalizza il profilo layout."""
    return {"layout": cognitive_service.set_layout(body or {})}


@route("POST", "/api/cognitive/inbox/([a-zA-Z0-9_-]+)/(approve|deny|postpone)")
def _cognitive_inbox_act(match, body, _query):
    """Agisce su una voce dell'Owner Inbox (binding hash per l'approvazione)."""
    try:
        return {
            "item": cognitive_service.inbox_act(
                match.group(1), match.group(2), body.get("hash") or ""
            )
        }
    except ContractValidationError as exc:
        return {"error": str(exc)}, 400


@route("GET", "/api/data/state")
def _data_state(_match, _body, _query):
    """Lo stato del Data & Learning Center: vault, lineage, feedback."""
    return data_center.state()


@route("POST", "/api/data/capture")
def _data_capture(_match, body, _query):
    """Acquisisce un evento nel vault (idempotente, tamper-evident)."""
    return data_center.capture(body or {})


@route("POST", "/api/data/feedback")
def _data_feedback(_match, body, _query):
    """Registra un feedback rapido del proprietario."""
    return data_center.add_feedback(
        body.get("id") or "",
        body.get("label") or "",
        body.get("target") or "",
        body.get("preferred") or "",
    )


@route("POST", "/api/data/revoke")
def _data_revoke(_match, body, _query):
    """Revoca una sorgente dal training."""
    return data_center.revoke(body.get("source") or "")


@route("POST", "/api/data/score")
def _data_score(_match, body, _query):
    """Calcola il punteggio qualità di un record."""
    return data_center.score(body.get("factors") or {})


@route("POST", "/api/data/recommend")
def _data_recommend(_match, body, _query):
    """Raccomanda l'intervento minimo efficace."""
    return data_center.recommend(body.get("problem") or "", body.get("fixes") or [])


@route("POST", "/api/tts")
def _tts(_match, body, _query):
    """Legge un testo ad alta voce, con la voce di sistema."""
    return tts.speak(body.get("text") or "")


@route("GET", "/api/catalog")
def _catalog(_match, _body, _query):
    """Il catalogo curato di server MCP, pronto da aggiungere con un clic."""
    return {"entries": catalog.all_entries()}


@route("GET", "/api/code/search")
def _code_search(_match, _body, query):
    text = (query.get("q") or [""])[0]
    mode = (query.get("mode") or ["ibrida"])[0]
    try:
        k = min(int((query.get("k") or ["5"])[0]), 20)
    except (TypeError, ValueError):
        k = 5
    return {"results": HUB.code_index.search(text, k, mode)}


@route("GET", "/api/code/symbols")
def _code_symbols(_match, _body, query):
    prefix = (query.get("q") or [""])[0]
    return {"symbols": HUB.code_index.symbols(prefix)}


@route("GET", "/api/code/definitions")
def _code_definitions(_match, _body, query):
    name = (query.get("q") or [""])[0]
    return {"definitions": HUB.code_index.definitions(name)}


@route("POST", "/api/code-memory/reindex")
def _code_memory_reindex(_match, _body, _query):
    """Rilegge `docs/code-memory/pieces/` del sito e rigenera l'indice."""
    root = STORE.code_memory_root()
    if root is None:
        return {"error": "radice Code Memory non configurata"}, 400
    return STORE.code_memory.reindex(root)


@route("GET", "/api/code-memory/pieces")
def _code_memory_pieces(_match, _body, query):
    filters = {
        key: (query.get(key) or [""])[0]
        for key in (
            "type",
            "status",
            "language",
            "framework",
            "runtime",
            "project_scope",
        )
        if (query.get(key) or [""])[0]
    }
    text = (query.get("q") or [""])[0]
    return {"candidates": STORE.code_memory.search(filters, text)}


@route("GET", "/api/code-memory/pieces/([^/]+)")
def _code_memory_piece_item(match, _body, _query):
    piece = STORE.code_memory.find_exact_piece(match.group(1))
    if piece is None:
        return {"error": "pezzo sconosciuto"}, 404
    return piece


@route("GET", "/api/code-memory/feature-packs")
def _code_memory_feature_packs(_match, _body, query):
    use_case = (query.get("use_case") or [""])[0]
    stack = (query.get("stack") or [""])[0]
    status = (query.get("status") or [""])[0]
    return {"candidates": STORE.code_memory.find_feature_pack(use_case, stack, status)}


@route("GET", "/api/code-memory/components")
def _code_memory_components(_match, _body, query):
    domain = (query.get("domain") or [""])[0]
    framework = (query.get("framework") or [""])[0]
    raw = (query.get("client_export_allowed") or [""])[0]
    allowed = {"true": True, "false": False}.get(raw)
    return {"candidates": STORE.code_memory.find_component(domain, framework, allowed)}


@route("GET", "/api/code-memory/test-templates")
def _code_memory_test_templates(_match, _body, query):
    language = (query.get("language") or [""])[0]
    framework = (query.get("framework") or [""])[0]
    feature_type = (query.get("feature_type") or [""])[0]
    return {
        "candidates": STORE.code_memory.find_test_template(
            language, framework, feature_type
        )
    }


@route("GET", "/api/code-memory/adapters")
def _code_memory_adapters(_match, _body, query):
    provider = (query.get("provider") or [""])[0]
    runtime = (query.get("runtime") or [""])[0]
    status = (query.get("status") or [""])[0]
    return {"candidates": STORE.code_memory.find_adapter(provider, runtime, status)}


@route("GET", "/api/code-memory/error-fixes")
def _code_memory_error_fixes(_match, _body, query):
    error_signature = (query.get("error_signature") or [""])[0]
    stack = (query.get("stack") or [""])[0]
    return {"candidates": STORE.code_memory.find_error_fix(error_signature, stack)}


@route("GET", "/api/code-memory/customer-safe")
def _code_memory_customer_safe(_match, _body, query):
    use_case = (query.get("use_case") or [""])[0]
    stack = (query.get("stack") or [""])[0]
    return {"candidates": STORE.code_memory.find_customer_safe_assets(use_case, stack)}


@route("POST", "/api/code-memory/pieces/([^/]+)/transition")
def _code_memory_transition(match, body, _query):
    """Ciclo di vita del pezzo: `approved` la propone per l'integrazione
    stabile (RFC-006 SS3), quindi solo il proprietario puo' deciderlo."""
    new_status = str(body.get("status") or "")
    if new_status == "approved" and not is_admin():
        return {"error": "solo il proprietario promuove un pezzo ad approved"}, 403
    try:
        piece = STORE.code_memory.transition(match.group(1), new_status)
    except (ValueError, ContractValidationError) as error:
        return {"error": str(error)}, 400
    return piece


@route("POST", "/api/code-memory/pieces/([^/]+)/usage")
def _code_memory_usage(match, body, _query):
    payload = {**body, "pieceId": match.group(1)}
    try:
        usage = CodePieceUsage.from_dict(payload)
        piece = STORE.code_memory.record_usage(usage)
    except (ValueError, ContractValidationError) as error:
        return {"error": str(error)}, 400
    return piece


def _failure_catalog_or_error():
    """Come `_code_memory_reindex`: nessuna radice indovinata (T-009b), qui
    nessun file di catalogo indovinato (T-018c2)."""
    catalog = STORE.failure_memory_catalog()
    if catalog is None:
        return None, ({"error": "catalogo Failure Memory non configurato"}, 400)
    return catalog, None


def _failure_write_allowed(body: dict) -> tuple[dict, int] | None:
    """Requisito 3: «solo proprietario o agente con capacita' adeguata».
    Proprietario sempre; un agente deve avere `memoria_scrittura` acceso
    (la stessa capacita' che regola gia' la scrittura della propria memoria
    in `hub.py`, requisito coerente: una voce di Failure Memory e' anch'essa
    memoria che l'agente si scrive da solo)."""
    if is_admin():
        return None
    agent_id = str(body.get("agentId") or body.get("agent_id") or "")
    agent = STORE.agent(agent_id) if agent_id else None
    if agent and permissions.state(STORE, agent, "memoria_scrittura") == permissions.ON:
        return None
    return {
        "error": "solo il proprietario o un agente con «memoria_scrittura» accesa"
        " puo' scrivere in Failure Memory",
    }, 403


@route("GET", "/api/failures")
def _failures_list(_match, _body, query):
    catalog, error = _failure_catalog_or_error()
    if error:
        return error
    status = (query.get("status") or [""])[0]
    q = (query.get("q") or [""])[0]
    return {"entries": [e.to_dict() for e in catalog.search(status=status, q=q)]}


@route("GET", "/api/failures/([A-Za-z0-9_-]+)")
def _failures_item(match, _body, _query):
    catalog, error = _failure_catalog_or_error()
    if error:
        return error
    entry = catalog.get(match.group(1))
    if entry is None:
        return {"error": "voce sconosciuta"}, 404
    return entry.to_dict()


@route("POST", "/api/failures")
def _failures_create(_match, body, _query):
    catalog, error = _failure_catalog_or_error()
    if error:
        return error
    denied = _failure_write_allowed(body)
    if denied:
        return denied
    try:
        entry = catalog.add(
            symptoms=str(body.get("symptoms") or ""),
            root_cause=str(body.get("rootCause") or body.get("root_cause") or ""),
            solution=str(body.get("solution") or ""),
            prevention=str(body.get("prevention") or ""),
            files=list(body.get("files") or []),
            tests=list(body.get("tests") or []),
            related_memories=list(
                body.get("relatedMemories") or body.get("related_memories") or []
            ),
        )
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    return entry.to_dict()


@route("POST", "/api/failures/([A-Za-z0-9_-]+)/occurrence")
def _failures_occurrence(match, body, _query):
    catalog, error = _failure_catalog_or_error()
    if error:
        return error
    denied = _failure_write_allowed(body)
    if denied:
        return denied
    try:
        entry = catalog.record_occurrence(match.group(1))
    except ValueError as error:
        return {"error": str(error)}, 404
    return entry.to_dict()


@route("PATCH", "/api/failures/([A-Za-z0-9_-]+)")
def _failures_update(match, body, _query):
    catalog, error = _failure_catalog_or_error()
    if error:
        return error
    denied = _failure_write_allowed(body)
    if denied:
        return denied
    patch = {k: v for k, v in body.items() if k not in ("agentId", "agent_id")}
    try:
        entry = catalog.update(match.group(1), patch)
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    except ValueError as error:
        return {"error": str(error)}, 404
    return entry.to_dict()


@route("POST", "/api/failures/lookup-before-fix")
def _failures_lookup_before_fix(_match, body, _query):
    """Requisito 4: quello che una proposta di correzione deve chiamare
    prima di proporsi (vedi `failure_memory.lookup_before_fix` e la nota nel
    modulo su dove agganciarla)."""
    catalog, error = _failure_catalog_or_error()
    if error:
        return error
    symptom_text = str(body.get("symptomText") or body.get("symptom_text") or "")
    files = list(body.get("files") or [])
    return _lookup_before_fix(
        catalog, symptom_text, files, code_memory=STORE.code_memory
    )


@route("GET", "/api/mentions")
def _mentions(_match, _body, query):
    text = (query.get("q") or [""])[0]
    return mentions.candidates(text, project_root(), HUB.code_index)


@route("POST", "/api/complete")
def _complete(_match, body, _query):
    text = body.get("text") or ""
    try:
        cursor = int(body.get("cursor") or 0)
    except (TypeError, ValueError):
        cursor = 0
    return {"suggestions": completion.complete(STORE, project_root(), text, cursor)}


@route("GET", "/api/skills")
def _list_skills(_match, _body, _query):
    return {"skills": skills.list_skills()}


@route("POST", "/api/skills")
def _add_skill(_match, body, _query):
    try:
        saved = skills.save_skill(
            body.get("name") or "",
            body.get("description") or "",
            body.get("body") or "",
        )
    except ValueError as error:
        return {"error": str(error)}, 400
    return {"skill": saved}


@route("DELETE", "/api/skills/([^/]+)")
def _delete_skill(match, _body, _query):
    return {"deleted": skills.delete_skill(match.group(1))}


# ------------------------------------------------------------- linguaggio


@route("GET", "/api/lsp/status")
def _lsp_status(_match, _body, _query):
    return {"available": lsp.installed()}


def _lsp_doc(body: dict) -> tuple[Path, str]:
    root = project_root()
    path = body.get("path") or ""
    project_files.inside(root, path)  # solo per controllare il perimetro
    return root, path


@route("POST", "/api/lsp/open")
def _lsp_open(_match, body, _query):
    try:
        root, path = _lsp_doc(body)
    except project_files.FileError as error:
        return {"error": str(error)}, 400
    diagnostics = LSP.open(root, path, body.get("text") or "")
    if not LSP.available:
        return {"available": False, "error": LSP.error, "diagnostics": []}
    return {"available": True, "diagnostics": diagnostics}


@route("POST", "/api/lsp/change")
def _lsp_change(_match, body, _query):
    try:
        root, path = _lsp_doc(body)
    except project_files.FileError as error:
        return {"error": str(error)}, 400
    diagnostics = LSP.change(root, path, body.get("text") or "")
    if not LSP.available:
        return {"available": False, "error": LSP.error, "diagnostics": []}
    return {"available": True, "diagnostics": diagnostics}


@route("POST", "/api/lsp/hover")
def _lsp_hover(_match, body, _query):
    try:
        root, path = _lsp_doc(body)
    except project_files.FileError as error:
        return {"error": str(error)}, 400
    hover = LSP.hover(
        root, path, int(body.get("line") or 0), int(body.get("column") or 0)
    )
    if not LSP.available:
        return {"available": False, "error": LSP.error, "hover": None}
    return {"available": True, "hover": hover}


@route("POST", "/api/lsp/definition")
def _lsp_definition(_match, body, _query):
    try:
        root, path = _lsp_doc(body)
    except project_files.FileError as error:
        return {"error": str(error)}, 400
    definition = LSP.definition(
        root, path, int(body.get("line") or 0), int(body.get("column") or 0)
    )
    if not LSP.available:
        return {"available": False, "error": LSP.error, "definition": None}
    return {"available": True, "definition": definition}


# ------------------------------------------------------------- handler


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "RyzhukOS"

    def log_message(self, *_args) -> None:
        pass

    # -- verbs

    def do_GET(self) -> None:  # noqa: N802
        path, query = self._split()
        if path in ("/", "/index.html"):
            self._page()
            return
        if path == "/events":
            if not self._local_host_header():
                self._json({"error": "host non consentito"}, 403)
                return
            if (query.get("token") or [""])[0] != TOKEN:
                self._json({"error": "token mancante o errato"}, 403)
                return
            self._events()
            return
        if (
            path == "/terminal"
            and self.headers.get("Upgrade", "").lower() == "websocket"
        ):
            if not self._local_host_header():
                self._json({"error": "host non consentito"}, 403)
                return
            if (query.get("token") or [""])[0] != TOKEN:
                self._json({"error": "token mancante o errato"}, 403)
                return
            self._terminal_ws(query)
            return
        if path == "/api/assistant/v1/events":
            # EventSource non puo' mandare intestazioni: stesso schema di
            # /events, token nella query (T-014). Il body di errore resta
            # comunque JSON, mai testo, cosi' il pannello lo distingue.
            if not self._local_host_header():
                self._json({"error": "host non consentito"}, 403)
                return
            if (query.get("token") or [""])[0] != TOKEN:
                self._json({"error": "token mancante o errato"}, 403)
                return
            self._assistant_events()
            return
        if path == "/api/assistant/v1/graph/events":
            # T-015/AS-3 (Neural Core): stesso schema esatto di
            # /api/assistant/v1/events qui sopra - senza questo caso apposito
            # la rotta generica @route("GET", "/api/assistant/v1/(.+)") la
            # inoltrerebbe con `assistant_proxy.forward` (bufferizzato, non in
            # streaming), che per un flusso SSE infinito (heartbeat compreso)
            # non ritornerebbe MAI: il tab Neural Core resterebbe in
            # caricamento per sempre.
            if not self._local_host_header():
                self._json({"error": "host non consentito"}, 403)
                return
            if (query.get("token") or [""])[0] != TOKEN:
                self._json({"error": "token mancante o errato"}, 403)
                return
            self._assistant_graph_events()
            return
        if path == assistant_adapter.ASSISTANT_ADAPTER_PREFIX + "events":
            # A differenza delle 2 SSE sopra, qui il chiamante e' un
            # servizio (l'Assistant .NET), non un browser: puo' mandare
            # intestazioni, quindi l'autenticazione resta quella di tutte le
            # altre rotte dell'adattatore (token peer, Bearer), mai un token
            # in query (T-017).
            if not self._local_request_ok():
                self._json({"error": "host non consentito"}, 403)
                return
            if not assistant_adapter.verify_bearer(
                self.headers.get("Authorization") or ""
            ):
                self._json({"error": "token peer mancante o errato"}, 401)
                return
            self._assistant_adapter_events()
            return
        if path.startswith("/vendor/"):
            self._static(path)
            return
        self._dispatch("GET", path, query, {})

    def do_POST(self) -> None:  # noqa: N802
        path, query = self._split()
        self._dispatch("POST", path, query, self._body())

    def do_PATCH(self) -> None:  # noqa: N802
        path, query = self._split()
        self._dispatch("PATCH", path, query, self._body())

    def do_PUT(self) -> None:  # noqa: N802
        path, query = self._split()
        self._dispatch("PUT", path, query, self._body())

    def do_DELETE(self) -> None:  # noqa: N802
        path, query = self._split()
        self._dispatch("DELETE", path, query, {})

    # -- plumbing

    def _split(self):
        parsed = urllib.parse.urlparse(self.path)
        return parsed.path, urllib.parse.parse_qs(parsed.query)

    def _body(self) -> dict:
        try:
            if (
                self.headers.get("Transfer-Encoding") or ""
            ).strip().lower() == "chunked":
                raw = self._read_chunked_body()
            else:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))
        except (ValueError, json.JSONDecodeError):
            return {}

    def _read_chunked_body(self) -> bytes:
        """Decodifica un corpo `Transfer-Encoding: chunked` (RFC 9112 §7.1).

        Trovato con la prova end-to-end reale T-015/AS-3 (parte D, contro il
        vero binario .NET, non un client di prova): `HttpClient`/`JsonContent`
        non calcola `Content-Length` in anticipo per un payload serializzato al
        volo, quindi manda sempre un corpo chunked - `_body()` (solo
        `Content-Length`) tornava `{}` per ogni richiesta cosi', corpo valido
        compreso, e non solo per l'endpoint di audit dell'Assistant: qualunque
        client HTTP/1.1 conforme che preferisca chunked avrebbe lo stesso
        problema silenzioso su qualunque rotta POST/PATCH/PUT."""
        chunks: list[bytes] = []
        while True:
            size_line = self.rfile.readline().strip()
            if not size_line:
                break
            size = int(size_line.split(b";", 1)[0], 16)
            if size == 0:
                self.rfile.readline()  # CRLF finale dopo il chunk di terminazione
                break
            chunks.append(self.rfile.read(size))
            self.rfile.readline()  # CRLF dopo ogni chunk
        return b"".join(chunks)

    def _local_host_header(self) -> bool:
        """Is the Host header one of this machine's own names?

        Binding to 127.0.0.1 is not enough on its own: a page on the internet
        can point its own domain at 127.0.0.1 (DNS rebinding) and then talk to
        this server as if it were same-origin. The browser sends that domain in
        Host, so refusing any Host that is not loopback closes the door - and
        it has to close it for the page too, because the page carries the token.
        """
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return False
        if host.startswith("["):  # [::1]:8801
            name = host[1:].split("]", 1)[0]
        else:
            name = host.split(":", 1)[0]
        return name in ("localhost", "127.0.0.1", "::1")

    def _local_request_ok(self) -> bool:
        """La richiesta arriva davvero da questa macchina, non da un sito estraneo."""
        if not self._local_host_header():
            return False
        origin = self.headers.get("Origin")
        return not origin or (
            origin.startswith("http://127.0.0.1")
            or origin.startswith("http://localhost")
        )

    def _authenticated(self) -> dict | None:
        """Chi sta parlando: l'amministratore via token, o un utente via sessione."""
        if not self._local_request_ok():
            return None
        token = self.headers.get("X-Hub-Token") or ""
        if not token:
            bearer = self.headers.get("Authorization") or ""
            token = bearer.replace("Bearer ", "").strip()
        if token == TOKEN:
            admin = STORE.user_by_username(ADMIN_USERNAME)
            if admin:
                return {
                    "id": admin["id"],
                    "username": admin["username"],
                    "role": admin["role"],
                }
            return {"id": ADMIN_USERNAME, "username": ADMIN_USERNAME, "role": "admin"}
        with SESSIONS_LOCK:
            user_id = SESSIONS.get(token)
        if user_id:
            return STORE.user(user_id)
        key = STORE.api_key_by_token_hash(auth.hash_token(token))
        if key:
            user = STORE.user(key["user_id"])
            if user is None:
                # Il token statico dell'amministratore usa un id fittizio quando
                # la riga utente non e' ancora stata creata: ricostruiscilo.
                user = {
                    "id": key["user_id"],
                    "username": key["user_id"],
                    "role": "admin" if key["user_id"] == ADMIN_USERNAME else "operator",
                }
            try:
                scopes = json.loads(key.get("scopes") or '["all"]')
            except json.JSONDecodeError:
                scopes = ["all"]
            if not isinstance(scopes, list):
                scopes = ["all"]
            STORE.touch_api_key(key["id"])
            return {**user, "scopes": scopes, "apiKeyId": key["id"]}
        return None

    def _dispatch(self, method: str, path: str, query: dict, body: dict) -> None:
        # L'adattatore Ryzhuk Assistant (T-017) e' un'API da servizio a
        # servizio: il chiamante e' il processo .NET separato, non un
        # browser con una sessione. Autenticazione a parte (token peer,
        # confronto a tempo costante), mai il token/sessione del pannello.
        if path.startswith(assistant_adapter.ASSISTANT_ADAPTER_PREFIX):
            if not self._local_request_ok():
                self._json({"error": "host non consentito"}, 403)
                return
            if not assistant_adapter.verify_bearer(
                self.headers.get("Authorization") or ""
            ):
                self._json({"error": "token peer mancante o errato"}, 401)
                return
            _ctx.user = None
            _ctx.headers = self.headers
        # Il login e' l'unica rotta senza token: e' la porta d'ingresso con
        # nome utente e password. Resta comunque legata a questa macchina.
        elif (method == "POST" and path == "/api/login") or path.startswith(
            "/api/sso/"
        ):
            if not self._local_request_ok():
                self._json({"error": "host non consentito"}, 403)
                return
            _ctx.user = None
        else:
            user = self._authenticated()
            if user is None:
                self._json(
                    {
                        "error": "token mancante o errato: usa l'intestazione"
                        " X-Hub-Token, la trovi in data/token.txt"
                    },
                    403,
                )
                return
            _ctx.user = user
            scopes = user.get("scopes") or ["all"]
            if "all" not in scopes and method not in ("GET", "HEAD"):
                self._json({"error": "questa chiave e' di sola lettura"}, 403)
                return
        try:
            for verb, pattern, function in ROUTES:
                if verb != method:
                    continue
                match = pattern.match(path)
                if not match:
                    continue
                try:
                    result = function(match, body, query)
                except Exception as error:  # noqa: BLE001 - answered, not crashed
                    # Traccia su stderr: senza, un 500 si diagnostica solo a tentativi
                    # (collaudo reale del 28/09).
                    import traceback  # noqa: PLC0415 - solo sul percorso d'errore

                    sys.stderr.write(f"errore 500 su {method} {path}:\n")
                    traceback.print_exc()
                    self._json({"error": f"{type(error).__name__}: {error}"}, 500)
                    return
                if isinstance(result, _Redirect):
                    self._redirect(result.location, result.status)
                elif isinstance(result, tuple):
                    self._json(result[0], result[1])
                else:
                    self._json(result)
                return
            self._json({"error": "rotta sconosciuta: " + method + " " + path}, 404)
        finally:
            _ctx.user = None
            _ctx.headers = None

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str, status: int = 302) -> None:
        self.send_response(status)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _page(self) -> None:
        if not self._local_host_header():
            self._json({"error": "host non consentito"}, 403)
            return
        try:
            page = PAGE_FILE.read_text(encoding="utf-8")
        except OSError as error:
            self._json({"error": "pagina non trovata: " + str(error)}, 500)
            return
        body = page.replace("__HUB_TOKEN__", TOKEN).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _static(self, path: str) -> None:
        """I file della pagina stessa: xterm.js, i fogli di stile, gli asset."""
        if not self._local_host_header():
            self._json({"error": "host non consentito"}, 403)
            return
        web_root = (Path(__file__).resolve().parent / "web").resolve()
        wanted = (web_root / path.lstrip("/")).resolve()
        try:
            wanted.relative_to(web_root)
        except ValueError:
            self._json({"error": "percorso non consentito"}, 403)
            return
        if not wanted.is_file():
            self._json({"error": "non trovato"}, 404)
            return
        mime = {
            "js": "text/javascript",
            "css": "text/css",
            "html": "text/html",
            "svg": "image/svg+xml",
            "png": "image/png",
        }.get(wanted.suffix.lower().lstrip("."), "application/octet-stream")
        body = wanted.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        channel: queue.Queue = queue.Queue(maxsize=256)
        with SUBSCRIBERS_LOCK:
            SUBSCRIBERS.append(channel)
        try:
            self.wfile.write(b"retry: " + str(RETRY_MS).encode("ascii") + b"\n\n")
            self._send(json.dumps(snapshot(), ensure_ascii=False))
            while True:
                try:
                    message = channel.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue
                if message is RESYNC:
                    return  # il client riapre e riceve un nuovo snapshot
                self._send(message)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with SUBSCRIBERS_LOCK:
                if channel in SUBSCRIBERS:
                    SUBSCRIBERS.remove(channel)

    def _assistant_events(self) -> None:
        """Inoltra /v1/assistant/events del servizio Assistant, riga per riga.

        Le intestazioni SSE partono solo DOPO che la connessione a monte e'
        gia' aperta: se manca il token o il servizio non risponde, la
        risposta resta un 503 JSON (mai testo), come richiede D7 - un
        degrado di funzione, mai un errore bloccante per il pannello.
        """
        try:
            stream = assistant_proxy.open_event_stream()
        except assistant_proxy.InvalidPath:
            self._json({"error": "invalid_path"}, 400)
            return
        except assistant_proxy.AssistantNotConfigured:
            self._json({"state": "assistant_not_configured"}, 503)
            return
        except assistant_proxy.AssistantOffline:
            self._json({"state": "assistant_offline"}, 503)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            for line in stream.lines():
                self.wfile.write(line)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            stream.close()
            # Nessun Content-Length ne' chunked: se il flusso a monte finisce
            # (o si rompe), il client deve saperlo dalla chiusura della
            # connessione, non restare in attesa di altri byte che non
            # arrivano piu'.
            self.close_connection = True

    def _assistant_graph_events(self) -> None:
        """Inoltra /v1/assistant/graph/events del servizio Assistant, riga per riga.

        Identico a `_assistant_events` (T-015/AS-3, requisito C.8: aggiornamento
        in tempo reale del tab Neural Core), solo il sotto-percorso cambia:
        stesso degrado 503 JSON se il token manca o l'Assistant non risponde
        (D7), mai un errore bloccante per il pannello.
        """
        try:
            stream = assistant_proxy.open_event_stream("graph/events")
        except assistant_proxy.InvalidPath:
            self._json({"error": "invalid_path"}, 400)
            return
        except assistant_proxy.AssistantNotConfigured:
            self._json({"state": "assistant_not_configured"}, 503)
            return
        except assistant_proxy.AssistantOffline:
            self._json({"state": "assistant_offline"}, 503)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            for line in stream.lines():
                self.wfile.write(line)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            stream.close()
            self.close_connection = True

    def _assistant_adapter_events(self) -> None:
        """SSE degli eventi di Ryzhuk OS rilevanti per l'Assistant (T-017).

        Riusa lo stesso canale pub/sub di `/events` (`SUBSCRIBERS`/`publish`),
        filtrato a `assistant_adapter.RELEVANT_EVENT_KINDS`: l'Assistant non
        deve vedere il rumore interno del pannello (ogni digitazione, ogni
        redraw), solo cio' che conta per il suo grafo e il suo stato."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        channel: queue.Queue = queue.Queue(maxsize=256)
        with SUBSCRIBERS_LOCK:
            SUBSCRIBERS.append(channel)
        try:
            self.wfile.write(b"retry: " + str(RETRY_MS).encode("ascii") + b"\n\n")
            self._send(
                json.dumps(
                    {
                        "kind": "state",
                        **assistant_adapter.state_summary(
                            STORE, __version__, COMPUTE_CONTROL
                        ),
                    },
                    ensure_ascii=False,
                )
            )
            while True:
                try:
                    message = channel.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue
                if message is RESYNC:
                    return
                try:
                    parsed = json.loads(message)
                except json.JSONDecodeError:
                    continue
                if assistant_adapter.is_relevant_event(parsed):
                    self._send(message)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with SUBSCRIBERS_LOCK:
                if channel in SUBSCRIBERS:
                    SUBSCRIBERS.remove(channel)

    def _terminal_ws(self, query) -> None:
        """Il terminale: un WebSocket che porta i byte da e verso un PTY.

        Il browser apre `ws://localhost:PORT/terminal?token=...`; da li' in poi
        i byte scorrono nei due sensi. I messaggi di testo sono controlli
        (resize, close), quelli binari sono l'input da tastiera.

        Con `&session=<id>[&cursor=<n>]` il WebSocket si aggancia invece a una
        sessione persistente di `TERMINAL_SESSIONS` (vedi `_terminal_ws_session`);
        senza `session` il comportamento e' quello di sempre: un PTY nuovo che
        muore con la connessione.
        """
        key = (self.headers.get("Sec-WebSocket-Key") or "").strip()
        if not key:
            self._json({"error": "upgrade websocket non valido"}, 400)
            return
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", ws.accept_key(key))
        self.end_headers()
        try:
            cols = max(2, int((query.get("cols") or ["80"])[0]))
            rows = max(2, int((query.get("rows") or ["24"])[0]))
        except (TypeError, ValueError):
            cols, rows = 80, 24
        session_id = (query.get("session") or [""])[0].strip()
        if session_id:
            self._terminal_ws_session(session_id, query, cols, rows)
            return
        try:
            term = terminal.Terminal(cwd=str(project_root()), cols=cols, rows=rows)
        except terminal.TerminalError as error:
            self.connection.sendall(
                ws.encode_frame(ws.OP_TEXT, str(error).encode("utf-8"))
            )
            self.connection.sendall(ws.encode_frame(ws.OP_CLOSE))
            self.close_connection = True
            return
        stop = threading.Event()
        decoder = ws.FrameDecoder()

        def pump() -> None:
            while not stop.is_set():
                data = term.read_available()
                if data:
                    try:
                        self.connection.sendall(ws.encode_frame(ws.OP_BINARY, data))
                    except OSError:
                        break
                elif not term.alive():
                    break
                else:
                    time.sleep(0.02)
            try:
                self.connection.sendall(ws.encode_frame(ws.OP_TEXT, b'{"type":"exit"}'))
            except OSError:
                pass
            stop.set()

        threading.Thread(target=pump, daemon=True).start()
        try:
            while not stop.is_set():
                try:
                    chunk = self.connection.recv(4096)
                except OSError:
                    break
                if not chunk:
                    break
                decoder.feed(chunk)
                while True:
                    frame = decoder.next()
                    if frame is None:
                        break
                    opcode, payload = frame
                    if opcode == ws.OP_CLOSE:
                        return
                    if opcode == ws.OP_PING:
                        try:
                            self.connection.sendall(
                                ws.encode_frame(ws.OP_PONG, payload)
                            )
                        except OSError:
                            pass
                        continue
                    if opcode == ws.OP_BINARY:
                        term.write(payload)
                    elif opcode == ws.OP_TEXT:
                        try:
                            control = json.loads(payload.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            control = {}
                        if control.get("type") == "resize":
                            term.resize(
                                int(control.get("cols") or term.cols),
                                int(control.get("rows") or term.rows),
                            )
                        elif control.get("type") == "close":
                            return
        finally:
            stop.set()
            term.close()
            self.close_connection = True

    def _terminal_ws_session(
        self, session_id: str, query, cols: int, rows: int
    ) -> None:
        """WebSocket agganciato a una sessione persistente (T-101b).

        Prima il trascritto redatto dal cursore, poi l'output nuovo in diretta:
        entrambi come frame binari di testo UTF-8, gia' redatto, cosi' il cursore
        del client (caratteri ricevuti) coincide con quello della sessione. Input
        binario -> `write`, JSON `resize` -> `resize`. Chiudere il WebSocket stacca
        solo l'ascoltatore: la sessione muore soltanto con `DELETE`. Piu'
        WebSocket sulla stessa sessione sono consentiti e ricevono tutti lo
        stesso output. Sessione inesistente: un messaggio JSON `error` e chiusura.
        """
        send_lock = threading.Lock()

        def send(opcode: int, payload: bytes = b"") -> bool:
            try:
                with send_lock:
                    self.connection.sendall(ws.encode_frame(opcode, payload))
                return True
            except OSError:
                return False

        self.close_connection = True
        session = TERMINAL_SESSIONS.get(session_id)
        if session is None:
            message = json.dumps(
                {"type": "error", "message": "sessione terminale sconosciuta"},
                ensure_ascii=False,
            )
            send(ws.OP_TEXT, message.encode("utf-8"))
            send(ws.OP_CLOSE)
            return
        try:
            cursor = max(0, int((query.get("cursor") or ["0"])[0]))
        except (TypeError, ValueError):
            cursor = 0
        if "cols" in query or "rows" in query:
            session.resize(cols, rows)
        replay, listener = session.attach(cursor)
        stop = threading.Event()
        info = {
            "type": "attached",
            "id": session_id,
            "profile": session.profile,
            "replayed": len(replay),
            "cursor": session.reconnect_cursor,
            "alive": session.alive,
        }
        send(ws.OP_TEXT, json.dumps(info).encode("utf-8"))
        if replay and not send(ws.OP_BINARY, replay.encode("utf-8")):
            session.detach(listener)
            return

        def pump() -> None:
            while not stop.is_set():
                try:
                    text = listener.get(timeout=0.2)
                except queue.Empty:
                    continue
                if text is None:
                    exit_info = {"type": "exit", "exitCode": session.exit_code}
                    send(ws.OP_TEXT, json.dumps(exit_info).encode("utf-8"))
                    send(ws.OP_CLOSE)
                    break
                if not send(ws.OP_BINARY, text.encode("utf-8")):
                    break
            stop.set()

        threading.Thread(target=pump, daemon=True).start()
        decoder = ws.FrameDecoder()
        try:
            while not stop.is_set():
                try:
                    chunk = self.connection.recv(4096)
                except OSError:
                    break
                if not chunk:
                    break
                decoder.feed(chunk)
                while True:
                    frame = decoder.next()
                    if frame is None:
                        break
                    opcode, payload = frame
                    if opcode == ws.OP_CLOSE:
                        return
                    if opcode == ws.OP_PING:
                        send(ws.OP_PONG, payload)
                    elif opcode == ws.OP_BINARY:
                        session.write(payload)
                    elif opcode == ws.OP_TEXT:
                        try:
                            control = json.loads(payload.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            control = {}
                        if not isinstance(control, dict):
                            control = {}
                        if control.get("type") == "resize":
                            try:
                                session.resize(
                                    max(2, int(control.get("cols") or cols)),
                                    max(2, int(control.get("rows") or rows)),
                                )
                            except (TypeError, ValueError):
                                pass
                        elif control.get("type") == "close":
                            return
        finally:
            stop.set()
            session.detach(listener)
            send(ws.OP_CLOSE)

    def _send(self, payload: str) -> None:
        self.wfile.write(b"data: " + payload.encode("utf-8") + b"\n\n")
        self.wfile.flush()


# ------------------------------------------------------- dashboard RyzhukOS


@route("GET", "/api/offices")
def _offices(_match, _body, _query):
    """I cinque uffici e i ruoli del Governor, come profili completi."""
    return {"offices": dashboard.offices(), "governorRoles": dashboard.governor_roles()}


@route("POST", "/api/offices/generate")
def _offices_generate(_match, body, _query):
    """Progetta un ufficio con l'aiuto di un modello a scelta (agente esistente o provider+model)."""
    brief = (body.get("brief") or "").strip()
    if not brief:
        return {"error": "descrivi brevemente l'ufficio che vuoi creare"}, 400
    agent = _playground_agent(body)
    if agent is None:
        return {"error": "indica un agentId, oppure provider e model"}, 400
    secret = STORE.credential_secret(agent.get("credentialId") or "")
    ready, why = providers.probe(agent, secret)
    if not ready:
        return {"error": why}, 400
    prompt = dashboard.office_generation_prompt(brief, body.get("template"))
    parts: list[str] = []

    def on_chunk(text: str, channel: str = "text") -> None:
        if channel == "text":
            parts.append(text)

    try:
        usage = providers.run(
            agent,
            secret,
            "",
            [{"role": "user", "content": [{"text": prompt}]}],
            on_chunk,
            lambda: False,
            lambda _p: None,
        )
    except providers.ProviderError as error:
        return {"error": str(error)}, 502
    draft = dashboard.parse_office_draft("".join(parts))
    if draft is None:
        return {"error": "il modello non ha restituito un JSON valido"}, 502
    return {
        "draft": draft,
        "problems": dashboard.validate_office_draft(draft),
        "tokensIn": int(usage.get("tokensIn") or 0),
        "tokensOut": int(usage.get("tokensOut") or 0),
    }


@route("GET", "/api/models/roster")
def _models_roster(_match, _body, _query):
    """La rosa iniziale dei modelli, con capacita', lifecycle, costo e ZDR."""
    return {"models": dashboard.model_roster()}


@route("POST", "/api/models/local/refresh")
def _models_local_refresh(_match, _body, _query):
    """Ricostruisce le voci locali (Ollama) del catalogo, con la stima VRAM (T-011a)."""
    from ryzhuk_os.performance import inventory as performance_inventory

    vram_gb = performance_inventory.collect_inventory().vram_gb
    return {"models": dashboard.model_roster(vram_gb=vram_gb)}


# ------------------------------------------------- Model Router / Compare (RFC-009 §3.4)


def _parse_route_request(body: dict) -> model_routing.RouteRequest:
    """`RouteRequest` dal corpo HTTP: stessa validazione di un uso diretto di `route()`."""
    kwargs: dict[str, Any] = {
        "alias": str(body.get("alias") or "").strip(),
        "role": str(body.get("role") or "").strip(),
    }
    if "risk" in body:
        kwargs["risk"] = RiskLevel(body["risk"])
    if "dataClassification" in body:
        kwargs["data_classification"] = DataClassification(body["dataClassification"])
    if body.get("zdrRequired"):
        kwargs["zdr_required"] = True
    if "freePolicy" in body:
        kwargs["free_policy"] = model_routing.FreePolicy(body["freePolicy"])
    if body.get("specificFree"):
        kwargs["specific_free"] = tuple(str(x) for x in body["specificFree"])
    if body.get("authorProvider"):
        kwargs["author_provider"] = str(body["authorProvider"])
    if body.get("requireDiverseProvider"):
        kwargs["require_diverse_provider"] = True
    if body.get("maxPricePer1k") is not None:
        kwargs["max_price_per_1k"] = Decimal(str(body["maxPricePer1k"]))
    if body.get("budgetUsd") is not None:
        kwargs["budget_usd"] = Decimal(str(body["budgetUsd"]))
    if "costMode" in body:
        kwargs["cost_mode"] = model_routing.CostMode(body["costMode"])
    if body.get("purpose"):
        kwargs["purpose"] = str(body["purpose"])
    return model_routing.RouteRequest(**kwargs)


@route("POST", "/api/models/route")
def _models_route(_match, body, _query):
    """Avvolge `model_routing.route()`: stesso esito di una chiamata diretta sugli stessi input."""
    try:
        request = _parse_route_request(body)
    except (ContractValidationError, ValueError, InvalidOperation) as error:
        return {"error": str(error)}, 400
    ready = body.get("ready")
    ready_tuple = tuple(str(x) for x in ready) if ready else None
    try:
        decision = model_routing.route(request, ready=ready_tuple)
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    gateway = Gateway(
        environ={}
    )  # stesso default usato da route() quando non gli si passa un gateway
    entry = next(
        (
            e
            for e in gateway.candidates(request.alias)
            if e.model_id == decision.chosen_id
        ),
        None,
    )
    expected_cost = (
        str(model_routing.price_per_1k(entry)) if entry is not None else None
    )
    # Nessun campo "confidence" su RoutingDecision e nessuna misura di latenza per
    # modello nel catalogo (model_gateway.CatalogEntry non ha questo campo): la
    # confidenza si deriva in modo deterministico dalla decisione stessa (mai da
    # dati non disponibili), la latenza resta esplicitamente assente.
    confidence = 1.0
    if decision.diverse_provider:
        confidence -= 0.2
    if decision.warning:
        confidence -= 0.3
    confidence = max(0.0, round(confidence, 2))
    return {
        "selectedModel": decision.chosen_id,
        "fallbackModel": decision.alternatives[0] if decision.alternatives else None,
        "reason": decision.reason,
        "confidence": confidence,
        "expectedCost": expected_cost,
        "expectedLatencyMs": None,
        "latencyReason": "nessuna misura di latenza per modello nel catalogo",
        "provider": decision.provider,
        "costTier": decision.cost_tier,
        "free": decision.free,
        "diverseProvider": decision.diverse_provider,
        "alternatives": list(decision.alternatives),
        "warning": decision.warning,
    }


@route("POST", "/api/models/team/route")
def _models_team_route(_match, body, _query):
    """Scelta per ruolo nella squadra locale (T-042, requisito 2, RFC-011 §3.5):
    profilo locale di priorita' piu' alta -> catena di ripiego -> Model Router
    esistente (T-018a). Diverso da `/api/models/route` (T-018a, sceglie per
    alias/costo fra tutti i provider): questo sceglie per RUOLO fra la
    squadra locale, e usa l'altro solo come ripiego finale."""
    role = str(body.get("role") or "").strip()
    if not role:
        return {"error": "manca 'role'"}, 400
    choice = local_team.choose_for_role(role)
    return {
        "role": choice.role,
        "ollamaTag": choice.ollama_tag,
        "profileId": choice.profile_id,
        "source": choice.source,
        "reason": choice.reason,
    }


@route("POST", "/api/models/team/ensure-vram")
def _models_team_ensure_vram(_match, body, _query):
    """Controlla/libera il budget VRAM prima di caricare un modello (T-042,
    requisito 3, RFC-011 §3.4). `modelVramGb` e' il tetto del profilo che si
    vuole caricare (`limits.vram_max_gb`)."""
    try:
        model_vram_gb = float(body.get("modelVramGb"))
    except (TypeError, ValueError):
        return {"error": "manca 'modelVramGb' (numero)"}, 400
    decision = local_team.ensure_vram_budget(model_vram_gb, store=STORE)
    return {
        "allowed": decision.allowed,
        "unloaded": list(decision.unloaded),
        "reason": decision.reason,
    }


@route("GET", "/api/embeddings/status")
def _embeddings_status(_match, _body, _query):
    """Stato del ripiego dell'embedding (T-042, requisito 4): 'ok' False =
    l'ultima chiamata al modello vero e' fallita, si sta usando il vettore
    deterministico al suo posto — mai in silenzio."""
    return embeddings.status()


@route("POST", "/api/knowledge/reindex")
def _knowledge_reindex(_match, _body, _query):
    """Reindicizzazione esplicita della memoria/documenti con l'embedder
    attuale (T-042, requisito 4): mai automatica, solo su richiesta del
    proprietario (es. dopo aver cambiato modello di embedding)."""
    return STORE.knowledge.reindex()


@route("POST", "/api/models/compare")
def _models_compare(_match, body, _query):
    """Avvolge `model_evaluation.compare()`: guadagni, perdite, regressioni critiche."""
    stable = body.get("stable")
    candidate = body.get("candidate")
    if not isinstance(stable, dict) or not isinstance(candidate, dict):
        return {
            "error": "servono 'stable' e 'candidate' come oggetti benchmark->punteggio"
        }, 400
    try:
        stable_scores = {str(k): float(v) for k, v in stable.items()}
        candidate_scores = {str(k): float(v) for k, v in candidate.items()}
    except (TypeError, ValueError):
        return {"error": "i punteggi benchmark devono essere numeri"}, 400
    result = model_evaluation.compare(stable_scores, candidate_scores)
    result["blocksPromotion"] = model_evaluation.blocks_promotion(result)
    return result


@route("GET", "/api/behavior/owner")
def _behavior_owner(_match, _body, _query):
    """Il profilo del proprietario per il Local Setter, in sola lettura (T-011a)."""
    from ryzhuk_os import behavior_profile

    try:
        profile = behavior_profile.load_owner_profile()
    except behavior_profile.ProfileValidationError as error:
        return {"profile": None, "error": str(error)}
    return {"profile": profile, "error": ""}


@route("GET", "/api/behavior/profiles")
def _behavior_profiles_list(_match, _body, _query):
    """Il registro dei Behavior Profile: i 7 predefiniti piu' quelli del proprietario."""
    from ryzhuk_os import behavior_profiles

    return {"profiles": behavior_profiles.list_profiles()}


@route("GET", "/api/behavior/profiles/([a-z0-9_]+)")
def _behavior_profile_item(match, _body, _query):
    from ryzhuk_os import behavior_profiles

    profile = behavior_profiles.get_profile(match.group(1))
    if profile is None:
        return {"error": "profilo sconosciuto"}, 404
    return {"profile": profile}


@route("PUT", "/api/behavior/profiles/([a-z0-9_]+)")
def _behavior_profile_save(match, body, _query):
    """Crea o modifica un profilo: solo il proprietario, registrato nel registro firmato."""
    from ryzhuk_os import behavior_profiles

    if not is_admin():
        return {"error": "solo il proprietario cambia i profili comportamento"}, 403
    data = dict(body)
    data["profile_id"] = match.group(1)
    try:
        saved = behavior_profiles.save_profile(data)
    except behavior_profiles.ProfileRegistryError as error:
        return {"error": str(error)}, 400
    STORE.note_action(
        "behavior_profile",
        "salvato",
        None,
        f"{saved['profile_id']} -> v{saved['version']}",
    )
    publish({"kind": "panel"})
    return {"profile": saved}


@route("POST", "/api/behavior/resolve")
def _behavior_resolve(_match, body, _query):
    """Anteprima: il profilo effettivo per un contesto, con l'origine di ogni campo."""
    from ryzhuk_os import behavior_profile, behavior_profiles

    try:
        global_profile = behavior_profile.load_owner_profile()
    except behavior_profile.ProfileValidationError as error:
        return {"error": f"profilo globale del proprietario mancante: {error}"}, 409
    context: dict[str, dict | None] = {"global": global_profile}
    for level, key in (
        ("assistant", "assistantProfileId"),
        ("project", "projectProfileId"),
        ("task", "taskProfileId"),
        ("emergency", "emergencyProfileId"),
    ):
        profile_id = str(body.get(key) or "").strip()
        if profile_id:
            profile = behavior_profiles.get_profile(profile_id)
            if profile is None:
                return {"error": f"profilo sconosciuto per {level}: {profile_id}"}, 404
            context[level] = profile
    try:
        resolved = behavior_profiles.resolve_profile(context)
    except behavior_profiles.ProfileRegistryError as error:
        return {"error": str(error)}, 400
    return {
        "parameters": resolved.parameters,
        "origins": resolved.origins,
        "levelsUsed": list(resolved.levels_used),
        "label": behavior_profiles.active_profile_label(context),
    }


@route("POST", "/api/openrouter/sync")
def _openrouter_sync(_match, _body, _query):
    """Sincronizza il catalogo OpenRouter se la chiave e' presente (rete opt-in)."""
    from . import openrouter_sync

    try:
        entries = openrouter_sync.sync_from_openrouter()
    except openrouter_sync.MissingApiKey:
        return {"models": [], "reason": "OPENROUTER_API_KEY non impostata"}
    except Exception as error:  # noqa: BLE001 - la causa torna all'utente, non si tace
        return {"models": [], "reason": str(error)}
    return {
        "models": [dashboard.catalog_entry_dict(entry) for entry in entries],
        "count": len(entries),
        "reason": "",
    }


@route("GET", "/api/knowledge-graph")
def _knowledge_graph(_match, _body, query):
    """I nodi e gli archi del System Knowledge Graph."""
    kind = (query.get("kind") or [""])[0]
    return {
        "nodes": [node.to_dict() for node in STORE.knowledge_graph.nodes(kind)],
        "edges": [edge.to_dict() for edge in STORE.knowledge_graph.edges()],
    }


@route("GET", "/api/offices/staffing")
def _offices_staffing(_match, _body, _query):
    """Gli uffici con i ruoli, il modello AI che li copre e se possono lavorare."""
    rows = dashboard.staffing(STORE.agents(), STORE.credentials())
    return {
        "offices": rows,
        "staffed": dashboard.ready_count(rows),
        "credentials": [
            {"id": item["id"], "provider": item["provider"], "label": item["label"]}
            for item in STORE.credentials()
        ],
    }


@route("POST", "/api/offices/staff")
def _offices_staff(_match, body, _query):
    """Assegna un modello AI a un ruolo: crea o aggiorna l'agente, con la sua chiave.

    Senza chiave l'agente non parla: se non ne viene indicata una, si lega la
    prima disponibile per quel provider. Se non ce n'e' nessuna, il ruolo resta
    coperto ma non pronto, e la plancia lo dice.
    """
    office = (body.get("office") or "").strip()
    role = (body.get("role") or "").strip()
    provider = (body.get("provider") or "").strip()
    model = (body.get("model") or "").strip()
    if not (office and role and provider and model):
        return {"error": "servono ufficio, ruolo, provider e modello"}, 400
    profile = next(
        (item for item in dashboard.offices() if item["office"] == office), None
    )
    if profile is None:
        return {"error": "ufficio sconosciuto: " + office}, 404
    if role not in profile["roles"]:
        return {"error": "ruolo sconosciuto per l'ufficio: " + role}, 404
    credential_id = (body.get("credentialId") or "").strip()
    if not credential_id and provider.lower() != "ollama":
        credential_id = dashboard.credential_for_provider(STORE.credentials(), provider)
    key = profile["name"] + " · " + role
    existing = next((a for a in STORE.agents() if (a.get("role") or "") == key), None)
    if existing:
        agent = STORE.update_agent(
            existing["id"], provider=provider, model=model, credentialId=credential_id
        )
    else:
        agent = STORE.add_agent(
            name=role,
            kind="api",
            provider=provider,
            model=model,
            role=key,
            credentialId=credential_id,
        )
    _announce_agents()
    return {
        "agent": agent,
        "updated": bool(existing),
        "credentialId": credential_id,
        "warning": (
            ""
            if credential_id or provider.lower() == "ollama"
            else f"nessuna chiave per {provider}: il ruolo non puo' ancora parlare"
        ),
        "staffed": dashboard.ready_count(
            dashboard.staffing(STORE.agents(), STORE.credentials())
        ),
    }


@route("GET", "/api/integrations")
def _integrations(_match, _body, query):
    """Catalogo dei connettori/plugin: metadata-only, nessuna installazione automatica."""
    raw = (query.get("level") or [""])[0].strip()
    level = None
    if raw:
        try:
            level = integration_catalog.IntegrationLevel(int(raw))
        except (TypeError, ValueError):
            return {"error": "livello non valido: usare 1..4"}, 400
    return {
        "integrations": [
            {
                "id": item.id,
                "name": item.name,
                "category": item.category,
                "level": item.level.value,
                "transport": item.transport,
                "auth": item.auth,
                "description": item.description,
                "tags": list(item.tags),
            }
            for item in integration_catalog.integrations(level)
        ],
        "onlineSkillLibraries": [
            {
                "id": item.id,
                "name": item.name,
                "url": item.url,
                "kind": item.kind,
                "trust": item.trust,
                "licenseRule": item.license_rule,
            }
            for item in integration_catalog.online_skill_libraries()
        ],
    }


@route("GET", "/api/marketplace/discover-online")
def _marketplace_discover_online(_match, _body, query):
    """Discovery live, metadata-only: nessuna installazione automatica."""
    if not is_admin():
        return {"error": "solo il proprietario puo' eseguire la discovery online"}, 403
    search = str((query.get("search") or [""])[0]).strip()
    source = str((query.get("source") or ["mcp-registry"])[0]).strip().lower()
    try:
        limit = int((query.get("limit") or ["30"])[0])
        if source == "mcp-registry":
            records = MARKETPLACE_DISCOVERY.discover(
                search=search, limit=limit, latest_only=True
            )
            source_id = MARKETPLACE_DISCOVERY.source_id
        elif source == "github":
            records = MARKETPLACE_GITHUB_DISCOVERY.discover(search=search, limit=limit)
            source_id = MARKETPLACE_GITHUB_DISCOVERY.source_id
        else:
            return {"error": "source non supportata"}, 400
    except (ValueError, MarketplaceDiscoveryError) as error:
        return {"error": str(error)}, 502
    return {
        "source": source_id,
        "count": len(records),
        "installable": sum(1 for item in records if item.installable),
        "records": records_as_dict(records),
    }


@route("GET", "/api/marketplace/check-updates")
def _marketplace_check_updates(_match, _body, _query):
    """Controlla versioni remote senza modificare il marketplace."""
    if not is_admin():
        return {"error": "solo il proprietario puo' controllare gli aggiornamenti"}, 403
    updates = []
    for item in MARKETPLACE.list():
        if item.state is not PackageState.INSTALLED or not item.installed_version:
            continue
        try:
            latest = MARKETPLACE_DISCOVERY.latest(item.manifest.package_id)
        except MarketplaceDiscoveryError as error:
            updates.append(
                {
                    "packageId": item.manifest.package_id,
                    "installedVersion": item.installed_version,
                    "error": str(error),
                }
            )
            continue
        if latest and latest.version != item.installed_version:
            updates.append(
                {
                    "packageId": item.manifest.package_id,
                    "installedVersion": item.installed_version,
                    "latestVersion": latest.version,
                    "status": latest.status,
                    "repositoryUrl": latest.repository_url,
                    "description": latest.description,
                }
            )
    return {"source": MARKETPLACE_DISCOVERY.source_id, "updates": updates}


@route("GET", "/api/marketplace/packages")
def _marketplace_packages(_match, _body, _query):
    """Pacchetti scoperti: stato, verifiche e storico; mai codice eseguibile."""
    return {
        "packages": [
            {
                "manifest": {
                    "packageId": item.manifest.package_id,
                    "name": item.manifest.name,
                    "version": item.manifest.version,
                    "sourceUrl": item.manifest.source_url,
                    "kind": item.manifest.kind,
                    "license": item.manifest.license_name,
                    "checksum": item.manifest.checksum,
                    "dependencies": list(item.manifest.dependencies),
                    "capabilities": list(item.manifest.capabilities),
                    "permissions": list(item.manifest.permissions),
                    "author": item.manifest.author,
                    "description": item.manifest.description,
                },
                "state": item.state.value,
                "securityOk": item.security_ok,
                "licenseOk": item.license_ok,
                "approved": item.approved,
                "installedVersion": item.installed_version,
                "history": list(item.history),
            }
            for item in MARKETPLACE.list()
        ]
    }


@route("POST", "/api/marketplace/discover")
def _marketplace_discover(_match, body, _query):
    """Introduce un manifest nel sistema: nasce sempre in quarantena."""
    try:
        manifest = PackageManifest(
            package_id=str(body.get("packageId") or "").strip(),
            name=str(body.get("name") or "").strip(),
            version=str(body.get("version") or "").strip(),
            source_url=str(body.get("sourceUrl") or "").strip(),
            kind=str(body.get("kind") or "skill").strip(),
            license_name=str(
                body.get("license") or body.get("licenseName") or ""
            ).strip(),
            checksum=str(body.get("checksum") or "").strip(),
            dependencies=tuple(str(x) for x in (body.get("dependencies") or [])),
            capabilities=tuple(str(x) for x in (body.get("capabilities") or [])),
            permissions=tuple(str(x) for x in (body.get("permissions") or [])),
            author=str(body.get("author") or "").strip(),
            description=str(body.get("description") or "").strip(),
        )
        item = MARKETPLACE.discover(manifest)
    except (PackageError, TypeError) as error:
        return {"error": str(error)}, 400
    return {"packageId": item.manifest.package_id, "state": item.state.value}


@route("POST", "/api/marketplace/verify")
def _marketplace_verify(_match, body, _query):
    """Registra l'esito di security scan e verifica licenza."""
    package_id = str(body.get("packageId") or "").strip()
    try:
        MARKETPLACE.verify(
            package_id,
            security_ok=bool(body.get("securityOk")),
            license_ok=bool(body.get("licenseOk")),
        )
        item = MARKETPLACE.get(package_id)
    except PackageError as error:
        return {"error": str(error)}, 400
    return {
        "packageId": package_id,
        "state": item.state.value,
        "securityOk": item.security_ok,
        "licenseOk": item.license_ok,
    }


@route("POST", "/api/marketplace/approve")
def _marketplace_approve(_match, body, _query):
    """Approvazione esplicita del proprietario dopo le verifiche."""
    if not is_admin():
        return {"error": "solo il proprietario puo' approvare un pacchetto"}, 403
    try:
        package_id = str(body.get("packageId") or "").strip()
        MARKETPLACE.approve(package_id)
        item = MARKETPLACE.get(package_id)
    except PackageError as error:
        return {"error": str(error)}, 400
    return {
        "packageId": package_id,
        "state": item.state.value,
        "approved": item.approved,
    }


@route("POST", "/api/marketplace/disable")
def _marketplace_disable(_match, body, _query):
    """Disabilita un pacchetto installato senza rimuovere i suoi dati."""
    if not is_admin():
        return {"error": "solo il proprietario puo' disabilitare un pacchetto"}, 403
    try:
        package_id = str(body.get("packageId") or "").strip()
        MARKETPLACE.disable(package_id)
        item = MARKETPLACE.get(package_id)
    except PackageError as error:
        return {"error": str(error)}, 400
    return {"packageId": package_id, "state": item.state.value}


@route("POST", "/api/marketplace/preflight")
def _marketplace_preflight(_match, body, _query):
    """Verifica automaticamente il pacchetto approvato prima dell'installazione."""
    if not is_admin():
        return {"error": "solo il proprietario puo' verificare un pacchetto"}, 403
    package_id = str(body.get("packageId") or "").strip()
    try:
        item = MARKETPLACE.get(package_id)
        report = MARKETPLACE_INSTALLER.preflight(item)
        MARKETPLACE.verify(package_id, security_ok=True, license_ok=True)
        item = MARKETPLACE.get(package_id)
        return {"packageId": package_id, "state": item.state.value, "preflight": report}
    except (PackageError, MarketplaceInstallError) as error:
        try:
            MARKETPLACE.verify(package_id, security_ok=False, license_ok=False)
        except PackageError:
            pass
        return {"error": str(error), "packageId": package_id}, 409


@route("POST", "/api/marketplace/update")
def _marketplace_update(_match, body, _query):
    """Introduce una nuova versione e la riporta sempre in quarantena."""
    if not is_admin():
        return {"error": "solo il proprietario puo' aggiornare un pacchetto"}, 403
    package_id = str(body.get("packageId") or "").strip()
    try:
        current = MARKETPLACE.get(package_id)
        manifest = PackageManifest(
            package_id=package_id,
            name=str(body.get("name") or current.manifest.name).strip(),
            version=str(body.get("version") or "").strip(),
            source_url=str(body.get("sourceUrl") or "").strip(),
            kind=str(body.get("kind") or current.manifest.kind).strip(),
            license_name=str(
                body.get("license") or current.manifest.license_name
            ).strip(),
            checksum=str(body.get("checksum") or "").strip(),
            dependencies=tuple(
                str(x)
                for x in (body.get("dependencies") or current.manifest.dependencies)
            ),
            capabilities=tuple(
                str(x)
                for x in (body.get("capabilities") or current.manifest.capabilities)
            ),
            permissions=tuple(
                str(x)
                for x in (body.get("permissions") or current.manifest.permissions)
            ),
            author=str(body.get("author") or current.manifest.author).strip(),
            description=str(
                body.get("description") or current.manifest.description
            ).strip(),
        )
        item = MARKETPLACE.update(package_id, manifest)
    except (PackageError, TypeError) as error:
        return {"error": str(error)}, 400
    return {
        "packageId": package_id,
        "state": item.state.value,
        "version": item.manifest.version,
    }


@route("POST", "/api/marketplace/install")
def _marketplace_install(_match, body, _query):
    """L'installazione online non puo' bypassare il runtime governato.

    Il manager supporta installer controllati, ma il server non accetta callback
    dal payload HTTP: finche' il bridge Secure Tool Runtime non viene collegato,
    l'endpoint resta intenzionalmente fail-closed.
    """
    if not is_admin():
        return {"error": "solo il proprietario puo' installare un pacchetto"}, 403
    package_id = str(body.get("packageId") or "").strip()
    try:
        item = MARKETPLACE.get(package_id)
    except PackageError as error:
        return {"error": str(error)}, 400
    if item.state is not PackageState.APPROVED:
        return {
            "error": "il pacchetto deve essere approvato prima dell'installazione"
        }, 409
    try:
        # Preflight obbligatorio: verifica reale di HTTPS, checksum e formato
        # subito prima dell'installazione. L'approvazione esplicita resta
        # separata.
        preflight = MARKETPLACE_INSTALLER.preflight(item)
        result = {}
        MARKETPLACE.install(
            package_id,
            lambda manifest: result.update(
                MARKETPLACE_INSTALLER.install(MARKETPLACE.get(package_id))
            ),
        )
    except (PackageError, MarketplaceInstallError) as error:
        return {"error": str(error), "packageId": package_id}, 409
    item = MARKETPLACE.get(package_id)
    return {
        "packageId": package_id,
        "state": item.state.value,
        "installedVersion": item.installed_version,
        "preflight": preflight,
        "result": result,
    }


@route("GET", "/api/tools")
def _tools(_match, _body, _query):
    """Il catalogo dei tool: manifest, classe, quarantena e stato dei breaker."""
    return {
        "tools": STORE.tools.status(),
        "summary": STORE.tools.summary(),
        "classes": list(tool_catalog.tool_classes()),
    }


@route("POST", "/api/tools/register")
def _tools_register(_match, body, _query):
    """Registra o aggiorna un manifest: nasce in quarantena finche' non e' verificato."""
    try:
        record = STORE.tools.register(body or {})
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    STORE.note_action("strumenti", "registrato", None, f"manifest «{ record.name}» in quarantena", record.name)
    return {"tool": record.to_dict(), "summary": STORE.tools.summary()}


@route("POST", "/api/tools/class")
def _tools_class(_match, body, _query):
    """Promuove un tool o lo mette in quarantena, con la motivazione."""
    name = (body.get("name") or "").strip()
    wanted = (body.get("toolClass") or "").strip()
    try:
        record = STORE.tools.set_class(name, wanted, (body.get("reason") or "").strip())
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    STORE.note_action("strumenti", wanted, None, f"«{ record.name}» ora e' { record.tool_class}", name)
    return {"tool": record.to_dict(), "summary": STORE.tools.summary()}


@route("POST", "/api/tools/breaker-reset")
def _tools_breaker_reset(_match, body, _query):
    """Azzera il breaker di un tool dopo un intervento esplicito."""
    try:
        result = STORE.tools.reset_breaker((body.get("name") or "").strip())
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    STORE.note_action("strumenti", "breaker azzerato", None, "", result["name"])
    return result


@route("POST", "/api/tools/breaker")
def _tools_breaker(_match, body, _query):
    """Registra l'esito reale di un'esecuzione: e' il percorso che apre il breaker."""
    name = (body.get("name") or "").strip()
    outcome = (body.get("outcome") or "").strip()
    if outcome not in ("success", "failure"):
        return {"error": "esito sconosciuto: " + outcome}, 400
    try:
        if outcome == "success":
            result = STORE.tools.record_success(name)
        else:
            result = STORE.tools.record_failure(name)
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    return result


@route("GET", "/api/security")
def _security_state(_match, _body, _query):
    """Kill switch (persistente), scope, azioni sensibili e fondamentali."""
    return {
        "active": STORE.security.active(),
        "scopes": list(STORE.security.scopes()),
        "state": STORE.security.state().to_dict(),
        "sensitiveActions": list(security_state.sensitive_actions()),
        "fundamentalActions": list(security_state.fundamental_actions()),
    }


@route("POST", "/api/security/killswitch")
def _security_killswitch(_match, body, _query):
    """Tira o toglie il freno: globale, per progetto, agente, provider o tool."""
    action = (body.get("action") or "pull").strip()
    scope = (body.get("scope") or "").strip()
    target = (body.get("target") or "*").strip() or "*"
    if action not in ("pull", "release"):
        return {"error": "azione sconosciuta: " + action}, 400
    try:
        if action == "pull":
            state = STORE.security.pull(scope, target)
        else:
            state = STORE.security.release(scope, target)
    except ContractValidationError as error:
        return {"error": str(error)}, 400
    STORE.note_action(
        "sicurezza",
        "freno tirato" if action == "pull" else "freno tolto",
        None,
        f"{scope}:{target}",
    )
    return {"state": state.to_dict(), "active": STORE.security.active()}


@route("POST", "/api/security/dlp")
def _security_dlp(_match, body, _query):
    """Cosa impedisce a questo payload di uscire dal perimetro."""
    payload = body.get("payload")
    if not isinstance(payload, dict):
        return {"error": "serve un payload (oggetto) da controllare"}, 400
    secrets = body.get("secrets")
    return STORE.security.check_payload(
        payload, secrets if isinstance(secrets, dict) else {}
    )


def _dogfood_can_read(record, username: str) -> bool:
    return bool(username) and (is_admin() or username in {record.author, record.reviewer})


@route("GET", "/api/dogfood")
def _dogfood(_match, _body, _query):
    username = (current_user() or {}).get("username", "")
    return {
        "changes": [
            item.to_dict() for item in STORE.dogfood.changes()
            if _dogfood_can_read(item, username)
        ],
        "stages": list(dogfood_store.stages()),
        "viewer": {"username": username, "admin": is_admin()},
    }


@route("POST", "/api/dogfood/create")
def _dogfood_create(_match, body, _query):
    """Registra una proposta a nome dell'account autenticato; non crea rami remoti."""
    try:
        record = STORE.dogfood.create(
            change_id="df-" + uuid.uuid4().hex,
            project="local",
            branch=_operating_text(body, "branch", 200),
            description=_operating_text(body, "description", 400),
            author=(current_user() or {}).get("username", ""),
        )
    except ValueError as error:
        return {"error": str(error)}, 400
    STORE.note_action("dogfooding", "proposto", None, f"«{ record.description}»", record.id)
    return {"change": record.to_dict(), "status": STORE.dogfood.status(record.id)}


@route("POST", "/api/dogfood/step")
def _dogfood_step(_match, body, _query):
    """I nomi di autore, revisore e approvatore sono legati agli account locali."""
    username = (current_user() or {}).get("username", "")
    try:
        record_id = _operating_text(body, "id", 100)
        action = _operating_text(body, "action", 20)
        record = STORE.dogfood.get(record_id)
        if not record or not _dogfood_can_read(record, username):
            return {"error": "Cambiamento non trovato."}, 404
        revision = body.get("revision", record.revision)
        if type(revision) is not int or revision < 1:
            return {"error": "Revisione del cambiamento non valida."}, 400
        payload = {}
        if action == "review":
            if record.reviewer != username:
                return {"error": "La revisione spetta al revisore assegnato."}, 403
            approved = body.get("approved")
            if type(approved) is not bool:
                return {"error": "Scegli un esito della revisione."}, 400
            payload = {"reviewer": username, "approved": approved}
            if not approved:
                payload["note"] = _operating_text(body, "note", 500)
        elif action == "approve":
            if not is_admin():
                return {"error": "L’approvazione finale spetta al proprietario."}, 403
            if not record.measurement_ref:
                return {"error": "Servono misure con un riferimento al resoconto."}, 400
            payload = {"approver": username}
        else:
            if not is_admin() and record.author != username:
                return {"error": "Questo passo spetta all’autore o al proprietario."}, 403
            if action == "reviewer":
                reviewer = STORE.user_by_username(_operating_text(body, "reviewer", 80))
                if not reviewer:
                    return {"error": "Scegli un revisore con un account locale."}, 400
                payload = {"reviewer": reviewer["username"]}
            elif action == "metrics":
                if not isinstance(body.get("baseline"), dict) or not isinstance(body.get("variant"), dict):
                    return {"error": "Inserisci le misure prima e dopo."}, 400
                payload = {"baseline": body["baseline"], "variant": body["variant"],
                           "reference": _operating_text(body, "reference", 400)}
        if revision != record.revision:
            raise ContractConflict("l’operatore ha visto una revisione precedente")
        record = STORE.dogfood.step(record_id, action, expected_revision=revision, **payload)
    except ContractConflict:
        return {"error": "La scheda è cambiata. Rileggi lo stato prima di decidere."}, 409
    except ValueError as error:
        return {"error": str(error)}, 400
    STORE.note_action("dogfooding", record.stage, None, f"«{ record.description}»", record.id)
    return {"change": record.to_dict(), "status": STORE.dogfood.status(record.id)}


@route("GET", "/api/control-center")
def _control_center(_match, _body, query):
    """Salute, artefatti, costi e audit: lo stato autorevole del Control Center."""
    project_id = (query.get("project") or [""])[0]
    center = control_center.ControlCenter(STORE.contracts)
    return center.snapshot(project_id)


@route("GET", "/api/workflow/state")
def _workflow_state(_match, _body, query):
    """Lo stato durevole dei workflow: checkpoint, transizioni, coda e dead-letter."""
    if not is_admin():
        return {"error": "Solo il proprietario può leggere la cronologia operativa."}, 403
    work_order_id = (query.get("workOrderId") or [""])[0]
    store = STORE.workflow_store
    checkpoints = store.checkpoints(work_order_id) if work_order_id else []
    transitions = store.transitions(work_order_id) if work_order_id else []
    if (query.get("summary") or [""])[0] == "1":
        return {
            "checkpoints": [
                {"status": c.status, "position": c.position, "createdAt": c.created_at}
                for c in checkpoints
            ],
            "transitions": [
                {"actor": t.actor, "targetStatus": t.target_status,
                 "createdAt": t.created_at, "reason": t.reason}
                for t in transitions
            ],
        }
    return {
        "checkpoints": [c.to_dict() for c in checkpoints],
        "transitions": [t.to_dict() for t in transitions],
        "pendingCompensations": [
            record.to_dict()
            for record in (
                store.pending_compensations(work_order_id) if work_order_id else []
            )
        ],
        "deadLetters": store.dead_letters(),
    }


@route("POST", "/api/governor/diagnose")
def _governor_diagnose(_match, body, _query):
    """Rileva un degrado dalle metriche osservate e dalle soglie (criterio 17)."""
    from ryzhuk_os.governor_control import detect_degradation

    measured = body.get("measured") or {}
    thresholds = body.get("thresholds") or {}
    try:
        diagnoses = detect_degradation(
            {str(k): float(v) for k, v in dict(measured).items()},
            {
                str(k): (str(op), float(target))
                for k, (op, target) in dict(thresholds).items()
            },
        )
    except (TypeError, ValueError, KeyError) as error:
        return {"error": "metriche o soglie non valide: " + str(error)}, 400
    return {
        "diagnoses": [
            {
                "metric": d.metric,
                "observed": d.observed,
                "operator": d.operator,
                "target": d.target,
                "detail": d.detail,
            }
            for d in diagnoses
        ]
    }


@route("POST", "/api/governor/propose")
def _governor_propose(_match, body, _query):
    """Registra una proposta di miglioramento e ne decide l'autorizzazione."""
    from ryzhuk_os.contracts.improvement import AutonomyClass, ImprovementProposal
    from ryzhuk_os.governor import Governor

    objective = (body.get("objective") or "").strip()
    if not objective:
        return {"error": "serve un obiettivo per la proposta"}, 400
    try:
        autonomy = AutonomyClass(str(body.get("autonomyClass") or "g1"))
    except ValueError:
        return {"error": "classe di autonomia non valida"}, 400
    proposal = ImprovementProposal(
        id=(body.get("id") or "").strip() or ("prop-" + uuid.uuid4().hex[:8]),
        project_id=(body.get("projectId") or "").strip() or "local",
        trigger=(body.get("trigger") or "").strip() or "manual",
        diagnosis=(body.get("diagnosis") or "").strip() or "inserita a mano",
        baseline=(body.get("baseline") or "").strip() or "baseline@1",
        objective=objective,
        proposed_solution=(body.get("proposedSolution") or "").strip() or objective,
        autonomy_class=autonomy,
        risk=(body.get("risk") or "").strip(),
    )
    governor = Governor(STORE.contracts, knowledge_graph=STORE.knowledge_graph)
    try:
        decision = governor.propose(proposal)
    except ValueError as error:
        return {"error": str(error)}, 400
    return {
        "proposal": proposal.to_dict(),
        "decision": {
            "stage": decision.stage.value,
            "autoAuthorized": decision.auto_authorized,
            "reason": decision.reason,
            "requiredApprovals": list(decision.required_approvals),
        },
    }


def _migrate_local_model_profiles() -> None:
    """T-040 requisito 4: `data/local_models.json` diventa profili all'avvio
    (idempotente: un profilo gia' presente non si tocca)."""
    from ryzhuk_os import local_model_profile

    try:
        created = local_model_profile.migrate_local_models_json(store=STORE)
    except local_model_profile.ProfileError as error:
        print("Profili dei modelli locali: migrazione non riuscita: " + str(error))
        return
    if created:
        print(
            "Profili dei modelli locali creati: " + ", ".join(p["id"] for p in created)
        )


def _open_dashboard(url: str) -> None:
    import webbrowser

    try:
        if webbrowser.open(url):
            return
    except (OSError, webbrowser.Error):
        pass
    print("Non ho potuto aprire il browser. Apri " + url + " a mano.", flush=True)


class DashboardServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        if sys.platform == "win32":
            # Winsock reuse can otherwise allow two listeners on an occupied port.
            self.allow_reuse_address = False
            self.allow_reuse_port = False
            exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if exclusive is not None:
                self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()


def main(*, open_browser: bool = False) -> None:
    # Reserve the actual loopback listener before starting background work.
    # A busy port must not open another app in the browser or start a second hub.
    try:
        server = DashboardServer(("127.0.0.1", PORT), Handler)
    except OSError as error:
        raise SystemExit(
            f"Ryzhuk OS non può ascoltare su 127.0.0.1:{PORT}: {error}. "
            "Controlla se è già avviato o scegli un’altra porta con RYZHUK_OS_PORT."
        ) from None
    try:
        server.daemon_threads = True
        _ensure_admin()
        _migrate_local_model_profiles()
        _start_local_team()
        # L'indice cresce in sottofondo: non ritarda l'apertura della plancia.
        threading.Thread(target=_index_sync, name="index-sync", daemon=True).start()
        WATCHER.start()
        SCHEDULER.start()
        TELEGRAM.start()
        COMPUTE_CONTROL.start_watchdog()
        url = "http://localhost:" + str(server.server_address[1])
        print("Ryzhuk OS su " + url, flush=True)
        print("Token API: in data/token.txt (non stampato)")
        print("Protezione dei segreti: " + secret_protection())
        if open_browser:
            threading.Thread(
                target=_open_dashboard, args=(url,), name="open-dashboard", daemon=True
            ).start()
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Avvia il server locale di Ryzhuk OS.")
    parser.add_argument("--open-browser", action="store_true", help="Apri la plancia dopo l’avvio.")
    main(open_browser=parser.parse_args().open_browser)
