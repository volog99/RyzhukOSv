"""Verifica, approvazione, promozione e rollback del Live Workspace (SPEC 003 §4.7-§4.9, §6).

Funzioni con il Workspace come primo argomento: `LiveWorkspace` le espone come metodi
(`verify`, `approve`, `promote`, `rollback`). Separate da `weave_live.py` in S10b, senza
cambiare il comportamento.
"""

from __future__ import annotations

import json
import uuid
from typing import TYPE_CHECKING, Mapping

from . import weave_live_leases as leases
from .weave_live_fs import LiveError
from .weave_live_rules import (
    APPROVED,
    CONFLICT,
    PROMOTED,
    RECONCILED,
    REJECTED,
    STALE,
    VERIFIED,
    _hidden,
    touched_symbols,
)
from .weave_live_verify import run_in_view

if TYPE_CHECKING:
    from .weave_live import LiveWorkspace


# ---- verifica (§4.7; SPEC 002 §12.5 e §12.6) -----------------------------------
def verify(ws: "LiveWorkspace", agent: dict, transaction_id: str) -> dict:
    """Esegue i controlli sul candidato esatto e firma le prove: chi propone non attesta nulla.

    I controlli sono comandi: serve anche il permesso `comandi`, e chi ha proposto non li
    avvia (il suo codice girerebbe con i suoi stessi permessi). Limiti dichiarati fino
    all'isolamento di S16a: i comandi girano come l'utente del PC, in una cartella temporanea
    ma senza recinto sul resto del disco, senza quota di spazio e senza rete bloccata; contano
    il tempo massimo del controllo e il log tagliato a 20 KB.
    """
    ws._allow(agent, f"verifica {transaction_id}")
    p = ws.proposal(transaction_id)
    if p["agent_id"] == agent.get("id", ""):
        raise LiveError("POLICY_DENIED", "Chi propone non avvia i controlli della sua modifica")
    ws._allow(agent, f"controlli di {transaction_id}", "comandi")
    if p["state"] not in (RECONCILED, VERIFIED):
        code = "CONFLICT_UNRESOLVED" if p["state"] == CONFLICT else "HEAD_MOVED"
        raise LiveError(
            code,
            f"Proposta in stato {p['state']}: serve una riconciliazione",
            retryable=p["state"] == STALE,
        )
    if ws.head(p["project_id"]) != p["candidate_head"]:
        raise LiveError(
            "HEAD_MOVED", "La testa si e' mossa: serve ricostruire il candidato", retryable=True
        )
    candidate = p["candidate"] or {}
    with ws._tx() as conn:
        spec_hash = ws._spec_hash(conn, p["project_id"], p["spec_id"])
    files = ws._files(candidate)  # rilegge ogni blob e ne controlla l'impronta
    outcomes = [("integrity", True, "tutti i contenuti presenti e con l'impronta giusta")]
    for name in p["tests"]:
        visible = {
            p: v for p, v in files.items() if not _hidden(p)
        }  # i controlli non vedono segreti
        ok, log = run_in_view(ws._gates[name], visible, ws._runner)
        outcomes.append((name, ok, log))
    logs = [ws.blobs.put(log.encode("utf-8")[:20_000]) for _, _, log in outcomes]
    failed = [name for name, ok, _ in outcomes if not ok]
    if failed:
        moved = {"state": REJECTED, "code": "GATE_FAILED",
                 "detail": "controlli non superati: " + ", ".join(failed)}  # fmt: skip
    else:
        moved = {"state": VERIFIED, "code": "", "detail": ""}
    # Prove e stato si scrivono solo se la proposta e' ancora quella controllata.
    with ws._tx() as conn:
        if not ws._move(conn, p, spec_hash=spec_hash, **moved):
            done = False
        else:
            done = True
            conn.execute("DELETE FROM receipts WHERE transaction_id=?", (transaction_id,))
            for (name, ok, _), log_sha in zip(outcomes, logs):
                conn.execute(
                    "INSERT INTO receipts VALUES (?,?,?,?,?,?,?,?,?)",
                    ("rc-" + uuid.uuid4().hex[:12], transaction_id, p["candidate_hash"],
                     spec_hash, name, int(ok), "gateway", log_sha, ws._clock()),
                )  # fmt: skip
    if not done:
        return ws._superseded(transaction_id, receipts=ws.receipts(transaction_id))
    ws._notify("proposal.verified", transaction_id=transaction_id, failed=failed)
    return {
        **ws._summary(transaction_id),
        "status": "REJECTED" if failed else "VERIFIED",
        "receipts": ws.receipts(transaction_id),
    }


# ---- approvazione e promozione (§4.8, §4.9, §6) -----------------------------------
def approve(ws: "LiveWorkspace", agent: dict, transaction_id: str, approved_by: str) -> dict:
    ws._allow(agent, f"approva {transaction_id}")
    by = str(approved_by or "").strip()
    p = ws.proposal(transaction_id)
    if p["state"] != VERIFIED:
        raise LiveError(
            "APPROVAL_REQUIRED", f"Si approva solo dopo la verifica (ora: {p['state']})"
        )
    if not by or by == p["agent_id"]:
        raise LiveError("APPROVAL_REQUIRED", "Chi propone non puo' approvare la propria modifica")
    # cio' che si approva e' letto prima del sì
    seen = {k: p[k] for k in ("transaction_id", "state", "candidate_hash")}
    if ws._approval_check is None or ws._approval_check(p, by) is not True:
        raise LiveError("APPROVAL_REQUIRED", "L'approvazione non e' stata concessa")
    with ws._tx() as conn:  # il sì vale solo per il candidato che e' stato mostrato
        if not ws._move(conn, seen, state=APPROVED, approved_by=by):
            raise LiveError(
                "APPROVAL_REQUIRED",
                "La proposta e' cambiata durante l'approvazione: va riapprovata",
                retryable=True,
            )
    ws._notify("proposal.approved", transaction_id=transaction_id, by=by)
    return ws._summary(transaction_id)


def promote(
    ws: "LiveWorkspace", agent: dict, transaction_id: str, expected_head: str | None = None
) -> dict:
    """Cambia la testa con un CAS: una sola decisione per testa attesa; chi perde ricostruisce (WS-03)."""
    ws._allow(agent, f"promuove {transaction_id}")
    p = ws.proposal(transaction_id)
    candidate = p["candidate"] or {}
    for entry in candidate.values():
        if not ws.blobs.has(entry["sha256"]):
            raise LiveError(
                "BLOB_MISSING", "Un contenuto del candidato manca dal disco: nessuna promozione"
            )
    # Le funzioni toccate si leggono qui, fuori dalla transazione di scrittura (ast e' lento).
    touched = ws._touched(p)
    seen_hash = p["candidate_hash"]
    ws._fault("before_commit")
    failure: LiveError | None = None
    result: dict | None = None
    with ws._tx() as conn:
        p = ws.proposal(transaction_id)
        done = conn.execute(
            "SELECT * FROM promotions WHERE transaction_id=?", (transaction_id,)
        ).fetchone()
        if done is not None:  # stessa richiesta due volte: nessun secondo commit
            return {
                "promotion_id": done["promotion_id"],
                "head": done["to_revision"],
                "replayed": True,
            }
        failure = ws._promotion_problem(conn, p, expected_head, seen_hash, touched)
        if failure is None:
            promotion_id = "pr-" + uuid.uuid4().hex[:12]
            old = conn.execute(
                "SELECT head FROM projects WHERE project_id=?", (p["project_id"],)
            ).fetchone()["head"]
            receipts = [
                r["receipt_id"]
                for r in conn.execute(
                    "SELECT receipt_id FROM receipts WHERE transaction_id=?", (transaction_id,)
                )
            ]
            conn.execute(
                "INSERT INTO promotions(promotion_id, project_id, kind, from_revision, to_revision, transaction_id,"
                " decided_by, receipts, reason, at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (promotion_id, p["project_id"], "promote", old, p["candidate_hash"], transaction_id,
                 p["approved_by"] or "", json.dumps(receipts), p["intent"], ws._clock()),
            )  # fmt: skip
            conn.execute(
                "UPDATE projects SET head=? WHERE project_id=?",
                (p["candidate_hash"], p["project_id"]),
            )
            ws._set(conn, transaction_id, PROMOTED)
            paths = sorted(p["writes"])
            ws._emit(conn, p["project_id"], "head.promoted", f"{transaction_id}:head.promoted",
                       {"promotion_id": promotion_id, "transaction_id": transaction_id, "from": old, "to": p["candidate_hash"], "paths": paths, "agent": p["agent_id"]})  # fmt: skip
            result = {
                "promotion_id": promotion_id,
                "head": p["candidate_hash"],
                "replayed": False,
            }
            ws._fault("in_transaction")  # un arresto qui annulla tutto: nessuna testa a meta'
        else:  # solo un'approvata diventa vecchia: annullate e respinte restano come sono
            conn.execute(
                "UPDATE proposals SET state=?, code=?, detail=? WHERE transaction_id=? AND state=?",
                (STALE, failure.code, failure.message, transaction_id, APPROVED),
            )
    if failure is not None:
        raise failure
    ws._fault("after_commit")
    ws._notify("head.promoted", **(result or {}))
    return result or {}


def _promotion_problem(
    ws: "LiveWorkspace",
    conn,
    p: dict,
    expected_head: str | None,
    seen_hash: str | None,
    touched: Mapping[str, set[str] | None],
) -> LiveError | None:
    if p["state"] != APPROVED:
        return LiveError("APPROVAL_REQUIRED", f"Serve l'approvazione (stato: {p['state']})")
    if p["candidate_hash"] != seen_hash:  # le funzioni toccate sono di quel candidato
        return LiveError(
            "APPROVAL_REQUIRED",
            "Il candidato e' cambiato durante la promozione: va riverificato e riapprovato",
            retryable=True,
        )
    head = conn.execute(
        "SELECT head FROM projects WHERE project_id=?", (p["project_id"],)
    ).fetchone()["head"]
    if head != (expected_head or p["candidate_head"]) or head != p["candidate_head"]:
        return LiveError(
            "HEAD_MOVED",
            "La testa e' cambiata: si ricostruisce e si riverifica",
            retryable=True,
            details={"head": head},
        )
    if p["spec_id"] and ws._spec_hash(conn, p["project_id"], p["spec_id"]) != p["spec_hash"]:
        return LiveError(
            "SPEC_STALE",
            "Lo SPEC e' cambiato dopo i test: le prove non valgono piu'",
            retryable=True,
        )
    rows = conn.execute(
        "SELECT * FROM receipts WHERE transaction_id=?", (p["transaction_id"],)
    ).fetchall()
    wanted = {"integrity", *p["tests"]}
    good = {r["gate"] for r in rows if r["passed"] and r["candidate_hash"] == p["candidate_hash"] and r["spec_hash"] == p["spec_hash"] and r["executor"] == "gateway"}  # fmt: skip
    if not wanted <= good:
        return LiveError(
            "RECEIPT_MISMATCH",
            "Le prove non sono del candidato esatto: da rifare",
            retryable=True,
        )
    try:
        for item in p["claims"]:
            leases.check(conn, item["claim_id"], p["agent_id"], item["fencing_token"], ws._clock())
        for path in p["writes"]:
            symbols = touched.get(path)
            holder = leases.foreign_exclusive(
                conn, p["project_id"], path, p["agent_id"], ws._clock(), symbols
            )
            if holder:
                return LiveError(
                    "FENCING_REJECTED",
                    f"«{path}» e' in modifica esclusiva di {holder}",
                    retryable=True,
                )
    except LiveError as error:
        return error
    return None


def _touched(ws: "LiveWorkspace", p: dict) -> dict[str, set[str] | None]:
    """Per ogni file scritto, le funzioni che il candidato cambia rispetto alla sua testa."""
    before = ws.manifest(p["project_id"], p["candidate_head"])
    after = p["candidate"] or {}

    def data(manifest: Mapping[str, Mapping], path: str) -> bytes | None:
        entry = manifest.get(path)
        if entry is None or not ws.blobs.has(entry["sha256"]):
            return None  # senza contenuto si considera toccato tutto il file
        return ws.blobs.get(entry["sha256"])

    return {
        path: touched_symbols(path, data(before, path), data(after, path)) for path in p["writes"]
    }


def rollback(
    ws: "LiveWorkspace",
    agent: dict,
    project_id: str,
    to_revision: str,
    approved_by: str,
    expected_head: str | None = None,
    reason: str = "",
) -> dict:
    """Nuova promozione verso uno snapshot passato (WS-10): lo storico e il registro restano."""
    ws._allow(agent, f"rollback di {project_id} a {to_revision}")
    by = str(approved_by or "").strip()
    if not by or by == agent.get("id", ""):
        raise LiveError(
            "APPROVAL_REQUIRED", "Il rollback richiede un'approvazione di un'altra persona"
        )
    subject = {"kind": "rollback", "project_id": project_id, "to_revision": to_revision}
    if ws._approval_check is None or ws._approval_check(subject, by) is not True:
        raise LiveError("APPROVAL_REQUIRED", "L'approvazione non e' stata concessa")
    target = ws.manifest(project_id, to_revision)
    if to_revision not in ws._past_heads(project_id):
        raise LiveError(
            "POLICY_DENIED", "Si torna solo a una revisione che e' stata la testa del progetto"
        )
    for entry in target.values():
        if not ws.blobs.has(entry["sha256"]):
            raise LiveError("BLOB_MISSING", "Lo snapshot richiesto non e' piu' completo sul disco")
    with ws._tx() as conn:
        old = conn.execute(
            "SELECT head FROM projects WHERE project_id=?", (project_id,)
        ).fetchone()["head"]
        if expected_head is not None and expected_head != old:
            raise LiveError(
                "HEAD_MOVED", "La testa e' cambiata", retryable=True, details={"head": old}
            )
        if old == to_revision:
            raise LiveError("POLICY_DENIED", "Il progetto e' gia' a questa revisione")
        promotion_id = "pr-" + uuid.uuid4().hex[:12]
        conn.execute(
            "INSERT INTO promotions(promotion_id, project_id, kind, from_revision, to_revision, transaction_id,"
            " decided_by, receipts, reason, at) VALUES (?,?,?,?,?,NULL,?,?,?,?)",
            (
                promotion_id,
                project_id,
                "rollback",
                old,
                to_revision,
                by,
                "[]",
                reason or "rollback",
                ws._clock(),
            ),
        )
        conn.execute("UPDATE projects SET head=? WHERE project_id=?", (to_revision, project_id))
        ws._emit(
            conn,
            project_id,
            "head.rolled_back",
            f"{promotion_id}:head.rolled_back",
            {"promotion_id": promotion_id, "from": old, "to": to_revision},
        )
    ws._notify("head.rolled_back", promotion_id=promotion_id)
    return {"promotion_id": promotion_id, "head": to_revision}
