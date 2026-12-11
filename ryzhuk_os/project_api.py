"""Rotte dei progetti per la plancia (tappa S19): la logica sta qui, `server.py` collega.

Permessi:
- leggere la linea del tempo, creare un progetto, proporre un documento, far avanzare o
  fallire la radice: solo l'amministratore;
- dare un ok (idea, spec, prodotto): solo il capo dalla plancia (credenziale del pannello
  piu' il cookie del pannello, come «Approva piano» della squadra).
Ogni scrittura, riuscita o negata, finisce nel registro delle azioni (`note`).
"""

from __future__ import annotations

import json
from typing import Any, Callable

from ryzhuk_os.contracts.common import ContractConflict, ContractValidationError
from ryzhuk_os.durable import PolicyError, WorkflowEngine
from ryzhuk_os.owner_inbox import OwnerInbox
from ryzhuk_os.project_flow import ProjectFlow

__all__ = ["ONLY_ADMIN", "ONLY_PANEL", "act", "build", "create", "timeline"]

ONLY_ADMIN = "Solo l'amministratore gestisce i progetti."
ONLY_PANEL = "L'ok del capo su un progetto si da' solo dalla plancia."
BAD_BODY = "Richiesta non valida: serve un oggetto JSON con testi validi."

# note(outcome, detail, why): scrive nel registro delle azioni (Store.note_action).
Note = Callable[[str, str, str], Any]


def build(store: Any, inbox: OwnerInbox) -> ProjectFlow:
    """Il flusso dei progetti sulle istanze uniche: archivio dei flussi, registro, coda."""
    return ProjectFlow(WorkflowEngine(store.workflow_store, ledger=store.ledger), inbox)


def _texts(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(str(item).strip() for item in value if str(item or "").strip())


def _body(body: Any) -> dict[str, Any] | None:
    """Il corpo come oggetto; `None` se non e' un oggetto o ha testi non codificabili."""
    if body is None:
        return {}
    if not isinstance(body, dict):
        return None
    try:
        json.dumps(body, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError):
        return None
    return body


def _refused(error: Exception) -> tuple[dict[str, Any], int]:
    status = 409 if isinstance(error, ContractConflict) else 400
    return {"error": str(error) or "richiesta rifiutata"}, status


def timeline(flow: ProjectFlow, project_id: str, *, admin: bool):
    if not admin:
        return {"error": ONLY_ADMIN}, 403
    view = flow.timeline(project_id)
    if view is None:
        return {"error": "progetto sconosciuto"}, 404
    return view


def create(flow: ProjectFlow, body: Any, *, admin: bool, note: Note):
    data = _body(body)
    project_id = str((data or {}).get("projectId") or "").strip()
    detail = "crea " + project_id[:80]
    if not admin:
        note("negato", detail, "solo l'amministratore")
        return {"error": ONLY_ADMIN}, 403
    if data is None:
        note("rifiutato", detail, BAD_BODY)
        return {"error": BAD_BODY}, 400
    try:
        order = flow.create(project_id, data.get("objective") or "")
    except (PolicyError, ContractValidationError) as error:
        note("rifiutato", detail, str(error)[:300])
        return _refused(error)
    note("creato", "progetto " + order.id, "")
    return flow.timeline(order.id), 201


def act(
    flow: ProjectFlow,
    project_id: str,
    action: str,
    body: Any,
    *,
    admin: bool,
    panel: bool,
    note: Note,
):
    """`documents`, `advance`, `fail` (amministratore) e `approve` (solo dalla plancia)."""
    detail = action + " " + project_id[:80]
    if action == "approve" and not panel:
        note("negato", detail, "fuori dal pannello")
        return {"error": ONLY_PANEL}, 403
    if not admin:
        note("negato", detail, "solo l'amministratore")
        return {"error": ONLY_ADMIN}, 403
    if flow.timeline(project_id) is None:
        return {"error": "progetto sconosciuto"}, 404
    data = _body(body)
    if data is None:
        note("rifiutato", detail, BAD_BODY)
        return {"error": BAD_BODY}, 400
    body = data
    try:
        if action == "documents":
            item = flow.propose(project_id, body.get("gate") or "", body.get("text") or "")
            note("proposto", detail + " " + item.id, "")
            return {"itemId": item.id, "hash": item.resource_hash, **_view(flow, project_id)}
        if action == "approve":
            flow.approve(project_id, body.get("itemId") or "")
            note("approvato", detail + " " + str(body.get("itemId") or "")[:120], "")
        elif action == "advance":
            flow.advance(
                project_id,
                body.get("target") or "",
                evidence=_texts(body.get("evidence")),
                reviews=_texts(body.get("reviews")),
                reason=str(body.get("reason") or ""),
            )
            note("avanzato", detail + " -> " + str(body.get("target") or "")[:40], "")
        elif action == "fail":
            flow.fail(project_id, body.get("reason") or "")
            note("fallito", detail, str(body.get("reason") or "")[:300])
        else:
            return {"error": "azione sconosciuta"}, 404
    except (PolicyError, ContractValidationError, ContractConflict) as error:
        note("rifiutato", detail, str(error)[:300])
        return _refused(error)
    return _view(flow, project_id)


def _view(flow: ProjectFlow, project_id: str) -> dict[str, Any]:
    return flow.timeline(project_id) or {}
