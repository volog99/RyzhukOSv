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

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterable, Mapping

from . import weave_live_leases as leases
from . import weave_live_promote as _promote
from . import weave_live_propose as _propose
from .gate import Denied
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
from .weave_live_rules import (  # noqa: F401 - stati riesportati per chi importa da qui
    APPROVED,
    CANCELLED,
    CONFLICT,
    DROPPED,
    PROMOTED,
    PROPOSED,
    RECONCILED,
    REJECTED,
    STALE,
    VERIFIED,
    _entry,
    _hidden,
    _manifest_from,
    manifest_json,
    revision_id,
)
from .weave_live_verify import GateCommand, Runner, subprocess_runner

CAPABILITY = "weave_scrittura"
MAX_TTL = 3600.0
MAX_SPEC_BYTES = 500_000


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

    def registered_spec(self, project_id: str, spec_id: str) -> str:
        """L'impronta dello SPEC registrato con `set_spec` ('' se non e' registrato)."""
        row = self._ro(
            "SELECT spec_hash FROM specs WHERE project_id=? AND spec_id=?", (project_id, spec_id)
        ).fetchone()
        return str(row["spec_hash"]) if row is not None else ""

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

    # ---- proposta, riconciliazione e ritiro: weave_live_propose.py ----
    propose = _propose.propose

    def authorize(self, agent: dict, detail: str, capability: str = CAPABILITY) -> None:
        """Permesso e riga di audit per una lettura dalle API (S10b); `POLICY_DENIED` se manca."""
        self._allow(agent, detail, capability)

    def proposals(self, project_id: str, states: Iterable[str] = ()) -> list[dict]:
        """Riassunti delle proposte del progetto, solo negli stati chiesti (vuoto: tutte)."""
        wanted = set(states)
        rows = self._ro(
            "SELECT transaction_id, state FROM proposals WHERE project_id=? ORDER BY created_at",
            (project_id,),
        )
        return [
            self._summary(r["transaction_id"]) for r in rows if not wanted or r["state"] in wanted
        ]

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

    cancel = _propose.cancel
    reconcile = _propose.reconcile
    _compose = _propose._compose

    # ---- verifica, approvazione, promozione, rollback: weave_live_promote.py ----
    verify = _promote.verify
    approve = _promote.approve
    promote = _promote.promote
    _promotion_problem = _promote._promotion_problem
    _touched = _promote._touched
    rollback = _promote.rollback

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
