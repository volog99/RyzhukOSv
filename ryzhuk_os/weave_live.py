"""Live Workspace: un progetto, piu' agenti, una sola testa (SPEC Weave 003 §1-7, §9-10).

Autorita': un manifesto per revisione, un puntatore `head` in SQLite (WAL) e blob
immutabili per SHA-256. Nessun agente scrive la testa: propone (`propose`), il
gateway riconcilia (`reconcile`), fa girare i controlli e firma le prove (`verify`),
una persona approva (`approve`) e `promote` cambia la testa con un compare-and-swap
in una sola transazione, insieme alla decisione e all'evento in uscita (outbox).
La cartella di lavoro e' una proiezione (`project`), mai l'autorita'.

Ogni azione passa dal `Gate` (permesso `weave_scrittura`, che scrive nel registro
delle azioni). Il pezzo che Weave v0.7.1 non copre (testa, CAS, lease, outbox,
rollback) e' qui; per fondere due modifiche allo stesso file si usa
`weave_gateway.merge_disjoint`. Fuori da qui: le rotte API (S10b) e la fusione
semantica (S09). Non-obiettivi §11: niente editing carattere per carattere, niente
overlay del filesystem, niente piu' leader.

Nessun codice copiato. Letti per l'idea: weave-crdt `anchor.rs` e `identity.rs` (Apache-2.0,
CRDT per entita': non serve a una testa unica) e wit `lock.ts` (MIT, un wrapper di CLI: del
lease resta solo l'idea del TTL). Nessuna voce in THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import ast
import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Iterable, Mapping

from . import weave_live_leases as leases
from .gate import Denied
from .weave_gateway import WeaveConflict, merge_disjoint
from .weave_live_fs import (
    MAX_FILE_BYTES,
    BlobStore,
    LiveError,
    check_collisions,
    claim_view_dir,
    confine_import,
    confine_view,
    materialize,
    normalize_path,
    scan_directory,
    sha256_hex,
)
from .weave_live_rules import (
    _apply,
    _changed_functions,
    _entry,
    _hidden,
    _manifest_from,
    _serial,
    _write_problem,
    manifest_json,
    revision_id,
    touched_symbols,
)
from .weave_live_verify import GateCommand, Runner, run_in_view, subprocess_runner
from .weave_rules import REGIME_DOCUMENT, REGIME_SYMBOLS, file_regime, policy_gates

CAPABILITY = "weave_scrittura"
MAX_TTL = 3600.0
MAX_SPEC_BYTES = 500_000

# Stati di una proposta: accettata (APPROVED) non e' promossa (PROMOTED), §3.
PROPOSED, RECONCILED, VERIFIED, APPROVED, PROMOTED = (
    "PROPOSED", "RECONCILED", "VERIFIED", "APPROVED", "PROMOTED",
)  # fmt: skip
CONFLICT, STALE, REJECTED, CANCELLED = "CONFLICT", "STALE", "REJECTED", "CANCELLED"
DROPPED = (REJECTED, CANCELLED)

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (project_id TEXT PRIMARY KEY, head TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS revisions (revision_id TEXT PRIMARY KEY, manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS promotions (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, promotion_id TEXT UNIQUE NOT NULL, project_id TEXT NOT NULL,
  kind TEXT NOT NULL, from_revision TEXT NOT NULL, to_revision TEXT NOT NULL,
  transaction_id TEXT UNIQUE, decided_by TEXT NOT NULL, receipts TEXT NOT NULL, reason TEXT NOT NULL,
  at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS proposals (
  transaction_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, agent_id TEXT NOT NULL, task_id TEXT NOT NULL,
  base_revision TEXT NOT NULL, spec_id TEXT NOT NULL, spec_hash TEXT NOT NULL, intent TEXT NOT NULL,
  idem_key TEXT NOT NULL, fingerprint TEXT NOT NULL, writes TEXT NOT NULL, reads TEXT NOT NULL,
  tests TEXT NOT NULL, claims TEXT NOT NULL, required_gates TEXT NOT NULL, state TEXT NOT NULL,
  code TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '', candidate TEXT, candidate_hash TEXT,
  candidate_head TEXT, approved_by TEXT, created_at REAL NOT NULL, UNIQUE (project_id, agent_id, idem_key));
CREATE TABLE IF NOT EXISTS receipts (
  receipt_id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL, candidate_hash TEXT NOT NULL,
  spec_hash TEXT NOT NULL, gate TEXT NOT NULL, passed INTEGER NOT NULL, executor TEXT NOT NULL,
  log_sha TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL, project_id TEXT NOT NULL,
  kind TEXT NOT NULL, payload TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS specs (
  project_id TEXT NOT NULL, spec_id TEXT NOT NULL, revision INTEGER NOT NULL, spec_hash TEXT NOT NULL,
  PRIMARY KEY (project_id, spec_id));
CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, agent_id TEXT NOT NULL, task_id TEXT NOT NULL,
  head_revision TEXT NOT NULL, opened_at REAL NOT NULL);
"""


class _Rows(list):
    """Righe gia' lette, con la stessa forma di un cursore."""

    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


class LiveWorkspace:
    """Il gateway di un host autorevole: un database, una cartella di blob, un solo scrittore."""

    def __init__(
        self,
        state_dir: str | Path,
        *,
        gate,
        gates: Mapping[str, GateCommand] | None = None,
        runner: Runner | None = None,
        clock: Callable[[], float] = time.time,
        approval_check: Callable[[dict, str], bool] | None = None,
        on_event: Callable[[dict], None] | None = None,
        fault: Callable[[str], None] | None = None,
        projects_root: str | Path | None = None,
    ) -> None:
        """`projects_root`: la sola cartella da cui `import_directory` legge (vuota = import spento)."""
        self.gate = gate
        self._gates = dict(gates or {})
        self._runner = runner or subprocess_runner
        self._clock = clock
        self._approval_check = approval_check
        self._on_event = on_event
        self._fault = fault or (lambda _point: None)
        self._lock = threading.RLock()
        base = Path(state_dir)
        base.mkdir(parents=True, exist_ok=True)
        self._state_dir = base
        self._projects_root = projects_root or None
        self.views_dir = base / "views"  # le viste degli agenti stanno solo qui
        self.blobs = BlobStore(base / "blobs")
        self._conn = sqlite3.connect(
            base / "live.sqlite3", isolation_level=None, check_same_thread=False, timeout=15
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.executescript(SCHEMA + leases.SCHEMA)
        # Le letture usano una connessione a parte: vedono solo cio' che e' gia' scritto,
        # mai la transazione di un altro thread ancora aperta.
        self._reader = sqlite3.connect(
            base / "live.sqlite3", isolation_level=None, check_same_thread=False, timeout=15
        )
        self._reader.row_factory = sqlite3.Row
        self._read_lock = threading.Lock()
        self.recovery = self.recover()

    def close(self) -> None:
        with self._lock, self._read_lock:
            self._reader.close()
            self._conn.close()

    def _ro(self, sql: str, params: tuple = ()) -> "_Rows":
        with self._read_lock:
            return _Rows(self._reader.execute(sql, params).fetchall())

    # ---- infrastruttura ------------------------------------------------
    @contextmanager
    def _tx(self):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def _allow(self, agent: dict, detail: str, capability: str = CAPABILITY) -> None:
        try:
            self.gate.check(agent, capability, detail)
        except Denied as denied:
            raise LiveError("POLICY_DENIED", str(denied)) from None

    def _emit(self, conn, project_id: str, kind: str, event_id: str, payload: dict) -> None:
        conn.execute(
            "INSERT OR IGNORE INTO outbox(event_id, project_id, kind, payload, at) VALUES (?,?,?,?,?)",
            (event_id, project_id, kind, json.dumps(payload, sort_keys=True), self._clock()),
        )

    def _notify(self, kind: str, **data: object) -> None:
        if self._on_event:
            try:
                self._on_event({"event": kind, **data})
            except Exception:  # noqa: BLE001 - un registro guasto non ferma il lavoro
                pass

    # ---- lettura -------------------------------------------------------
    def head(self, project_id: str) -> str:
        row = self._ro("SELECT head FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if row is None:
            raise LiveError("STALE_BASE", "Progetto sconosciuto")
        return row["head"]

    def manifest(self, project_id: str, revision: str | None = None) -> dict[str, dict]:
        rev = revision or self.head(project_id)
        row = self._ro("SELECT manifest FROM revisions WHERE revision_id=?", (rev,)).fetchone()
        if row is None:
            raise LiveError("STALE_BASE", "Revisione sconosciuta", details={"revision": rev})
        return _manifest_from(row["manifest"])

    def _past_heads(self, project_id: str) -> set[str]:
        """Le revisioni che sono state la testa del progetto: l'iniziale, ogni promozione, l'attuale."""
        heads = {self.head(project_id)}
        for row in self._ro(
            "SELECT from_revision, to_revision FROM promotions WHERE project_id=?", (project_id,)
        ):
            heads.update((row["from_revision"], row["to_revision"]))
        return heads

    def _files(self, manifest: Mapping[str, Mapping]) -> dict[str, tuple[bytes, bool]]:
        return {p: (self.blobs.get(e["sha256"]), bool(e["exec"])) for p, e in manifest.items()}

    def read_file(self, project_id: str, path: str, revision: str | None = None) -> bytes:
        entry = self.manifest(project_id, revision).get(normalize_path(path))
        if entry is None:
            raise LiveError("INVALID_PATH", "Il file non c'e' in questa revisione")
        return self.blobs.get(entry["sha256"])

    def history(self, project_id: str) -> list[dict]:
        rows = self._ro("SELECT * FROM promotions WHERE project_id=? ORDER BY seq", (project_id,))
        return [{k: r[k] for k in r.keys()} for r in rows]

    def proposal(self, transaction_id: str) -> dict:
        row = self._ro(
            "SELECT * FROM proposals WHERE transaction_id=?", (transaction_id,)
        ).fetchone()
        if row is None:
            raise LiveError("STALE_BASE", "Proposta sconosciuta")
        data = {k: row[k] for k in row.keys()}
        for key in ("writes", "reads", "tests", "claims", "required_gates"):
            data[key] = json.loads(data[key])
        data["candidate"] = _manifest_from(data["candidate"]) if data["candidate"] else None
        return data

    def receipts(self, transaction_id: str) -> list[dict]:
        rows = self._ro(
            "SELECT * FROM receipts WHERE transaction_id=? ORDER BY at", (transaction_id,)
        )
        return [{k: r[k] for k in r.keys()} for r in rows]

    # ---- progetto e sessioni (§4.1, §4.2) -------------------------------
    def _create(self, project_id: str, files: Mapping[str, tuple[bytes, bool]]) -> str:
        manifest = {p: _entry(data, ex) for p, (data, ex) in files.items()}
        for _path, (data, _ex) in files.items():
            self.blobs.put(data)
        rev = revision_id(manifest)
        with self._tx() as conn:
            if conn.execute("SELECT 1 FROM projects WHERE project_id=?", (project_id,)).fetchone():
                raise LiveError("POLICY_DENIED", "Il progetto esiste gia'")
            conn.execute(
                "INSERT OR IGNORE INTO revisions VALUES (?,?)", (rev, manifest_json(manifest))
            )
            conn.execute("INSERT INTO projects VALUES (?,?,?)", (project_id, rev, self._clock()))
            self._emit(conn, project_id, "project.created", f"{project_id}:created", {"head": rev})
        return rev

    def create_project(
        self, agent: dict, project_id: str, files: Mapping[str, bytes] | None = None
    ) -> str:
        self._allow(agent, f"crea progetto {project_id}")
        if not isinstance(project_id, str) or not project_id.strip():
            raise LiveError("POLICY_DENIED", "Serve il nome del progetto")
        clean = {normalize_path(p): (bytes(d), False) for p, d in (files or {}).items()}
        check_collisions(list(clean))
        return self._create(project_id, clean)

    def import_directory(self, agent: dict, project_id: str, directory: str | Path) -> str:
        """Solo da una cartella sotto `projects_root`, mai dallo stato del Workspace."""
        self._allow(agent, f"importa cartella in {project_id}")
        target = confine_import(self._projects_root, self._state_dir, directory)
        found = scan_directory(target)  # segreti e dati non entrano mai nel progetto condiviso
        return self._create(project_id, {k: v for k, v in found.items() if not _hidden(k)})

    def open_session(self, agent: dict, project_id: str, task_id: str) -> dict:
        self._allow(agent, f"apre sessione su {project_id}")
        if not str(task_id or "").strip():
            raise LiveError("POLICY_DENIED", "Serve il compito della sessione")
        head = self.head(project_id)
        session_id = "se-" + uuid.uuid4().hex[:12]
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO sessions VALUES (?,?,?,?,?,?)",
                (session_id, project_id, agent.get("id", ""), task_id, head, self._clock()),
            )
        return {
            "session_id": session_id,
            "project_id": project_id,
            "head_revision": head,
            "scopes": ["read", "claim", "propose"],
            "limits": {"max_file_bytes": MAX_FILE_BYTES, "max_ttl_seconds": MAX_TTL},
        }

    def refresh(self, session_id: str) -> dict:
        """Checkpoint prima di agire (§3): la testa nuova e gli eventi dopo l'ultima lettura."""
        row = self._ro("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if row is None:
            raise LiveError("POLICY_DENIED", "Sessione sconosciuta")
        head = self.head(row["project_id"])
        moved = head != row["head_revision"]
        with self._tx() as conn:
            conn.execute(
                "UPDATE sessions SET head_revision=? WHERE session_id=?", (head, session_id)
            )
        return {"head_revision": head, "moved": moved, "previous": row["head_revision"]}

    def view(
        self, agent: dict, project_id: str, dest: str | Path, revision: str | None = None
    ) -> dict:
        """Vista isolata per un agente (§4.2): esclude segreti e dati (regole di accesso per i file sensibili).

        `dest` e' una cartella nuova subito dentro `views_dir` (un nome relativo va li');
        `revision` e' la testa o una revisione gia' stata testa: mai un candidato non promosso.
        """
        self._allow(agent, f"vista di {project_id}")
        target = confine_view(self.views_dir, dest)
        rev = revision or self.head(project_id)
        if rev not in self._past_heads(project_id):
            raise LiveError(
                "POLICY_DENIED",
                "Si vede solo la testa o una revisione gia' promossa del progetto",
                details={"revision": rev},
            )
        manifest = self.manifest(project_id, rev)
        kept = {p: e for p, e in manifest.items() if not _hidden(p)}
        files = self._files(kept)
        base = materialize(files, claim_view_dir(target))
        return {
            "path": str(base),
            "revision": rev,
            "hidden": sorted(set(manifest) - set(kept)),
        }

    def project(self, project_id: str, dest: str | Path) -> list[str]:
        """Proiezione della testa in una cartella (§4.10): derivata, rigenerabile dopo un arresto."""
        manifest = self.manifest(project_id)
        target = Path(dest)
        marker = target / ".weave-projection.json"
        old: list[str] = []
        if marker.is_file():
            try:
                old = [p for p in json.loads(marker.read_text("utf-8")) if p not in manifest]
            except (OSError, ValueError):
                old = []
        base = materialize(self._files(manifest), target)
        for path in old:
            try:
                (base / normalize_path(path)).unlink()
            except (OSError, LiveError):
                pass
        marker.write_text(json.dumps(sorted(manifest)), encoding="utf-8")
        return sorted(manifest)

    # ---- SPEC congelata (WS-08) ------------------------------------------
    def set_spec(self, agent: dict, project_id: str, spec_id: str, text: str) -> dict:
        self._allow(agent, f"aggiorna spec {spec_id}")
        data = str(text or "").encode("utf-8")
        if not str(spec_id or "").strip() or len(data) > MAX_SPEC_BYTES:
            raise LiveError("POLICY_DENIED", "SPEC senza nome o troppo grande")
        digest = "sha256:" + sha256_hex(data)
        self.blobs.put(data)
        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM specs WHERE project_id=? AND spec_id=?", (project_id, spec_id)
            ).fetchone()
            if row is not None and row["spec_hash"] == digest:
                return {"spec_id": spec_id, "revision": row["revision"], "spec_hash": digest}
            revision = (row["revision"] + 1) if row else 1
            conn.execute(
                "INSERT OR REPLACE INTO specs VALUES (?,?,?,?)",
                (project_id, spec_id, revision, digest),
            )
            conn.execute(
                "UPDATE proposals SET state=?, code='SPEC_STALE', detail=? WHERE project_id=? AND spec_id=?"
                " AND state IN (?,?,?)",
                (
                    STALE,
                    "lo SPEC e' cambiato: prove da rifare",
                    project_id,
                    spec_id,
                    RECONCILED,
                    VERIFIED,
                    APPROVED,
                ),
            )
            self._emit(
                conn,
                project_id,
                "spec.changed",
                f"{project_id}:{spec_id}:{revision}",
                {"spec_id": spec_id, "revision": revision},
            )
        return {"spec_id": spec_id, "revision": revision, "spec_hash": digest}

    def _spec_hash(self, conn, project_id: str, spec_id: str) -> str:
        if not spec_id:
            return ""
        row = conn.execute(
            "SELECT spec_hash FROM specs WHERE project_id=? AND spec_id=?", (project_id, spec_id)
        ).fetchone()
        if row is None:
            raise LiveError("SPEC_STALE", "Lo SPEC indicato non e' registrato")
        return row["spec_hash"]

    # ---- claim (§7) ---------------------------------------------------------
    def claim(
        self,
        agent: dict,
        project_id: str,
        resource: str,
        mode: str,
        task_id: str,
        ttl: float = 300.0,
    ) -> dict:
        self._allow(agent, f"claim {mode} su {resource}")
        ttl = min(max(float(ttl), 1.0), MAX_TTL)
        head = self.head(project_id)
        with self._tx() as conn:
            result = leases.grant(
                conn,
                project_id,
                resource,
                agent.get("id", ""),
                mode,
                head,
                task_id,
                ttl,
                self._clock(),
            )
        self._notify("claim.granted", claim=result)
        return result

    def heartbeat(self, agent: dict, claim_id: str, fencing_token: int, ttl: float = 300.0) -> dict:
        self._allow(agent, f"battito del claim {claim_id}")
        with self._tx() as conn:
            return leases.heartbeat(
                conn,
                claim_id,
                agent.get("id", ""),
                fencing_token,
                min(max(float(ttl), 1.0), MAX_TTL),
                self._clock(),
            )

    def release(self, agent: dict, claim_id: str, fencing_token: int) -> dict:
        self._allow(agent, f"rilascia il claim {claim_id}")
        with self._tx() as conn:
            return leases.release(conn, claim_id, agent.get("id", ""), fencing_token, self._clock())

    def reassign(
        self,
        agent: dict,
        claim_id: str,
        new_owner: str,
        ttl: float = 300.0,
        approved_by: str = "",
    ) -> dict:
        """Toglie un claim a chi lo tiene: solo con l'approvazione di una terza persona."""
        by = str(approved_by or "").strip()
        self._allow(agent, f"riassegna il claim {claim_id} a {new_owner} (approva: {by or '-'})")
        new_owner = str(new_owner or "").strip()
        if not new_owner:
            raise LiveError("POLICY_DENIED", "Serve il nuovo proprietario")
        if not by or by in (agent.get("id", ""), new_owner):
            raise LiveError(
                "APPROVAL_REQUIRED", "La riassegnazione richiede l'approvazione di un'altra persona"
            )
        subject = {"kind": "reassign", "claim_id": claim_id, "new_owner": new_owner}
        if self._approval_check is None or self._approval_check(subject, by) is not True:
            raise LiveError("APPROVAL_REQUIRED", "L'approvazione non e' stata concessa")
        with self._tx() as conn:
            result = leases.reassign(
                conn, claim_id, new_owner, min(max(float(ttl), 1.0), MAX_TTL), self._clock()
            )
        self._notify("claim.reassigned", claim=result)
        return result

    def claims(self, project_id: str) -> list[dict]:
        with self._tx() as conn:
            return leases.listing(conn, project_id, self._clock())

    # ---- proposta e preflight (§4.4, §4.5) ------------------------------------
    def propose(
        self,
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
    ) -> dict:
        self._allow(agent, f"propone modifiche su {project_id}")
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
        base = self.manifest(project_id, base_revision)  # STALE_BASE se la base non esiste
        tests = list(tests)
        unknown = [name for name in tests if name not in self._gates]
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
                entries[path] = _entry(
                    data, path in exec_set or bool(base.get(path, {}).get("exec"))
                )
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
                self.blobs.put(data)  # blob immutabili prima della proposta (§6.1)
        self._fault("after_blobs")
        with self._tx() as conn:
            existing = conn.execute(
                "SELECT fingerprint FROM proposals WHERE transaction_id=?", (tid,)
            ).fetchone()
            if existing is not None:
                if existing["fingerprint"] != fingerprint:
                    raise LiveError(
                        "POLICY_DENIED",
                        "La chiave di idempotenza e' gia' usata per un'altra proposta",
                    )
                return self._summary(tid)
            spec_hash = self._spec_hash(conn, project_id, spec_id)
            claim_list = [
                {"claim_id": c["claim_id"], "fencing_token": int(c["fencing_token"])}
                for c in claims
            ]
            for item in claim_list:
                leases.check(conn, item["claim_id"], owner, item["fencing_token"], self._clock())
            conn.execute(
                "INSERT INTO proposals(transaction_id, project_id, agent_id, task_id, base_revision, spec_id, spec_hash,"
                " intent, idem_key, fingerprint, writes, reads, tests, claims, required_gates, state, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, project_id, owner, task_id, base_revision, spec_id, spec_hash, intent, idempotency_key, fingerprint,
                 json.dumps(entries, sort_keys=True), json.dumps(sorted(str(r) for r in reads)), json.dumps(tests),
                 json.dumps(claim_list), json.dumps(sorted(gates)), PROPOSED, self._clock()),
            )  # fmt: skip
            self._emit(
                conn,
                project_id,
                "proposal.created",
                f"{tid}:created",
                {"transaction_id": tid, "agent": owner, "paths": sorted(clean)},
            )
        self._notify("proposal.created", transaction_id=tid)
        return self._summary(tid)

    def _summary(self, tid: str) -> dict:
        p = self.proposal(tid)
        return {
            k: p[k]
            for k in (
                "transaction_id",
                "state",
                "code",
                "detail",
                "base_revision",
                "candidate_hash",
                "required_gates",
            )
        }

    def _set(self, conn, tid: str, state: str, code: str = "", detail: str = "") -> None:
        conn.execute(
            "UPDATE proposals SET state=?, code=?, detail=? WHERE transaction_id=?",
            (state, code, detail, tid),
        )

    def _move(self, conn, seen: Mapping, **fields: object) -> bool:
        """Cambia una proposta solo se e' ancora come l'ha letta chi chiama (stato e candidato).

        Falso = un'altra azione e' arrivata prima: il risultato e' superato e non si scrive.
        """
        # nomi di colonna scritti nel codice, mai dall'esterno
        columns = ", ".join(f"{name}=?" for name in fields)
        cursor = conn.execute(
            f"UPDATE proposals SET {columns} WHERE transaction_id=? AND state=? AND candidate_hash IS ?",  # noqa: S608
            (*fields.values(), seen["transaction_id"], seen["state"], seen["candidate_hash"]),
        )
        return cursor.rowcount > 0

    def _superseded(self, transaction_id: str, **extra: object) -> dict:
        self._notify("proposal.superseded", transaction_id=transaction_id)
        return {**self._summary(transaction_id), "status": "SUPERSEDED", **extra}

    def cancel(self, agent: dict, transaction_id: str) -> dict:
        """Solo chi ha proposto ritira la propria proposta."""
        self._allow(agent, f"annulla {transaction_id}")
        with self._tx() as conn:
            p = self.proposal(transaction_id)
            if p["agent_id"] != agent.get("id", ""):
                raise LiveError("POLICY_DENIED", "Annulla una proposta solo chi l'ha fatta")
            if p["state"] == PROMOTED:
                raise LiveError(
                    "POLICY_DENIED", "La modifica e' gia' promossa: si annulla con un rollback"
                )
            self._set(conn, transaction_id, CANCELLED, "CANCELLED", "annullata")
        return self._summary(transaction_id)

    # ---- riconciliazione (§4.6, §5) ----------------------------------------------
    def reconcile(self, agent: dict, transaction_id: str) -> dict:
        """Ricostruisce il candidato sulla testa piu' recente. Mai una sovrascrittura silenziosa (WS-02)."""
        self._allow(agent, f"riconcilia {transaction_id}")
        p = self.proposal(transaction_id)
        if p["state"] in (PROMOTED, CANCELLED, REJECTED):
            raise LiveError("POLICY_DENIED", f"Proposta in stato {p['state']}: non si riconcilia")
        project = p["project_id"]
        head = self.head(project)
        base, current = self.manifest(project, p["base_revision"]), self.manifest(project, head)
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
                result = self._compose(path, b, h, entry)
            except LiveError as error:
                conflict = (path, error)
                break
            _apply(candidate, path, result)
            merged.append(path)
        if conflict is None:
            check_collisions(list(candidate))
        chash = revision_id(candidate)
        self._fault("reconcile_ready")
        # Le scritture valgono solo se nessuno ha cambiato la proposta nel frattempo.
        with self._tx() as conn:
            if conflict is not None:
                done = self._move(
                    conn, p, state=CONFLICT, code=conflict[1].code, detail=conflict[1].message
                )
            elif candidate == current:
                done = self._move(
                    conn,
                    p,
                    state=REJECTED,
                    code="NO_CHANGE",
                    detail="la modifica non cambia nulla rispetto alla testa",
                )
            else:
                spec_hash = self._spec_hash(conn, project, p["spec_id"])  # lo SPEC di adesso
                done = self._move(conn, p, state=RECONCILED, code="", detail="",
                                  candidate=manifest_json(candidate), candidate_hash=chash,
                                  candidate_head=head, approved_by=None, spec_hash=spec_hash)  # fmt: skip
                if done:
                    conn.execute(
                        "INSERT OR IGNORE INTO revisions VALUES (?,?)",
                        (chash, manifest_json(candidate)),
                    )
        if not done:
            return self._superseded(transaction_id)
        if conflict is not None:
            self._notify("proposal.conflict", transaction_id=transaction_id, path=conflict[0])
            return {
                **self._summary(transaction_id),
                "status": "CONFLICT",
                "path": conflict[0],
                "human_decision_required": True,
            }
        if candidate == current:
            return {**self._summary(transaction_id), "status": "NO_CHANGE"}
        self._notify("proposal.reconciled", transaction_id=transaction_id, candidate_hash=chash)
        return {
            **self._summary(transaction_id),
            "status": "CANDIDATE",
            "merged": merged,
            "head": head,
        }

    def _compose(
        self, path: str, base: dict | None, head: dict | None, wanted: dict | None
    ) -> dict:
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
            texts = [self.blobs.get(e["sha256"]).decode("utf-8") for e in (base, head, wanted)]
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
        self.blobs.put(data)
        return _entry(data, bool(head["exec"]))

    # ---- verifica (§4.7; SPEC 002 §12.5 e §12.6) -----------------------------------
    def verify(self, agent: dict, transaction_id: str) -> dict:
        """Esegue i controlli sul candidato esatto e firma le prove: chi propone non attesta nulla.

        I controlli sono comandi: serve anche il permesso `comandi`, e chi ha proposto non li
        avvia (il suo codice girerebbe con i suoi stessi permessi). Limiti dichiarati fino
        all'isolamento di S16a: i comandi girano come l'utente del PC, in una cartella temporanea
        ma senza recinto sul resto del disco, senza quota di spazio e senza rete bloccata; contano
        il tempo massimo del controllo e il log tagliato a 20 KB.
        """
        self._allow(agent, f"verifica {transaction_id}")
        p = self.proposal(transaction_id)
        if p["agent_id"] == agent.get("id", ""):
            raise LiveError("POLICY_DENIED", "Chi propone non avvia i controlli della sua modifica")
        self._allow(agent, f"controlli di {transaction_id}", "comandi")
        if p["state"] not in (RECONCILED, VERIFIED):
            code = "CONFLICT_UNRESOLVED" if p["state"] == CONFLICT else "HEAD_MOVED"
            raise LiveError(
                code,
                f"Proposta in stato {p['state']}: serve una riconciliazione",
                retryable=p["state"] == STALE,
            )
        if self.head(p["project_id"]) != p["candidate_head"]:
            raise LiveError(
                "HEAD_MOVED", "La testa si e' mossa: serve ricostruire il candidato", retryable=True
            )
        candidate = p["candidate"] or {}
        with self._tx() as conn:
            spec_hash = self._spec_hash(conn, p["project_id"], p["spec_id"])
        files = self._files(candidate)  # rilegge ogni blob e ne controlla l'impronta
        outcomes = [("integrity", True, "tutti i contenuti presenti e con l'impronta giusta")]
        for name in p["tests"]:
            visible = {
                p: v for p, v in files.items() if not _hidden(p)
            }  # i controlli non vedono segreti
            ok, log = run_in_view(self._gates[name], visible, self._runner)
            outcomes.append((name, ok, log))
        logs = [self.blobs.put(log.encode("utf-8")[:20_000]) for _, _, log in outcomes]
        failed = [name for name, ok, _ in outcomes if not ok]
        if failed:
            moved = {"state": REJECTED, "code": "GATE_FAILED",
                     "detail": "controlli non superati: " + ", ".join(failed)}  # fmt: skip
        else:
            moved = {"state": VERIFIED, "code": "", "detail": ""}
        # Prove e stato si scrivono solo se la proposta e' ancora quella controllata.
        with self._tx() as conn:
            if not self._move(conn, p, spec_hash=spec_hash, **moved):
                done = False
            else:
                done = True
                conn.execute("DELETE FROM receipts WHERE transaction_id=?", (transaction_id,))
                for (name, ok, _), log_sha in zip(outcomes, logs):
                    conn.execute(
                        "INSERT INTO receipts VALUES (?,?,?,?,?,?,?,?,?)",
                        ("rc-" + uuid.uuid4().hex[:12], transaction_id, p["candidate_hash"],
                         spec_hash, name, int(ok), "gateway", log_sha, self._clock()),
                    )  # fmt: skip
        if not done:
            return self._superseded(transaction_id, receipts=self.receipts(transaction_id))
        self._notify("proposal.verified", transaction_id=transaction_id, failed=failed)
        return {
            **self._summary(transaction_id),
            "status": "REJECTED" if failed else "VERIFIED",
            "receipts": self.receipts(transaction_id),
        }

    # ---- approvazione e promozione (§4.8, §4.9, §6) -----------------------------------
    def approve(self, agent: dict, transaction_id: str, approved_by: str) -> dict:
        self._allow(agent, f"approva {transaction_id}")
        by = str(approved_by or "").strip()
        p = self.proposal(transaction_id)
        if p["state"] != VERIFIED:
            raise LiveError(
                "APPROVAL_REQUIRED", f"Si approva solo dopo la verifica (ora: {p['state']})"
            )
        if not by or by == p["agent_id"]:
            raise LiveError(
                "APPROVAL_REQUIRED", "Chi propone non puo' approvare la propria modifica"
            )
        # cio' che si approva e' letto prima del sì
        seen = {k: p[k] for k in ("transaction_id", "state", "candidate_hash")}
        if self._approval_check is None or self._approval_check(p, by) is not True:
            raise LiveError("APPROVAL_REQUIRED", "L'approvazione non e' stata concessa")
        with self._tx() as conn:  # il sì vale solo per il candidato che e' stato mostrato
            if not self._move(conn, seen, state=APPROVED, approved_by=by):
                raise LiveError(
                    "APPROVAL_REQUIRED",
                    "La proposta e' cambiata durante l'approvazione: va riapprovata",
                    retryable=True,
                )
        self._notify("proposal.approved", transaction_id=transaction_id, by=by)
        return self._summary(transaction_id)

    def promote(self, agent: dict, transaction_id: str, expected_head: str | None = None) -> dict:
        """Cambia la testa con un CAS: una sola decisione per testa attesa; chi perde ricostruisce (WS-03)."""
        self._allow(agent, f"promuove {transaction_id}")
        p = self.proposal(transaction_id)
        candidate = p["candidate"] or {}
        for entry in candidate.values():
            if not self.blobs.has(entry["sha256"]):
                raise LiveError(
                    "BLOB_MISSING", "Un contenuto del candidato manca dal disco: nessuna promozione"
                )
        # Le funzioni toccate si leggono qui, fuori dalla transazione di scrittura (ast e' lento).
        touched = self._touched(p)
        seen_hash = p["candidate_hash"]
        self._fault("before_commit")
        failure: LiveError | None = None
        result: dict | None = None
        with self._tx() as conn:
            p = self.proposal(transaction_id)
            done = conn.execute(
                "SELECT * FROM promotions WHERE transaction_id=?", (transaction_id,)
            ).fetchone()
            if done is not None:  # stessa richiesta due volte: nessun secondo commit
                return {
                    "promotion_id": done["promotion_id"],
                    "head": done["to_revision"],
                    "replayed": True,
                }
            failure = self._promotion_problem(conn, p, expected_head, seen_hash, touched)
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
                     p["approved_by"] or "", json.dumps(receipts), p["intent"], self._clock()),
                )  # fmt: skip
                conn.execute(
                    "UPDATE projects SET head=? WHERE project_id=?",
                    (p["candidate_hash"], p["project_id"]),
                )
                self._set(conn, transaction_id, PROMOTED)
                paths = sorted(p["writes"])
                self._emit(conn, p["project_id"], "head.promoted", f"{transaction_id}:head.promoted",
                           {"promotion_id": promotion_id, "transaction_id": transaction_id, "from": old, "to": p["candidate_hash"], "paths": paths, "agent": p["agent_id"]})  # fmt: skip
                result = {
                    "promotion_id": promotion_id,
                    "head": p["candidate_hash"],
                    "replayed": False,
                }
                self._fault("in_transaction")  # un arresto qui annulla tutto: nessuna testa a meta'
            else:  # solo un'approvata diventa vecchia: annullate e respinte restano come sono
                conn.execute(
                    "UPDATE proposals SET state=?, code=?, detail=? WHERE transaction_id=? AND state=?",
                    (STALE, failure.code, failure.message, transaction_id, APPROVED),
                )
        if failure is not None:
            raise failure
        self._fault("after_commit")
        self._notify("head.promoted", **(result or {}))
        return result or {}

    def _promotion_problem(
        self,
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
        if p["spec_id"] and self._spec_hash(conn, p["project_id"], p["spec_id"]) != p["spec_hash"]:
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
                leases.check(
                    conn, item["claim_id"], p["agent_id"], item["fencing_token"], self._clock()
                )
            for path in p["writes"]:
                symbols = touched.get(path)
                holder = leases.foreign_exclusive(
                    conn, p["project_id"], path, p["agent_id"], self._clock(), symbols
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

    def _touched(self, p: dict) -> dict[str, set[str] | None]:
        """Per ogni file scritto, le funzioni che il candidato cambia rispetto alla sua testa."""
        before = self.manifest(p["project_id"], p["candidate_head"])
        after = p["candidate"] or {}

        def data(manifest: Mapping[str, Mapping], path: str) -> bytes | None:
            entry = manifest.get(path)
            if entry is None or not self.blobs.has(entry["sha256"]):
                return None  # senza contenuto si considera toccato tutto il file
            return self.blobs.get(entry["sha256"])

        return {
            path: touched_symbols(path, data(before, path), data(after, path))
            for path in p["writes"]
        }

    def rollback(
        self,
        agent: dict,
        project_id: str,
        to_revision: str,
        approved_by: str,
        expected_head: str | None = None,
        reason: str = "",
    ) -> dict:
        """Nuova promozione verso uno snapshot passato (WS-10): lo storico e il registro restano."""
        self._allow(agent, f"rollback di {project_id} a {to_revision}")
        by = str(approved_by or "").strip()
        if not by or by == agent.get("id", ""):
            raise LiveError(
                "APPROVAL_REQUIRED", "Il rollback richiede un'approvazione di un'altra persona"
            )
        subject = {"kind": "rollback", "project_id": project_id, "to_revision": to_revision}
        if self._approval_check is None or self._approval_check(subject, by) is not True:
            raise LiveError("APPROVAL_REQUIRED", "L'approvazione non e' stata concessa")
        target = self.manifest(project_id, to_revision)
        if to_revision not in self._past_heads(project_id):
            raise LiveError(
                "POLICY_DENIED", "Si torna solo a una revisione che e' stata la testa del progetto"
            )
        for entry in target.values():
            if not self.blobs.has(entry["sha256"]):
                raise LiveError(
                    "BLOB_MISSING", "Lo snapshot richiesto non e' piu' completo sul disco"
                )
        with self._tx() as conn:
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
                    self._clock(),
                ),
            )
            conn.execute("UPDATE projects SET head=? WHERE project_id=?", (to_revision, project_id))
            self._emit(
                conn,
                project_id,
                "head.rolled_back",
                f"{promotion_id}:head.rolled_back",
                {"promotion_id": promotion_id, "from": old, "to": to_revision},
            )
        self._notify("head.rolled_back", promotion_id=promotion_id)
        return {"promotion_id": promotion_id, "head": to_revision}

    # ---- eventi (§2 feed, §6.4 outbox) ---------------------------------------------------
    def events(self, project_id: str, after: int = 0, limit: int = 500) -> dict:
        rows = self._ro(
            "SELECT * FROM outbox WHERE project_id=? AND seq>? ORDER BY seq LIMIT ?",
            (project_id, int(after), int(limit)),
        ).fetchall()
        last = self._ro(
            "SELECT COALESCE(MAX(seq),0) FROM outbox WHERE project_id=?", (project_id,)
        ).fetchone()[0]
        items = [{"seq": r["seq"], "event_id": r["event_id"], "kind": r["kind"], "project": r["project_id"], "payload": json.loads(r["payload"]), "at": r["at"]} for r in rows]  # fmt: skip
        return {
            "events": items,
            "next_after": items[-1]["seq"] if items else int(after),
            "reset": int(after) > last,
        }

    def pending_events(self) -> list[dict]:
        rows = self._ro("SELECT * FROM outbox WHERE delivered=0 ORDER BY seq").fetchall()
        return [{"seq": r["seq"], "event_id": r["event_id"], "kind": r["kind"], "project": r["project_id"], "payload": json.loads(r["payload"])} for r in rows]  # fmt: skip

    def dispatch(self, sink: Callable[[dict], None]) -> int:
        """Consegna almeno una volta: se il consumatore cade, l'evento si riemette (si deduplica con `event_id`)."""
        sent = 0
        for event in self.pending_events():
            try:
                sink(event)
            except Exception:  # noqa: BLE001 - il consumatore guasto non perde l'evento
                break
            with self._tx() as conn:
                conn.execute("UPDATE outbox SET delivered=1 WHERE seq=?", (event["seq"],))
            sent += 1
        return sent

    # ---- ripartenza e pulizia (§6.5, §6.6) -----------------------------------------------
    def recover(self) -> dict:
        """All'avvio: toglie i temporanei, controlla i blob della testa e di ogni snapshot usato."""
        cleaned = self.blobs.clean_temporary()
        missing: list[str] = []
        for row in self._ro("SELECT project_id, head FROM projects").fetchall():
            for path, entry in self.manifest(row["project_id"], row["head"]).items():
                if not self.blobs.has(entry["sha256"]):
                    missing.append(f"{row['project_id']}:{path}")
        waiting = self._ro(
            "SELECT COUNT(*) FROM proposals WHERE state IN (?,?,?,?)",
            (PROPOSED, RECONCILED, VERIFIED, APPROVED),
        ).fetchone()[0]
        return {"cleaned_temporary": cleaned, "missing_blobs": missing, "queued_proposals": waiting, "pending_events": len(self.pending_events()), "damaged": bool(missing)}  # fmt: skip

    def gc(self, grace_seconds: float = 3600.0) -> int:
        """Toglie solo i blob che nessun manifesto, proposta viva o prova referenzia (e piu' vecchi della tolleranza)."""
        with self._tx() as conn:
            used: set[str] = set()
            for row in conn.execute("SELECT manifest FROM revisions"):
                used.update(e["sha256"] for e in _manifest_from(row["manifest"]).values())
            for row in conn.execute("SELECT writes, candidate, state FROM proposals"):
                if row["state"] in DROPPED:
                    continue
                used.update(e["sha256"] for e in json.loads(row["writes"]).values() if e)
            used.update(r["log_sha"] for r in conn.execute("SELECT log_sha FROM receipts"))
            used.update(self._spec_blobs(conn))
            now = time.time()  # l'eta' dei file e' dell'orologio del disco, non quello dei lease
            removed = 0
            for digest in list(self.blobs.digests()):
                path = self.blobs.path(digest)
                if digest in used or now - path.stat().st_mtime < grace_seconds:
                    continue
                path.unlink()
                removed += 1
        return removed

    def _spec_blobs(self, conn) -> set[str]:
        return {
            r["spec_hash"].removeprefix("sha256:")
            for r in conn.execute("SELECT spec_hash FROM specs")
        }
