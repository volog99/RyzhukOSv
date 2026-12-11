"""Rotte dell'archivio dei progetti (tappa PG2): la logica sta qui, `server.py` collega.

Permessi: tutte solo dell'amministratore. L'elenco mostra percorsi del PC, l'aggiunta
sceglie una cartella del disco e «Riprendi» cambia `cartella_progetto`, cioe' cosa leggono
chat, indice e riquadro dei file (stessa linea di `/api/fs/*` e della PR #88).
Ogni scrittura, riuscita o negata, finisce nel registro delle azioni (`note`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable

from ryzhuk_os.project_intelligence.contracts import ProjectIntelligenceError
from ryzhuk_os.project_intelligence.service import ProjectIntelligenceService

__all__ = ["ONLY_ADMIN", "add", "archive", "listing", "resume"]

ONLY_ADMIN = "Solo l'amministratore gestisce l'archivio dei progetti (cartelle del PC)."
BAD_BODY = "Richiesta non valida: serve un oggetto JSON con 'root' testo."
NOTICE = "Da ora chat, indice e riquadro dei file leggono la cartella di questo progetto: "
_STATUS = {"PI_FORBIDDEN": 403, "PI_CONFLICT": 409, "PI_NOT_FOUND": 404}

# note(outcome, detail, why): scrive nel registro delle azioni (Store.note_action).
Note = Callable[[str, str, str], Any]


def _refused(error: ProjectIntelligenceError) -> tuple[dict, int]:
    return {"error": str(error)}, _STATUS.get(error.code, 400)


def listing(service: ProjectIntelligenceService, archived: bool, *, admin: bool):
    if not admin:
        return {"error": ONLY_ADMIN}, 403
    return {"projects": service.projects(include_archived=archived)}


def add(
    service: ProjectIntelligenceService,
    body: Any,
    *,
    admin: bool,
    forbidden: Iterable[Path],
    note: Note,
):
    if not admin:
        note("negato", "aggiungi cartella", "solo l'amministratore")
        return {"error": ONLY_ADMIN}, 403
    root = body.get("root") if isinstance(body, dict) else None
    name = body.get("name", "") if isinstance(body, dict) else ""
    if not isinstance(root, str) or not isinstance(name, str):
        note("rifiutato", "aggiungi cartella", BAD_BODY)
        return {"error": BAD_BODY}, 400
    try:
        card = service.add_folder(root, name, forbidden=forbidden)
    except ProjectIntelligenceError as error:
        note("rifiutato", "aggiungi " + root[:200], str(error))
        return _refused(error)
    note("aggiunto", "progetto " + card["projectId"], "")
    return {"project": card}, 201


def resume(
    service: ProjectIntelligenceService,
    project_id: str,
    *,
    admin: bool,
    set_folder: Callable[[str], Any],
    work_order: Callable[[str], Any],
    note: Note,
):
    detail = "riprendi " + project_id[:80]
    if not admin:
        note("negato", detail, "solo l'amministratore")
        return {"error": ONLY_ADMIN}, 403
    try:
        card = service.resume(project_id)
    except ProjectIntelligenceError as error:
        note("rifiutato", detail, str(error))
        return _refused(error)
    set_folder(card["root"])
    note("ripreso", detail, "")
    return {"project": card, "notice": NOTICE + card["root"], "workOrder": work_order(project_id)}


def archive(service: ProjectIntelligenceService, project_id: str, *, admin: bool, note: Note):
    detail = "archivia " + project_id[:80]
    if not admin:
        note("negato", detail, "solo l'amministratore")
        return {"error": ONLY_ADMIN}, 403
    try:
        card = service.archive(project_id)
    except ProjectIntelligenceError as error:
        note("rifiutato", detail, str(error))
        return _refused(error)
    note("archiviato", detail, "")
    return {"project": card}
