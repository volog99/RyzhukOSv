"""Proposta, riconciliazione e ritiro di una transazione del Live Workspace (SPEC 003 §4.4-§4.6).

Funzioni con il Workspace come primo argomento: `LiveWorkspace` le espone come metodi
(`propose`, `cancel`, `reconcile`). Separate da `weave_live.py` in S10b, senza cambiare il
comportamento.
"""

from __future__ import annotations

import ast
import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Iterable, Mapping

from . import weave_live_leases as leases
from .weave_gateway import WeaveConflict, merge_disjoint
from .weave_live_fs import LiveError, check_collisions, normalize_path, sha256_hex
from .weave_live_rules import (
    CANCELLED,
    CONFLICT,
    PROMOTED,
    PROPOSED,
    RECONCILED,
    REJECTED,
    _apply,
    _changed_functions,
    _entry,
    _serial,
    _write_problem,
    manifest_json,
    revision_id,
)
from .weave_rules import REGIME_DOCUMENT, REGIME_SYMBOLS, file_regime, policy_gates

if TYPE_CHECKING:
    from .weave_live import LiveWorkspace


# ---- proposta e preflight (§4.4, §4.5) ------------------------------------
def propose(
    ws: "LiveWorkspace",
    agent: dict,
    project_id: str,
    *,
    task_id: str,
    base_revision: str,
    intent: str,
    writes: Mapping[str, bytes | None],
    idempotency_key: str,
    reads: Iterable[str] = (),
    tests: Iterable[str] = (),
    spec_id: str = "",
    claims: Iterable[Mapping] = (),
    executable: Iterable[str] = (),
    expected_spec_hash: str = "",
) -> dict:
    """`expected_spec_hash`: la SPEC registrata deve essere ancora questa (stessa transazione)."""
    ws._allow(agent, f"propone modifiche su {project_id}")
    owner = agent.get("id", "")
    for label, value in (
        ("compito", task_id),
        ("intento", intent),
        ("chiave di idempotenza", idempotency_key),
    ):
        if not isinstance(value, str) or not value.strip():
            raise LiveError("POLICY_DENIED", f"Manca il campo obbligatorio: {label}")
    if not writes:
        raise LiveError("POLICY_DENIED", "La proposta non cambia nessun file")
    base = ws.manifest(project_id, base_revision)  # STALE_BASE se la base non esiste
    tests = list(tests)
    unknown = [name for name in tests if name not in ws._gates]
    if unknown:
        raise LiveError(
            "POLICY_DENIED",
            "Controlli non ammessi: " + ", ".join(unknown),
            details={"unknown": unknown},
        )
    exec_set = {normalize_path(p) for p in executable}
    clean: dict[str, bytes | None] = {}
    for raw, data in writes.items():
        path = normalize_path(raw)
        reason = _write_problem(path, data)
        if reason:
            raise LiveError("POLICY_DENIED", f"{path}: {reason}", details={"path": path})
        clean[path] = None if data is None else bytes(data)
    check_collisions(list(clean), base)
    entries: dict[str, dict | None] = {}
    gates: set[str] = set()
    for path, data in clean.items():
        if data is None:
            entries[path] = None
        else:
            entries[path] = _entry(data, path in exec_set or bool(base.get(path, {}).get("exec")))
        gates.update(
            policy_gates(
                SimpleNamespace(
                    file=path,
                    payload=(data or b"").decode("utf-8", "replace")
                    if path.endswith(".py")
                    else "",
                ),
                "",
            )
        )
        if _serial(path):
            gates.add("serial:strong-gates")
    fingerprint = sha256_hex(
        json.dumps([base_revision, entries, tests, spec_id], sort_keys=True).encode("utf-8")
    )
    tid = "tx-" + sha256_hex(f"{project_id}\0{owner}\0{idempotency_key}".encode("utf-8"))[:16]
    for data in clean.values():
        if data is not None:
            ws.blobs.put(data)  # blob immutabili prima della proposta (§6.1)
    ws._fault("after_blobs")
    with ws._tx() as conn:
        existing = conn.execute(
            "SELECT fingerprint FROM proposals WHERE transaction_id=?", (tid,)
        ).fetchone()
        if existing is not None:
            if existing["fingerprint"] != fingerprint:
                raise LiveError(
                    "POLICY_DENIED",
                    "La chiave di idempotenza e' gia' usata per un'altra proposta",
                )
            return ws._summary(tid)
        spec_hash = ws._spec_hash(conn, project_id, spec_id)
        if expected_spec_hash and spec_hash != expected_spec_hash:
            raise LiveError(
                "SPEC_STALE", "Lo SPEC e' cambiato: la proposta va rifatta", retryable=True
            )
        claim_list = [
            {"claim_id": c["claim_id"], "fencing_token": int(c["fencing_token"])} for c in claims
        ]
        for item in claim_list:
            leases.check(conn, item["claim_id"], owner, item["fencing_token"], ws._clock())
        conn.execute(
            "INSERT INTO proposals(transaction_id, project_id, agent_id, task_id, base_revision, spec_id, spec_hash,"
            " intent, idem_key, fingerprint, writes, reads, tests, claims, required_gates, state, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (tid, project_id, owner, task_id, base_revision, spec_id, spec_hash, intent, idempotency_key, fingerprint,
             json.dumps(entries, sort_keys=True), json.dumps(sorted(str(r) for r in reads)), json.dumps(tests),
             json.dumps(claim_list), json.dumps(sorted(gates)), PROPOSED, ws._clock()),
        )  # fmt: skip
        ws._emit(
            conn,
            project_id,
            "proposal.created",
            f"{tid}:created",
            {"transaction_id": tid, "agent": owner, "paths": sorted(clean)},
        )
    ws._notify("proposal.created", transaction_id=tid)
    return ws._summary(tid)


def cancel(ws: "LiveWorkspace", agent: dict, transaction_id: str) -> dict:
    """Solo chi ha proposto ritira la propria proposta."""
    ws._allow(agent, f"annulla {transaction_id}")
    with ws._tx() as conn:
        p = ws.proposal(transaction_id)
        if p["agent_id"] != agent.get("id", ""):
            raise LiveError("POLICY_DENIED", "Annulla una proposta solo chi l'ha fatta")
        if p["state"] == PROMOTED:
            raise LiveError(
                "POLICY_DENIED", "La modifica e' gia' promossa: si annulla con un rollback"
            )
        ws._set(conn, transaction_id, CANCELLED, "CANCELLED", "annullata")
    return ws._summary(transaction_id)


# ---- riconciliazione (§4.6, §5) ----------------------------------------------
def reconcile(ws: "LiveWorkspace", agent: dict, transaction_id: str) -> dict:
    """Ricostruisce il candidato sulla testa piu' recente. Mai una sovrascrittura silenziosa (WS-02)."""
    ws._allow(agent, f"riconcilia {transaction_id}")
    p = ws.proposal(transaction_id)
    if p["state"] in (PROMOTED, CANCELLED, REJECTED):
        raise LiveError("POLICY_DENIED", f"Proposta in stato {p['state']}: non si riconcilia")
    project = p["project_id"]
    head = ws.head(project)
    base, current = ws.manifest(project, p["base_revision"]), ws.manifest(project, head)
    candidate = dict(current)
    merged: list[str] = []
    conflict: tuple[str, LiveError] | None = None
    for path, entry in p["writes"].items():
        b, h = base.get(path), current.get(path)
        wanted = None if entry is None else entry["sha256"]
        if (h or {}).get("sha256") == wanted:
            continue  # gia' cosi' in testa
        if (h or {}).get("sha256") == (b or {}).get("sha256"):
            _apply(candidate, path, entry)
            continue
        try:
            result = ws._compose(path, b, h, entry)
        except LiveError as error:
            conflict = (path, error)
            break
        _apply(candidate, path, result)
        merged.append(path)
    if conflict is None:
        check_collisions(list(candidate))
    chash = revision_id(candidate)
    ws._fault("reconcile_ready")
    # Le scritture valgono solo se nessuno ha cambiato la proposta nel frattempo.
    with ws._tx() as conn:
        if conflict is not None:
            done = ws._move(
                conn, p, state=CONFLICT, code=conflict[1].code, detail=conflict[1].message
            )
        elif candidate == current:
            done = ws._move(
                conn,
                p,
                state=REJECTED,
                code="NO_CHANGE",
                detail="la modifica non cambia nulla rispetto alla testa",
            )
        else:
            spec_hash = ws._spec_hash(conn, project, p["spec_id"])  # lo SPEC di adesso
            done = ws._move(conn, p, state=RECONCILED, code="", detail="",
                              candidate=manifest_json(candidate), candidate_hash=chash,
                              candidate_head=head, approved_by=None, spec_hash=spec_hash)  # fmt: skip
            if done:
                conn.execute(
                    "INSERT OR IGNORE INTO revisions VALUES (?,?)",
                    (chash, manifest_json(candidate)),
                )
    if not done:
        return ws._superseded(transaction_id)
    if conflict is not None:
        ws._notify("proposal.conflict", transaction_id=transaction_id, path=conflict[0])
        return {
            **ws._summary(transaction_id),
            "status": "CONFLICT",
            "path": conflict[0],
            "human_decision_required": True,
        }
    if candidate == current:
        return {**ws._summary(transaction_id), "status": "NO_CHANGE"}
    ws._notify("proposal.reconciled", transaction_id=transaction_id, candidate_hash=chash)
    return {
        **ws._summary(transaction_id),
        "status": "CANDIDATE",
        "merged": merged,
        "head": head,
    }


def _compose(ws, path: str, base: dict | None, head: dict | None, wanted: dict | None) -> dict:
    """Stesso file cambiato in testa: fonde solo cio' che e' provabilmente separato, altrimenti conflitto."""

    def conflict(why: str) -> LiveError:
        return LiveError("CONFLICT_UNRESOLVED", f"{path}: {why}", details={"path": path})

    if base is None or head is None or wanted is None:
        raise conflict("creato o cancellato da una delle due parti: serve una decisione")
    if _serial(path):
        raise conflict(
            "file seriale (migrazioni, lockfile, infrastruttura): niente fusione automatica"
        )
    regime = file_regime(path)
    if regime not in (REGIME_SYMBOLS, REGIME_DOCUMENT):
        raise conflict(
            "file binario o senza analizzatore: niente fusione, serve rigenerare o un lock"
        )
    try:
        texts = [ws.blobs.get(e["sha256"]).decode("utf-8") for e in (base, head, wanted)]
    except UnicodeDecodeError:
        raise conflict("il file non e' testo") from None
    if regime == REGIME_SYMBOLS:
        theirs, mine = (
            _changed_functions(texts[0], texts[1]),
            _changed_functions(texts[0], texts[2]),
        )
        if theirs is None or mine is None:
            raise conflict("il file non si legge come codice: serve una decisione")
        if theirs & mine:
            raise conflict("la stessa funzione e' cambiata da entrambi: serve mediazione")
    try:
        text = merge_disjoint(*texts)
    except WeaveConflict:
        raise conflict("le due modifiche si toccano: serve mediazione") from None
    if regime == REGIME_SYMBOLS:
        try:
            ast.parse(text)
        except (SyntaxError, ValueError):
            raise conflict("la fusione non e' codice valido") from None
    data = text.encode("utf-8")
    ws.blobs.put(data)
    return _entry(data, bool(head["exec"]))
