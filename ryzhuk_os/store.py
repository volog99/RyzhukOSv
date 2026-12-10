"""Everything the hub remembers: agents, credentials, rooms, messages.

SQLite, one file under data/. No migration
framework: the schema is created if missing and altered by explicit steps, which
is enough for a tool that runs on one machine.

Secrets never sit in plain text on disk when the platform can avoid it. On
Windows they go through DPAPI (CryptProtectData), which ties the ciphertext to
this user account; elsewhere they are stored with a marker that says plainly
that they are not encrypted, because a secret that pretends to be protected is
worse than one that admits it is not.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from decimal import Decimal
from pathlib import Path

from . import egress
from .arena import INITIAL, duel
from .code_memory import CodeMemory, default_root
from .contract_store import ContractRepository
from .dogfood_store import DogfoodStore
from .durable import WorkflowStore
from .failure_memory import FailureCatalog
from .failure_memory import default_catalog_path as _failure_default_path
from .hierarchical_memory import HierarchicalMemory
from .knowledge import Knowledge
from .knowledge_graph import KnowledgeGraph
from .ledger import open_ledger
from .memory import Memories
from .security_state import SecurityState
from .tool_catalog import ToolCatalog

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "hub.sqlite3"
BUSY_TIMEOUT = 10.0  # seconds a writer waits instead of failing at once

# RFC-009 SS3.6 (T-018c1): vocabolario uniforme di `event_kind` per ogni span/evento,
# indipendente dal `kind` interno (tipo di span nell'albero del pannello).
EVENT_KINDS = (
    "model_call",
    "tool_call",
    "memory_retrieval",
    "policy_decision",
    "other",
)
RISK_LEVELS = ("low", "medium", "high", "critical")
# tetto di paginazione per GET /api/observability/events
MAX_OBSERVABILITY_EVENTS = 500


def derive_event_kind(kind: str) -> str:
    """Deriva `event_kind` dal `kind` interno esistente, dove il mestiere e'
    deducibile; altrimenti 'other' (mai un valore inventato)."""
    if kind == "modello":
        return "model_call"
    if kind in (
        "strumenti",
        "comandi",
        "codice",
        "desktop",
        "compiti",
        "terminale",
        "fuori_recinto",
    ):
        return "tool_call"
    return "other"


SCHEMA = """
CREATE TABLE IF NOT EXISTS credentials (
    id          TEXT PRIMARY KEY,
    provider    TEXT NOT NULL,
    label       TEXT NOT NULL,
    secret      TEXT NOT NULL,
    base_url    TEXT DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS agents (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL,            -- api | terminal | browser
    provider      TEXT NOT NULL DEFAULT '', -- anthropic | openai | deepseek | openrouter | ollama | custom
    credential_id TEXT DEFAULT '',
    model         TEXT DEFAULT '',
    base_url      TEXT DEFAULT '',
    role          TEXT DEFAULT '',
    capabilities  TEXT DEFAULT '[]',
    instructions  TEXT DEFAULT '',
    params        TEXT DEFAULT '{}',
    enabled       INTEGER NOT NULL DEFAULT 1,
    owner         TEXT DEFAULT '',
    created_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS rooms (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    topic       TEXT DEFAULT '',
    mode        TEXT NOT NULL DEFAULT 'manual',   -- manual | round | auto
    owner       TEXT DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS room_members (
    room_id   TEXT NOT NULL,
    agent_id  TEXT NOT NULL,
    position  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (room_id, agent_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id          TEXT PRIMARY KEY,
    thread      TEXT NOT NULL,        -- agent:<id> oppure room:<id>
    role        TEXT NOT NULL,        -- user | agent | system | error
    author      TEXT NOT NULL,        -- nome mostrato
    agent_id    TEXT DEFAULT '',
    text        TEXT NOT NULL,
    tokens_in   INTEGER DEFAULT 0,
    tokens_out  INTEGER DEFAULT 0,
    cache_read  INTEGER DEFAULT 0,
    cache_write INTEGER DEFAULT 0,
    cost_usd    REAL DEFAULT 0,
    cost_source TEXT DEFAULT '',
    ms          INTEGER DEFAULT 0,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_submissions (
    owner_id      TEXT NOT NULL,
    submission_id TEXT NOT NULL,
    target        TEXT NOT NULL,
    fingerprint   TEXT NOT NULL,
    state         TEXT NOT NULL,
    PRIMARY KEY (owner_id, submission_id)
);

CREATE TABLE IF NOT EXISTS proposals (
    id          TEXT PRIMARY KEY,
    agent_id    TEXT DEFAULT '',
    agent_name  TEXT DEFAULT '',
    path        TEXT NOT NULL,
    search      TEXT NOT NULL,
    replace     TEXT NOT NULL,
    why         TEXT DEFAULT '',
    diff        TEXT DEFAULT '',
    state       TEXT NOT NULL DEFAULT 'proposta',
    result      TEXT DEFAULT '',
    backup      TEXT DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
    id          TEXT PRIMARY KEY,
    agent_id    TEXT NOT NULL,
    text        TEXT NOT NULL,
    state       TEXT NOT NULL DEFAULT 'approvato',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS todos (
    id          TEXT PRIMARY KEY,
    agent_id    TEXT NOT NULL,
    text        TEXT NOT NULL,
    state       TEXT NOT NULL DEFAULT 'aperto',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS audit (
    id          TEXT PRIMARY KEY,
    at          REAL NOT NULL,
    agent_id    TEXT DEFAULT '',
    agent_name  TEXT DEFAULT '',
    kind        TEXT NOT NULL,        -- quale potere
    detail      TEXT DEFAULT '',      -- cosa ha chiesto
    outcome     TEXT NOT NULL,        -- fatto | rifiutato | approvato | negato
    why         TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_audit_at ON audit (at DESC);

CREATE TABLE IF NOT EXISTS servers (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    command     TEXT NOT NULL,
    env         TEXT DEFAULT '',          -- cifrato: puo' contenere chiavi
    cwd         TEXT DEFAULT '',
    enabled     INTEGER NOT NULL DEFAULT 1,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id          TEXT PRIMARY KEY,
    at          REAL NOT NULL,
    updated_at  REAL NOT NULL,
    title       TEXT NOT NULL,
    detail      TEXT DEFAULT '',
    state       TEXT NOT NULL DEFAULT 'da fare',   -- da fare | in corso | fatta | bloccata
    owner_id    TEXT DEFAULT '',
    owner_name  TEXT DEFAULT '',
    author      TEXT DEFAULT 'operatore',
    mission_id  TEXT DEFAULT '',
    position    REAL NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_tasks_board ON tasks (state, position);

CREATE TABLE IF NOT EXISTS attachments (
    id          TEXT PRIMARY KEY,
    message_id  TEXT NOT NULL,
    at          REAL NOT NULL,
    name        TEXT NOT NULL,
    mime        TEXT NOT NULL DEFAULT '',
    size        INTEGER NOT NULL DEFAULT 0,
    path        TEXT NOT NULL DEFAULT '',   -- dove sta il file sul disco
    text        TEXT DEFAULT ''             -- se era testo, il testo stesso
);

CREATE INDEX IF NOT EXISTS idx_attachments_message ON attachments (message_id);

CREATE TABLE IF NOT EXISTS evaluations (
    id          TEXT PRIMARY KEY,
    at          REAL NOT NULL,
    state       TEXT NOT NULL DEFAULT 'in corso',   -- in corso | finita | interrotta
    tasks       INTEGER NOT NULL DEFAULT 0,
    agents      TEXT NOT NULL DEFAULT '[]',
    results     TEXT NOT NULL DEFAULT '[]',
    finished_at REAL DEFAULT 0,
    eval_type   TEXT NOT NULL DEFAULT 'general'  -- RFC-009 SS3.5 (T-018c1): coding|rag|tool|workflow|memory|voice|ui|autonomy|general
);
-- Indice su eval_type creato in _migrate(), DOPO l'eventuale ALTER TABLE: un
-- database piu' vecchio non ha ancora la colonna quando questo script gira.

CREATE TABLE IF NOT EXISTS eval_datasets (
    id          TEXT PRIMARY KEY,
    at          REAL NOT NULL,
    name        TEXT NOT NULL,
    criteria    TEXT DEFAULT '',          -- la rubrica con cui un giudice valuta
    tasks       TEXT NOT NULL DEFAULT '[]',  -- JSON: ["compito 1", ...]
    owner       TEXT NOT NULL DEFAULT '',
    created_at  REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS spans (
    id          TEXT PRIMARY KEY,
    trace_id    TEXT NOT NULL,
    parent_id   TEXT NOT NULL DEFAULT '',
    at          REAL NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'modello',  -- traccia|modello|comandi|strumenti|codice|desktop
    name        TEXT DEFAULT '',
    agent_id    TEXT DEFAULT '',
    agent_name  TEXT DEFAULT '',
    model       TEXT DEFAULT '',
    input       TEXT DEFAULT '',
    output      TEXT DEFAULT '',
    tokens_in   INTEGER DEFAULT 0,
    tokens_out  INTEGER DEFAULT 0,
    cost_usd    REAL DEFAULT 0,
    ms          INTEGER DEFAULT 0,
    error       TEXT DEFAULT '',
    thread      TEXT DEFAULT '',
    -- RFC-009 SS3.6 (T-018c1): tipo di evento uniforme, indipendente da `kind`
    -- (che resta il tipo di span interno usato dall'albero del pannello).
    event_kind  TEXT NOT NULL DEFAULT 'other',  -- model_call|tool_call|memory_retrieval|policy_decision|other
    risk_level  TEXT NOT NULL DEFAULT 'low'      -- low|medium|high|critical
);

CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans (trace_id);
-- Indici su event_kind/risk_level creati in _migrate(), DOPO l'eventuale ALTER
-- TABLE: un database piu' vecchio non ha ancora quelle colonne quando questo
-- script gira.

CREATE TABLE IF NOT EXISTS cost_ledger (
    id                TEXT PRIMARY KEY,
    created_at        REAL NOT NULL,
    task_id           TEXT DEFAULT '',
    behavior_profile  TEXT DEFAULT '',
    role              TEXT DEFAULT '',
    provider          TEXT NOT NULL,
    model             TEXT NOT NULL,
    input_tokens      INTEGER DEFAULT 0,
    output_tokens     INTEGER DEFAULT 0,
    cached_tokens     INTEGER DEFAULT 0,
    price_window      TEXT DEFAULT '',
    estimated_cost    TEXT NOT NULL DEFAULT '0',
    actual_cost       TEXT NOT NULL DEFAULT '0',
    currency          TEXT NOT NULL DEFAULT 'USD',
    result_quality    TEXT NOT NULL DEFAULT 'unknown',
    escalated         INTEGER NOT NULL DEFAULT 0,
    reason            TEXT DEFAULT '',
    behavior_audit    TEXT DEFAULT '',
    event_id          TEXT DEFAULT ''
);

-- Append-only (RFC-001): un registro costi non si corregge, si integra.
CREATE TRIGGER IF NOT EXISTS trg_cost_ledger_no_update
BEFORE UPDATE ON cost_ledger
BEGIN
    SELECT RAISE(ABORT, 'cost_ledger e'' append-only: nessun UPDATE');
END;

CREATE TRIGGER IF NOT EXISTS trg_cost_ledger_no_delete
BEFORE DELETE ON cost_ledger
BEGIN
    SELECT RAISE(ABORT, 'cost_ledger e'' append-only: nessun DELETE');
END;

CREATE INDEX IF NOT EXISTS idx_cost_ledger_created ON cost_ledger (created_at);
CREATE INDEX IF NOT EXISTS idx_cost_ledger_task ON cost_ledger (task_id);
CREATE INDEX IF NOT EXISTS idx_cost_ledger_provider_model ON cost_ledger (provider, model);

CREATE TABLE IF NOT EXISTS schedules (
    id          TEXT PRIMARY KEY,
    at          REAL NOT NULL,
    agent_id    TEXT NOT NULL,
    prompt      TEXT NOT NULL,
    every_min   INTEGER NOT NULL DEFAULT 0,   -- ogni quanti minuti
    at_hhmm     TEXT DEFAULT '',              -- oppure a che ora, ogni giorno
    enabled     INTEGER NOT NULL DEFAULT 1,
    last_run    REAL DEFAULT 0,
    next_run    REAL DEFAULT 0,
    last_why    TEXT DEFAULT '',
    kind                    TEXT DEFAULT '',              -- '' = orario semplice, 'economy' = fascia economica
    priority                TEXT DEFAULT 'normal',         -- low/normal/high/urgent (T-007)
    deadline_utc            TEXT DEFAULT '',               -- ISO 8601 UTC, entro quando deve partire
    provider                TEXT DEFAULT '',
    model                   TEXT DEFAULT '',
    max_estimated_cost      REAL DEFAULT 0,                -- tetto in dollari, 0 = nessun tetto
    estimated_cost_now      REAL DEFAULT 0,
    estimated_cost_scheduled REAL DEFAULT 0,
    estimated_savings       REAL DEFAULT 0,
    requires_confirmation   INTEGER NOT NULL DEFAULT 0,
    user_timezone           TEXT DEFAULT 'Europe/Rome',    -- IANA, per la vista
    provider_timezone       TEXT DEFAULT 'UTC',
    status                  TEXT DEFAULT ''                -- vuoto per gli orari semplici (T-007 §3)
);

CREATE TABLE IF NOT EXISTS comparisons (
    id          TEXT PRIMARY KEY,
    at          REAL NOT NULL,
    prompt      TEXT NOT NULL,
    agents      TEXT NOT NULL,        -- json: gli id interrogati
    winner_id   TEXT DEFAULT '',
    winner_name TEXT DEFAULT '',
    why         TEXT DEFAULT '',
    decided_at  REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ratings (
    kind        TEXT NOT NULL,             -- agent (l'arena classifica agenti)
    ref         TEXT NOT NULL,
    rating      REAL NOT NULL DEFAULT 1500,
    matches     INTEGER NOT NULL DEFAULT 0,
    wins        INTEGER NOT NULL DEFAULT 0,
    losses      INTEGER NOT NULL DEFAULT 0,
    updated_at  REAL NOT NULL,
    PRIMARY KEY (kind, ref)
);

CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages (thread, created_at);

CREATE TABLE IF NOT EXISTS prompts (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    text        TEXT NOT NULL,
    owner       TEXT DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS prompt_versions (
    id          TEXT PRIMARY KEY,
    prompt_id   TEXT NOT NULL,
    version     INTEGER NOT NULL,
    text        TEXT NOT NULL,
    note        TEXT DEFAULT '',
    deployed    INTEGER DEFAULT 0,
    created_at  REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_prompt_versions_prompt
    ON prompt_versions (prompt_id, version);

CREATE TABLE IF NOT EXISTS prompt_runs (
    id          TEXT PRIMARY KEY,
    prompt_id   TEXT NOT NULL,
    version     INTEGER DEFAULT 0,
    model       TEXT DEFAULT '',
    latency_ms  INTEGER DEFAULT 0,
    tokens_in   INTEGER DEFAULT 0,
    tokens_out  INTEGER DEFAULT 0,
    cost_usd    REAL DEFAULT 0,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    username    TEXT NOT NULL UNIQUE,
    password    TEXT NOT NULL,
    role        TEXT NOT NULL DEFAULT 'operator',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS api_keys (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    name        TEXT NOT NULL DEFAULT '',
    token_hash  TEXT NOT NULL,
    scopes      TEXT NOT NULL DEFAULT '["all"]',
    created_at  REAL NOT NULL,
    last_used   REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS conversation_labels (
    resource    TEXT PRIMARY KEY,   -- agent:<id> oppure room:<id>
    pinned      INTEGER DEFAULT 0,
    tags        TEXT DEFAULT '[]',
    updated_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS workflows (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    graph       TEXT NOT NULL,
    owner       TEXT DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    id          TEXT PRIMARY KEY,
    doc_id      TEXT NOT NULL,
    text        TEXT NOT NULL,
    position    INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks (doc_id);

CREATE TABLE IF NOT EXISTS event_hooks (
    id          TEXT PRIMARY KEY,
    event       TEXT NOT NULL,
    url         TEXT NOT NULL,
    secret      TEXT DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS compute_leases (
    id            TEXT PRIMARY KEY,
    request_id    TEXT NOT NULL DEFAULT '',
    offer_id      TEXT NOT NULL DEFAULT '',
    provider      TEXT NOT NULL DEFAULT '',
    owner_id      TEXT NOT NULL DEFAULT '',
    budget_usd    TEXT NOT NULL DEFAULT '0',
    expires_at    TEXT NOT NULL DEFAULT '',
    operations    TEXT DEFAULT '[]',
    state         TEXT NOT NULL DEFAULT 'draft',
    billing_state TEXT NOT NULL DEFAULT 'not_started',
    resource_id   TEXT DEFAULT '',
    watchdog_id   TEXT DEFAULT '',
    hourly_usd    TEXT DEFAULT '0',
    elapsed_hours REAL NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT '',
    contract      TEXT NOT NULL DEFAULT '{}',
    updated_at    REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS compute_control (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL DEFAULT 0
);
"""


# ---------------------------------------------------------------- secrets


def _dpapi(data: bytes, unprotect: bool) -> bytes | None:
    """Windows DPAPI, through ctypes. None when it is not available."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [
                ("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        source = BLOB(
            len(data),
            ctypes.cast(ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_char)),
        )
        result = BLOB()
        crypt = ctypes.windll.crypt32
        call = crypt.CryptUnprotectData if unprotect else crypt.CryptProtectData
        if not call(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
            return None
        try:
            return ctypes.string_at(result.pbData, result.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(result.pbData)
    except Exception:  # noqa: BLE001 - any failure means "no DPAPI here"
        return None


FERNET_KEY_FILE = DB_PATH.parent / "fernet.key"

_fernet_key: bytes | bool | None = None


def _fernet():
    """La chiave Fernet per chi non ha DPAPI, o None se non e' disponibile.

    La chiave vive in `data/fernet.key`, creata al primo uso: senza DPAPI non
    c'e' niente che la leghi all'account, quindi si fa quel che si puo' — i
    segreti nel database non sono piu' leggibili a occhio, e la chiave sta in
    un file che si puo' proteggere a mano. Meglio di un segreto che finge.
    """
    global _fernet_key
    if _fernet_key is None:
        try:
            from cryptography.fernet import Fernet  # noqa: F401
        except Exception:  # noqa: BLE001 - manca cryptography
            _fernet_key = False
            return None
        try:
            _fernet_key = _load_fernet_key()
        except Exception:  # noqa: BLE001
            _fernet_key = False
            return None
    return _fernet_key or None


def _load_fernet_key() -> bytes:
    key_file = FERNET_KEY_FILE
    if key_file.exists():
        stored = key_file.read_bytes().strip()
        if stored:
            return stored
    from cryptography.fernet import Fernet

    fresh = Fernet.generate_key()
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_bytes(fresh)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return fresh


def seal(secret: str) -> str:
    """Protects a secret for storage. The prefix says how, so reading is honest."""
    raw = secret.encode("utf-8")
    sealed = _dpapi(raw, unprotect=False)
    if sealed is not None:
        return "dpapi:" + base64.b64encode(sealed).decode("ascii")
    key = _fernet()
    if key is not None:
        from cryptography.fernet import Fernet

        return "fernet:" + Fernet(key).encrypt(raw).decode("ascii")
    return "plain:" + base64.b64encode(raw).decode("ascii")


def unseal(stored: str) -> str:
    if stored.startswith("dpapi:"):
        raw = _dpapi(base64.b64decode(stored[6:]), unprotect=True)
        return (raw or b"").decode("utf-8", "replace")
    if stored.startswith("fernet:"):
        key = _fernet()
        if key is None:
            return ""
        from cryptography.fernet import Fernet

        try:
            return Fernet(key).decrypt(stored[7:].encode("ascii")).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - chiave cambiata o dato rotto
            return ""
    if stored.startswith("plain:"):
        return base64.b64decode(stored[6:]).decode("utf-8", "replace")
    return stored


def secret_protection() -> str:
    """What the platform can actually promise about stored secrets."""
    if _dpapi(b"x", False) is not None:
        return "DPAPI di Windows"
    if _fernet() is not None:
        return "Fernet (cryptography)"
    return "nessuna (solo base64)"


# ---------------------------------------------------------------- store


def _now() -> float:
    return time.time()


def _id() -> str:
    return uuid.uuid4().hex[:12]


def _local(now: dt.datetime | None) -> dt.datetime:
    """Un istante in ora locale con fuso: `now` puo' essere senza fuso (gia' locale)."""
    return (now or dt.datetime.now()).astimezone()


def _found(row: dict | None) -> dict:
    """Una ricerca appena scritta non puo' fallire: la riga esiste di sicuro."""
    assert row is not None
    return row


def _model_key(agent: dict) -> str | None:
    """La chiave di un modello (provider/modello), o None se non e' identificabile.

    Un agente `terminal` o `browser` non ha un modello stabile: il «modello» e'
    deciso dal comando o dal profilo, quindi non entra nella classifica per
    modello.
    """
    provider = (agent.get("provider") or "").strip()
    model = (agent.get("model") or "").strip()
    if not provider or not model:
        return None
    return f"{provider}/{model}"


KEY_TOUCH_INTERVAL = 60.0  # secondi fra due aggiornamenti di "last_used"


class Store:
    """One SQLite file, one lock, plain dictionaries out."""

    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._closed = False
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=BUSY_TIMEOUT)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            # WAL lets a reader work while a writer commits, which is what a
            # streaming reply plus a page asking for state actually does. The
            # lock above still serialises this process; WAL is what keeps the
            # file usable from a second one (the CLI) at the same time.
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
            self._db.execute("PRAGMA busy_timeout=%d" % int(BUSY_TIMEOUT * 1000))
            self._db.executescript(SCHEMA)
            self._migrate()
            self._db.commit()
        self.memory = Memories(self._db, self._lock)
        self.shared_memory = HierarchicalMemory(self._db, self._lock)
        self.knowledge = Knowledge(self._db, self._lock)
        self.code_memory = CodeMemory(self._db, self._lock)
        self.ledger = open_ledger(self.path.parent / "registro.log")
        self.contracts = ContractRepository(self._db, self._lock)
        self.workflow_store = WorkflowStore(self._db, self._lock)
        self.knowledge_graph = KnowledgeGraph(self._db, self._lock)
        # S05: Weave, programma esterno, e' un seme del catalogo: si scrive in
        # quarantena al primo uso (una volta per versione), non all'apertura;
        # senza il permesso `weave` resta comunque negato.
        from .weave_bridge import weave_record

        self.tools = ToolCatalog(self.contracts, seeds=(weave_record(),))
        self.security = SecurityState(self.contracts)
        self.dogfood = DogfoodStore(self.contracts)

    def _migrate(self) -> None:
        """Adds the columns a database from an older version does not have.

        No framework: the list is short, every step is a column that can be
        added to a table that already holds data, and a database that already
        has the column is left alone.
        """
        steps = (
            ("messages", "cache_read", "INTEGER DEFAULT 0"),
            ("messages", "cache_write", "INTEGER DEFAULT 0"),
            ("messages", "cost_source", "TEXT DEFAULT ''"),
            ("proposals", "occorrenze", "INTEGER DEFAULT 1"),
            ("proposals", "checkpoint", "TEXT DEFAULT ''"),
            ("agents", "owner", "TEXT DEFAULT ''"),
            ("agents", "shared", "INTEGER DEFAULT 0"),
            ("rooms", "owner", "TEXT DEFAULT ''"),
            ("prompts", "owner", "TEXT DEFAULT ''"),
            ("documents", "url", "TEXT DEFAULT ''"),
            ("schedules", "kind", "TEXT DEFAULT ''"),
            ("schedules", "priority", "TEXT DEFAULT 'normal'"),
            ("schedules", "deadline_utc", "TEXT DEFAULT ''"),
            ("schedules", "provider", "TEXT DEFAULT ''"),
            ("schedules", "model", "TEXT DEFAULT ''"),
            ("schedules", "max_estimated_cost", "REAL DEFAULT 0"),
            ("schedules", "estimated_cost_now", "REAL DEFAULT 0"),
            ("schedules", "estimated_cost_scheduled", "REAL DEFAULT 0"),
            ("schedules", "estimated_savings", "REAL DEFAULT 0"),
            ("schedules", "requires_confirmation", "INTEGER DEFAULT 0"),
            ("schedules", "user_timezone", "TEXT DEFAULT 'Europe/Rome'"),
            ("schedules", "provider_timezone", "TEXT DEFAULT 'UTC'"),
            ("schedules", "status", "TEXT DEFAULT ''"),
            ("cost_ledger", "behavior_audit", "TEXT DEFAULT ''"),
            ("evaluations", "eval_type", "TEXT NOT NULL DEFAULT 'general'"),
            ("spans", "event_kind", "TEXT NOT NULL DEFAULT 'other'"),
            ("spans", "risk_level", "TEXT NOT NULL DEFAULT 'low'"),
        )
        for table, column, declaration in steps:
            existing = {
                r["name"]
                for r in [
                    dict(x) for x in self._db.execute(f"PRAGMA table_info({table})").fetchall()
                ]
            }
            if column not in existing:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
                if table == "spans" and column == "event_kind":
                    # Righe esistenti senza `event_kind`: derivato dal `kind` interno
                    # dove il mestiere e' deducibile, altrimenti 'other' (RFC-009 SS3.6,
                    # migrazione non distruttiva, mai un valore inventato).
                    self._db.execute(
                        "UPDATE spans SET event_kind = CASE "
                        "WHEN kind = 'modello' THEN 'model_call' "
                        "WHEN kind IN ('strumenti','comandi','codice','desktop','compiti',"
                        "'terminale') THEN 'tool_call' "
                        "ELSE 'other' END"
                    )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_spans_event_kind ON spans (event_kind, at)"
        )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_spans_risk_level ON spans (risk_level, at)"
        )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_evaluations_eval_type ON evaluations (eval_type, at)"
        )

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._db.close()
            self._closed = True

    @property
    def closed(self) -> bool:
        return self._closed

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def _write(self, sql: str, args: tuple = ()) -> None:
        with self._lock:
            self._db.execute(sql, args)
            self._db.commit()

    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def _row(self, sql: str, args: tuple = ()) -> dict | None:
        rows = self._rows(sql, args)
        return rows[0] if rows else None

    # -- credentials ---------------------------------------------------

    def add_credential(self, provider: str, label: str, secret: str, base_url: str = "") -> dict:
        cred_id = _id()
        self._write(
            "INSERT INTO credentials (id, provider, label, secret, base_url, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (cred_id, provider, label or provider, seal(secret), base_url, _now()),
        )
        egress.refresh()  # la chiave nuova entra subito nel filtro d'uscita
        return _found(self.credential(cred_id))

    def credential(self, cred_id: str) -> dict | None:
        row = self._row("SELECT * FROM credentials WHERE id = ?", (cred_id,))
        return self._public_credential(row) if row else None

    def credential_secret(self, cred_id: str) -> str:
        row = self._row("SELECT secret FROM credentials WHERE id = ?", (cred_id,))
        return unseal(row["secret"]) if row else ""

    def credential_secrets(self) -> dict[str, str]:
        """Tutte le chiavi (id -> valore), una lettura e un unseal per riga.

        Serve ai controlli che cercano una chiave dove non deve stare (eventi SSE):
        chi la chiama non la conserva.
        """
        rows = self._rows("SELECT id, secret FROM credentials")
        return {r["id"]: unseal(r["secret"]) for r in rows}

    def credentials(self) -> list[dict]:
        return [
            self._public_credential(r)
            for r in self._rows("SELECT * FROM credentials ORDER BY created_at")
        ]

    def delete_credential(self, cred_id: str) -> None:
        self._write("DELETE FROM credentials WHERE id = ?", (cred_id,))
        egress.refresh()

    @staticmethod
    def _public_credential(row: dict) -> dict:
        """A credential leaves the store without its secret. Ever."""
        secret = unseal(row["secret"])
        return {
            "id": row["id"],
            "provider": row["provider"],
            "label": row["label"],
            "baseUrl": row["base_url"],
            "hint": ("..." + secret[-4:]) if len(secret) > 8 else "(corta)",
            "protection": "dpapi" if row["secret"].startswith("dpapi:") else "base64",
            "createdAt": row["created_at"],
        }

    # -- impostazioni e registro ---------------------------------------

    def setting(self, key: str):
        """Il valore di una manopola, o None se nessuno l'ha mai toccata."""
        row = self._row("SELECT value FROM settings WHERE key = ?", (key,))
        if not row:
            return None
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return row["value"]

    def setting_updated_at(self, key: str) -> float | None:
        """Quando la manopola e' stata scritta l'ultima volta (epoch), o None."""
        row = self._row("SELECT updated_at FROM settings WHERE key = ?", (key,))
        return float(row["updated_at"]) if row else None

    def set_setting(self, key: str, value) -> None:
        self._write(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
            " updated_at = excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), _now()),
        )
        if key in egress.IMPOSTAZIONI_SEGRETE or key == "redazione_pii":
            egress.refresh()  # il valore nuovo entra subito nel filtro d'uscita

    def delete_setting(self, key: str) -> None:
        """Toglie una manopola: chi la legge torna al default (rollback)."""
        self._write("DELETE FROM settings WHERE key = ?", (key,))
        if key in egress.IMPOSTAZIONI_SEGRETE or key == "redazione_pii":
            egress.refresh()

    def code_memory_root(self) -> Path | None:
        """La cartella `pieces/` da (re)indicizzare, in ordine: l'impostazione
        `code_memory_root` se valorizzata; altrimenti la variabile d'ambiente
        `RYZHUK_OS_CODE_MEMORY_ROOT` (`default_root`); altrimenti `None` (mai
        indovinare una cartella sul disco: correzione T-009b)."""
        configured = self.setting("code_memory_root")
        if configured:
            return Path(str(configured))
        return default_root()

    def failure_catalog_path(self) -> Path | None:
        """T-018c2 (RFC-009 §3.7): stesso schema di `code_memory_root` ma per
        `docs/errors-and-fixes/CATALOG.md` del sito — impostazione
        `failure_catalog_path`, altrimenti `RYZHUK_OS_FAILURE_CATALOG_PATH`,
        altrimenti `None` (mai indovinato)."""
        configured = self.setting("failure_catalog_path")
        if configured:
            return Path(str(configured))
        return _failure_default_path()

    def failure_memory_catalog(self) -> FailureCatalog | None:
        """Il catalogo pronto all'uso sul percorso corrente, e agganciato a
        `code_memory.find_error_fix` cosi' la stessa ricerca (RFC-006 §3)
        vede anche le sue voci (requisito 2)."""
        path = self.failure_catalog_path()
        if path is None:
            return None
        catalog = FailureCatalog(path)
        self.code_memory.attach_failure_catalog(catalog)
        return catalog

    def all_settings(self) -> dict:
        return {
            r["key"]: (json.loads(r["value"]) if r["value"] else None)
            for r in self._rows("SELECT key, value FROM settings")
        }

    # -- lease di calcolo (Task 17c) ------------------------------------

    def save_lease(self, lease) -> None:
        """Rispecchia una `ComputeLease` su SQLite: un riavvio non la perde.

        Il contratto intero resta nel campo `contract` (JSON): le colonne sono
        una proiezione comoda per le query, non una seconda verità.
        """
        payload = lease.to_dict()
        self._write(
            "INSERT INTO compute_leases (id, request_id, offer_id, provider, owner_id,"
            " budget_usd, expires_at, operations, state, billing_state, resource_id,"
            " watchdog_id, created_at, contract, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET"
            " request_id = excluded.request_id, offer_id = excluded.offer_id,"
            " provider = excluded.provider, owner_id = excluded.owner_id,"
            " budget_usd = excluded.budget_usd, expires_at = excluded.expires_at,"
            " operations = excluded.operations, state = excluded.state,"
            " billing_state = excluded.billing_state, resource_id = excluded.resource_id,"
            " watchdog_id = excluded.watchdog_id, created_at = excluded.created_at,"
            " contract = excluded.contract, updated_at = excluded.updated_at",
            (
                lease.id,
                lease.request_id,
                lease.offer_id,
                lease.provider,
                lease.owner_id,
                str(lease.budget_usd),
                lease.expires_at,
                json.dumps(list(lease.allowed_operations), ensure_ascii=False),
                lease.state.value,
                lease.billing_state.value,
                lease.resource_id,
                lease.watchdog_id,
                lease.created_at,
                json.dumps(payload, ensure_ascii=False),
                _now(),
            ),
        )

    def leases(self) -> list:
        """Le lease salvate, ricostruite come contratti. Una riga illeggibile si salta."""
        from .contracts.compute import ComputeLease

        out = []
        for row in self._rows("SELECT contract FROM compute_leases ORDER BY updated_at"):
            try:
                out.append(ComputeLease.from_dict(json.loads(row["contract"])))
            except (ValueError, TypeError, KeyError, json.JSONDecodeError):
                continue
        return out

    def delete_lease(self, lease_id: str) -> None:
        self._write("DELETE FROM compute_leases WHERE id = ?", (lease_id,))

    # -- sorveglianza delle lease (Task 17c) ----------------------------

    def save_lease_watch(self, lease_id: str, *, hourly_usd, elapsed_hours: float) -> None:
        """Persiste il costo corrente, così un riavvio non riparte da zero."""
        self._write(
            "UPDATE compute_leases SET hourly_usd = ?, elapsed_hours = ?, updated_at = ?"
            " WHERE id = ?",
            (str(hourly_usd), float(elapsed_hours), _now(), lease_id),
        )

    def lease_watches(self) -> list[dict]:
        return self._rows(
            "SELECT id, hourly_usd, elapsed_hours FROM compute_leases"
            " WHERE CAST(hourly_usd AS REAL) > 0 OR elapsed_hours > 0"
        )

    # -- stato del controllo (kill switch, holder) ----------------------

    def save_control(self, key: str, value) -> None:
        """Persiste una manopola del controllo (es. il motivo del kill switch)."""
        self._write(
            "INSERT INTO compute_control (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
            " updated_at = excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), _now()),
        )

    def control(self, key: str):
        row = self._row("SELECT value FROM compute_control WHERE key = ?", (key,))
        if not row or not row["value"]:
            return None
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return None

    def delete_control(self, key: str) -> None:
        self._write("DELETE FROM compute_control WHERE key = ?", (key,))

    def note_action(
        self,
        kind: str,
        outcome: str,
        agent: dict | None = None,
        detail: str = "",
        why: str = "",
        actor: str = "",
    ) -> dict:
        """Scrive nel registro cosa e' stato chiesto e com'e' finita.

        Tutto quello che passa da un permesso finisce qui, compreso cio' che e'
        stato negato: un registro che contiene solo i successi non serve a
        capire niente.
        """
        row_id = _id()
        at = _now()
        self._write(
            "INSERT INTO audit (id, at, agent_id, agent_name, kind, detail,"
            " outcome, why) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                row_id,
                at,
                (agent or {}).get("id", ""),
                (agent or {}).get("name", ""),
                kind,
                detail[:500],
                outcome,
                why[:300],
            ),
        )
        # La stessa azione va anche nel registro firmato, che non si riscrive.
        self.ledger.write(
            kind,
            outcome,
            actor or ("agente" if agent else "operatore"),
            agent,
            detail,
            why,
        )
        return {
            "id": row_id,
            "at": at,
            "agentId": (agent or {}).get("id", ""),
            "agentName": (agent or {}).get("name", ""),
            "kind": kind,
            "detail": detail[:500],
            "outcome": outcome,
            "why": why[:300],
        }

    def audit(self, limit: int = 200, kind: str = "") -> list[dict]:
        sql = "SELECT * FROM audit"
        args: tuple = ()
        if kind:
            sql += " WHERE kind = ?"
            args = (kind,)
        sql += " ORDER BY at DESC LIMIT ?"
        rows = self._rows(sql, (*args, limit))
        return [
            {
                "id": r["id"],
                "at": r["at"],
                "agentId": r["agent_id"],
                "agentName": r["agent_name"],
                "kind": r["kind"],
                "detail": r["detail"],
                "outcome": r["outcome"],
                "why": r["why"],
            }
            for r in rows
        ]

    def spent_today(self, now: dt.datetime | None = None) -> float:
        """Dollari spesi da mezzanotte (ora locale), letti dal registro costi."""
        local = _local(now)
        return self._spent_since(local.replace(hour=0, minute=0, second=0, microsecond=0))

    def spent_month(self, now: dt.datetime | None = None) -> float:
        """Dollari spesi dal primo del mese (ora locale), letti dal registro costi."""
        local = _local(now)
        start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return self._spent_since(start)

    def _spent_since(self, start: dt.datetime) -> float:
        """La voce di costo del registro firmato e' la fonte (S01, registro unico).

        I messaggi senza la loro voce nel registro (dati di prima di S01) si
        sommano al registro: nel mese del passaggio non si perde ne' la spesa
        vecchia ne' quella scritta solo nel registro. Decide l'id del messaggio,
        mai l'orologio: il registro arrotonda l'istante al millesimo.
        """
        since = start.timestamp()
        rows = self._rows(
            "SELECT id, cost_usd FROM messages WHERE created_at >= ? AND cost_usd > 0",
            (since,),
        )
        from_messages = sum(
            float(row["cost_usd"] or 0) for row in rows if not self.ledger.has_cost(row["id"])
        )
        return round(self.ledger.spent_since(since) + from_messages, 6)

    def record_cost(self, entry, agent: dict | None = None, behavior_audit: str = "") -> None:
        """Una voce di costo chiusa da `cost_governor.settle()`: archivio e registro firmato.

        `behavior_audit` e' l'audit serializzato del profilo comportamento
        (T-008b): sta nella riga dell'archivio, non nel contratto della voce.
        """
        data = entry.to_dict()
        with self._lock:
            self._db.execute(
                "INSERT INTO cost_ledger (id, created_at, task_id, behavior_profile, role,"
                " provider, model, input_tokens, output_tokens, cached_tokens,"
                " price_window, estimated_cost, actual_cost, currency, result_quality,"
                " escalated, reason, behavior_audit, event_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    data["id"],
                    _now(),
                    data["taskId"],
                    data["behaviorProfile"],
                    data["role"],
                    data["provider"],
                    data["model"],
                    data["inputTokens"],
                    data["outputTokens"],
                    data["cachedTokens"],
                    data["priceWindow"],
                    data["estimatedCost"],
                    data["actualCost"],
                    data["currency"],
                    data["resultQuality"],
                    1 if data["escalated"] else 0,
                    data["reason"],
                    str(behavior_audit or ""),
                    data["eventId"],
                ),
            )
            self._db.commit()
        self.ledger.write_cost(entry, agent=agent)

    def spent_on(self, thread: str) -> float:
        row = (
            self._row(
                "SELECT COALESCE(SUM(cost_usd), 0) AS spesa FROM messages WHERE thread = ?",
                (thread,),
            )
            or {}
        )
        return round(row.get("spesa", 0) or 0, 6)

    def mission_spent(self, mission_id: str) -> float:
        """La spesa gia' registrata per una missione (T-019a, RFC-008 §3):
        somma da `cost_ledger` (`task_id`, il registro costi unico gia'
        usato da `/api/costs/report?group=task`), non un secondo registro -
        una missione condivide il campo `task_id` col resto del sistema."""
        row = (
            self._row(
                "SELECT COALESCE(SUM(CAST(actual_cost AS REAL)), 0) AS spesa"
                " FROM cost_ledger WHERE task_id = ?",
                (mission_id,),
            )
            or {}
        )
        return round(row.get("spesa", 0) or 0, 6)

    # -- proposte di modifica al codice --------------------------------

    def add_proposal(
        self,
        agent_id: str,
        agent_name: str,
        path: str,
        search: str,
        replace: str,
        why: str,
        diff: str,
        occorrenze: int = 1,
    ) -> dict:
        proposal_id = _id()
        self._write(
            "INSERT INTO proposals (id, agent_id, agent_name, path, search,"
            " replace, why, diff, state, result, backup, occorrenze, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposta', '', '', ?, ?)",
            (
                proposal_id,
                agent_id,
                agent_name,
                path,
                search,
                replace,
                why,
                diff,
                occorrenze,
                _now(),
            ),
        )
        return _found(self.proposal(proposal_id))

    def proposal(self, proposal_id: str) -> dict | None:
        row = self._row("SELECT * FROM proposals WHERE id = ?", (proposal_id,))
        return self._public_proposal(row) if row else None

    def proposals(self, limit: int = 50) -> list[dict]:
        return [
            self._public_proposal(r)
            for r in self._rows(
                "SELECT * FROM proposals ORDER BY created_at DESC LIMIT ?", (limit,)
            )
        ]

    def update_proposal(self, proposal_id: str, **fields) -> dict | None:
        for key in ("state", "result", "backup", "checkpoint", "occorrenze"):
            if key in fields:
                self._write(
                    f"UPDATE proposals SET {key} = ? WHERE id = ?",
                    (fields[key], proposal_id),
                )
        return self.proposal(proposal_id)

    @staticmethod
    def _public_proposal(row: dict) -> dict:
        return {
            "id": row["id"],
            "agentId": row["agent_id"],
            "agentName": row["agent_name"],
            "path": row["path"],
            "search": row["search"],
            "replace": row["replace"],
            "why": row["why"],
            "diff": row["diff"],
            "state": row["state"],
            "result": row["result"],
            "backup": row["backup"],
            "occorrenze": row["occorrenze"],
            "checkpoint": row["checkpoint"],
            "createdAt": row["created_at"],
        }

    # -- piani (Plan/Act per il codice) ---------------------------------

    def add_plan(self, agent_id: str, text: str, state: str = "approvato") -> dict:
        plan_id = _id()
        self._write(
            "INSERT INTO plans (id, agent_id, text, state, created_at) VALUES (?, ?, ?, ?, ?)",
            (plan_id, agent_id, text, state, _now()),
        )
        return _found(self.plan(plan_id))

    def plan(self, plan_id: str) -> dict | None:
        row = self._row("SELECT * FROM plans WHERE id = ?", (plan_id,))
        return self._public_plan(row) if row else None

    def latest_approved_plan(self, agent_id: str) -> dict | None:
        row = self._row(
            "SELECT * FROM plans WHERE agent_id = ? AND state = 'approvato'"
            " ORDER BY created_at DESC LIMIT 1",
            (agent_id,),
        )
        return self._public_plan(row) if row else None

    def update_plan(self, plan_id: str, state: str) -> dict | None:
        self._write("UPDATE plans SET state = ? WHERE id = ?", (state, plan_id))
        return self.plan(plan_id)

    @staticmethod
    def _public_plan(row: dict) -> dict:
        return {
            "id": row["id"],
            "agentId": row["agent_id"],
            "text": row["text"],
            "state": row["state"],
            "createdAt": row["created_at"],
        }

    # -- todo di sessione (per-agente) ----------------------------------

    def add_todo(self, agent_id: str, text: str) -> dict:
        todo_id = _id()
        self._write(
            "INSERT INTO todos (id, agent_id, text, state, created_at)"
            " VALUES (?, ?, ?, 'aperto', ?)",
            (todo_id, agent_id, text, _now()),
        )
        return _found(self.todo(todo_id))

    def todo(self, todo_id: str) -> dict | None:
        row = self._row("SELECT * FROM todos WHERE id = ?", (todo_id,))
        return self._public_todo(row) if row else None

    def todos(self, agent_id: str) -> list[dict]:
        rows = self._rows(
            "SELECT * FROM todos WHERE agent_id = ? ORDER BY created_at DESC",
            (agent_id,),
        )
        return [self._public_todo(r) for r in rows]

    def update_todo(self, todo_id: str, **fields) -> dict | None:
        for key in ("text", "state"):
            if key in fields:
                self._write(f"UPDATE todos SET {key} = ? WHERE id = ?", (fields[key], todo_id))
        return self.todo(todo_id)

    @staticmethod
    def _public_todo(row: dict) -> dict:
        return {
            "id": row["id"],
            "agentId": row["agent_id"],
            "text": row["text"],
            "state": row["state"],
            "createdAt": row["created_at"],
        }

    # -- connettori ----------------------------------------------------

    def add_server(self, name: str, command: str, env: dict | None = None, cwd: str = "") -> dict:
        """Un server MCP configurato. L'ambiente viene protetto come una chiave.

        Le variabili d'ambiente di un connettore contengono quasi sempre un
        token: se le chiavi vanno protette, non c'e' motivo per cui queste no.
        """
        server_id = _id()
        self._write(
            "INSERT INTO servers (id, name, command, env, cwd, enabled, created_at)"
            " VALUES (?, ?, ?, ?, ?, 1, ?)",
            (
                server_id,
                name,
                command,
                seal(json.dumps(env or {}, ensure_ascii=False)),
                cwd,
                _now(),
            ),
        )
        return _found(self.server(server_id))

    def server(self, wanted: str) -> dict | None:
        row = self._row("SELECT * FROM servers WHERE id = ? OR name = ?", (wanted, wanted))
        return self._public_server(row) if row else None

    def server_env(self, wanted: str) -> dict:
        row = self._row("SELECT env FROM servers WHERE id = ? OR name = ?", (wanted, wanted))
        if not row or not row["env"]:
            return {}
        try:
            return json.loads(unseal(row["env"])) or {}
        except json.JSONDecodeError:
            return {}

    def servers(self) -> list[dict]:
        return [
            self._public_server(r) for r in self._rows("SELECT * FROM servers ORDER BY created_at")
        ]

    def update_server(self, wanted: str, **fields) -> dict | None:
        row = self.server(wanted)
        if not row:
            return None
        for key, column in (("name", "name"), ("command", "command"), ("cwd", "cwd")):
            if key in fields:
                self._write(
                    f"UPDATE servers SET {column} = ? WHERE id = ?",
                    (fields[key] or "", row["id"]),
                )
        if "env" in fields:
            self._write(
                "UPDATE servers SET env = ? WHERE id = ?",
                (seal(json.dumps(fields["env"] or {}, ensure_ascii=False)), row["id"]),
            )
        if "enabled" in fields:
            self._write(
                "UPDATE servers SET enabled = ? WHERE id = ?",
                (1 if fields["enabled"] else 0, row["id"]),
            )
        return self.server(row["id"])

    def delete_server(self, wanted: str) -> None:
        row = self.server(wanted)
        if row:
            self._write("DELETE FROM servers WHERE id = ?", (row["id"],))

    @staticmethod
    def _public_server(row: dict) -> dict:
        """Un connettore esce con i nomi delle sue variabili, mai con i valori."""
        names: list[str] = []
        try:
            names = sorted(json.loads(unseal(row["env"] or "")) or {})
        except (json.JSONDecodeError, ValueError):
            names = []
        return {
            "id": row["id"],
            "name": row["name"],
            "command": row["command"],
            "cwd": row["cwd"],
            "enabled": bool(row["enabled"]),
            "envKeys": names,
            "createdAt": row["created_at"],
        }

    # -- webhook in uscita (event bus) ---------------------------------

    def event_hooks(self) -> list[dict]:
        rows = self._rows("SELECT * FROM event_hooks ORDER BY created_at")
        return [
            {
                "id": r["id"],
                "event": r["event"],
                "url": r["url"],
                "secret": r["secret"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def event_hook(self, hook_id: str) -> dict | None:
        row = self._row("SELECT * FROM event_hooks WHERE id = ?", (hook_id,))
        if not row:
            return None
        return {
            "id": row["id"],
            "event": row["event"],
            "url": row["url"],
            "secret": row["secret"],
            "createdAt": row["created_at"],
        }

    def add_event_hook(self, event: str, url: str, secret: str = "") -> dict:
        hook_id = _id()
        self._write(
            "INSERT INTO event_hooks (id, event, url, secret, created_at) VALUES (?, ?, ?, ?, ?)",
            (hook_id, event, url, secret, _now()),
        )
        return _found(self.event_hook(hook_id))

    def delete_event_hook(self, hook_id: str) -> bool:
        if not self.event_hook(hook_id):
            return False
        self._write("DELETE FROM event_hooks WHERE id = ?", (hook_id,))
        return True

    # -- agents --------------------------------------------------------

    def add_agent(self, **fields) -> dict:
        agent_id = _id()
        self._write(
            "INSERT INTO agents (id, name, kind, provider, credential_id, model,"
            " base_url, role, capabilities, instructions, params, enabled, owner,"
            " shared, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                agent_id,
                fields.get("name") or "senza nome",
                fields.get("kind") or "api",
                fields.get("provider") or "",
                fields.get("credentialId") or "",
                fields.get("model") or "",
                fields.get("baseUrl") or "",
                fields.get("role") or "",
                json.dumps(fields.get("capabilities") or [], ensure_ascii=False),
                fields.get("instructions") or "",
                json.dumps(fields.get("params") or {}, ensure_ascii=False),
                1 if fields.get("enabled", True) else 0,
                fields.get("owner") or "",
                1 if fields.get("shared") else 0,
                _now(),
            ),
        )
        return _found(self.agent(agent_id))

    def update_agent(self, agent_id: str, **fields) -> dict | None:
        allowed = {
            "name": "name",
            "kind": "kind",
            "provider": "provider",
            "credentialId": "credential_id",
            "model": "model",
            "baseUrl": "base_url",
            "role": "role",
            "instructions": "instructions",
        }
        sets, args = [], []
        for key, column in allowed.items():
            if key in fields:
                sets.append(column + " = ?")
                args.append(fields[key] or "")
        if "capabilities" in fields:
            sets.append("capabilities = ?")
            args.append(json.dumps(fields["capabilities"] or [], ensure_ascii=False))
        if "params" in fields:
            sets.append("params = ?")
            args.append(json.dumps(fields["params"] or {}, ensure_ascii=False))
        if "enabled" in fields:
            sets.append("enabled = ?")
            args.append(1 if fields["enabled"] else 0)
        if "shared" in fields:
            sets.append("shared = ?")
            args.append(1 if fields["shared"] else 0)
        if sets:
            args.append(agent_id)
            self._write("UPDATE agents SET " + ", ".join(sets) + " WHERE id = ?", tuple(args))
        return self.agent(agent_id)

    def agent(self, agent_id: str) -> dict | None:
        row = self._row("SELECT * FROM agents WHERE id = ?", (agent_id,))
        return self._public_agent(row) if row else None

    def agents(self, owner: str | None = None) -> list[dict]:
        if owner is None:
            rows = self._rows("SELECT * FROM agents ORDER BY created_at")
        else:
            # Un operatore vede i suoi agenti e quelli che gli altri hanno
            # condiviso: la condivisione e' una scelta esplicita, non un difetto
            # dell'isolamento.
            rows = self._rows(
                "SELECT * FROM agents WHERE owner = ? OR shared = 1 ORDER BY created_at",
                (owner,),
            )
        return [self._public_agent(r) for r in rows]

    def delete_agent(self, agent_id: str) -> None:
        self._write("DELETE FROM agents WHERE id = ?", (agent_id,))
        self._write("DELETE FROM room_members WHERE agent_id = ?", (agent_id,))
        self._write("DELETE FROM messages WHERE thread = ?", ("agent:" + agent_id,))
        self._write("DELETE FROM conversation_labels WHERE resource = ?", ("agent:" + agent_id,))

    def _public_agent(self, row: dict) -> dict:
        stats = (
            self._row(
                "SELECT COUNT(*) AS n, COALESCE(SUM(tokens_in), 0) AS ti,"
                " COALESCE(SUM(tokens_out), 0) AS tokens_out_sum,"
                " COALESCE(SUM(cost_usd), 0) AS cost FROM messages WHERE agent_id = ?",
                (row["id"],),
            )
            or {}
        )
        return {
            "id": row["id"],
            "name": row["name"],
            "kind": row["kind"],
            "provider": row["provider"],
            "credentialId": row["credential_id"],
            "model": row["model"],
            "baseUrl": row["base_url"],
            "role": row["role"],
            "capabilities": json.loads(row["capabilities"] or "[]"),
            "instructions": row["instructions"],
            "params": json.loads(row["params"] or "{}"),
            "enabled": bool(row["enabled"]),
            "owner": row.get("owner", ""),
            "shared": bool(row["shared"]),
            "createdAt": row["created_at"],
            "messages": stats.get("n", 0),
            "tokensIn": stats.get("ti", 0),
            "tokensOut": stats.get("tokens_out_sum", 0),
            "costUsd": round(stats.get("cost", 0) or 0, 4),
        }

    # -- rooms ---------------------------------------------------------

    def add_room(self, name: str, topic: str = "", mode: str = "manual", owner: str = "") -> dict:
        room_id = _id()
        self._write(
            "INSERT INTO rooms (id, name, topic, mode, owner, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (room_id, name, topic, mode, owner, _now()),
        )
        return _found(self.room(room_id))

    def update_room(self, room_id: str, **fields) -> dict | None:
        for key, column in (("name", "name"), ("topic", "topic"), ("mode", "mode")):
            if key in fields:
                self._write(
                    "UPDATE rooms SET " + column + " = ? WHERE id = ?",
                    (fields[key], room_id),
                )
        return self.room(room_id)

    def room(self, room_id: str) -> dict | None:
        row = self._row("SELECT * FROM rooms WHERE id = ?", (room_id,))
        if not row:
            return None
        members = self._rows(
            "SELECT agent_id, position FROM room_members WHERE room_id = ? ORDER BY position",
            (room_id,),
        )
        return {
            "id": row["id"],
            "name": row["name"],
            "topic": row["topic"],
            "mode": row["mode"],
            "owner": row.get("owner", ""),
            "createdAt": row["created_at"],
            "members": [m["agent_id"] for m in members],
        }

    def rooms(self, owner: str | None = None) -> list[dict]:
        if owner is None:
            rows = self._rows("SELECT id FROM rooms ORDER BY created_at")
        else:
            rows = self._rows("SELECT id FROM rooms WHERE owner = ? ORDER BY created_at", (owner,))
        return [room for r in rows if (room := self.room(r["id"])) is not None]

    def delete_room(self, room_id: str) -> None:
        self._write("DELETE FROM rooms WHERE id = ?", (room_id,))
        self._write("DELETE FROM room_members WHERE room_id = ?", (room_id,))
        self._write("DELETE FROM messages WHERE thread = ?", ("room:" + room_id,))
        self._write("DELETE FROM conversation_labels WHERE resource = ?", ("room:" + room_id,))

    def set_room_members(self, room_id: str, agent_ids: list[str]) -> dict | None:
        self._write("DELETE FROM room_members WHERE room_id = ?", (room_id,))
        for position, agent_id in enumerate(agent_ids):
            self._write(
                "INSERT INTO room_members (room_id, agent_id, position) VALUES (?, ?, ?)",
                (room_id, agent_id, position),
            )
        return self.room(room_id)

    # -- messages ------------------------------------------------------

    def reserve_chat_submission(
        self,
        owner_id: str,
        submission_id: str,
        target: str,
        fingerprint: str,
    ) -> str:
        """Reserve without holding the store lock during provider work."""
        with self._lock, self._db:
            result = self._db.execute(
                "INSERT INTO chat_submissions VALUES (?, ?, ?, ?, 'pending') "
                "ON CONFLICT(owner_id, submission_id) DO NOTHING",
                (owner_id, submission_id, target, fingerprint),
            )
            if result.rowcount == 1:
                return "new"
            row = self._db.execute(
                "SELECT target, fingerprint, state FROM chat_submissions "
                "WHERE owner_id = ? AND submission_id = ?",
                (owner_id, submission_id),
            ).fetchone()
            if row["target"] != target or row["fingerprint"] != fingerprint:
                return "mismatch"
            return row["state"]

    def finish_chat_submission(self, owner_id: str, submission_id: str, *, accepted: bool) -> None:
        self._write(
            "UPDATE chat_submissions SET state = ? WHERE owner_id = ? "
            "AND submission_id = ? AND state = 'pending'",
            ("accepted" if accepted else "rejected", owner_id, submission_id),
        )

    def add_message(
        self,
        thread: str,
        role: str,
        author: str,
        text: str,
        agent_id: str = "",
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        ms: int = 0,
        cache_read: int = 0,
        cache_write: int = 0,
        cost_source: str = "",
        created_at: float | None = None,
        provider: str = "",
        model: str = "",
        task_id: str = "",
        behavior_profile: str = "",
        behavior_audit: str = "",
        price_window: str = "",
        escalated: bool = False,
        reason: str = "",
        base_url: str = "",
        message_id: str = "",
    ) -> dict:
        message_id = str(message_id or "").strip()[:64] or _id()
        # S02: l'hub chiude la riserva con `settle` usando l'id del messaggio;
        # se quella voce e' gia' nel registro, qui non se ne scrive una seconda.
        priced = bool(cost_source) and not self.ledger.has_cost(message_id)
        # Un riassunto prende il posto di cio' che riassume, quindi va datato
        # li' dove il taglio e' avvenuto e non in fondo: altrimenti la coda
        # tenuta apposta finirebbe prima di lui, cioe' fuori dal contesto.
        created = _now() if created_at is None else float(created_at)
        # S01: la spesa che entra nel registro costi. Un prezzo sconosciuto su
        # un servizio a pagamento vale la stima pessimistica, mai zero. Il
        # messaggio tiene la stessa cifra (cosi' `spent_on`, tetto della
        # missione, e il tetto del mese concordano) e l'origine arrivata.
        spend = round(max(0.0, float(cost_usd or 0)), 6)
        spend_source = cost_source
        if cost_source == "sconosciuto" and priced:
            # Gia' scritta da `settle` (S02): la cifra arrivata e' gia' quella vera.
            from . import cost_governor

            if not cost_governor.is_free(provider, model, base_url):
                spend = cost_governor.pessimistic_cost_usd(
                    {"tokensIn": tokens_in, "tokensOut": tokens_out}
                )
                spend_source = "pessimistico"
        with self._lock:
            self._db.execute(
                "INSERT INTO messages (id, thread, role, author, agent_id, text,"
                " tokens_in, tokens_out, cache_read, cache_write, cost_usd,"
                " cost_source, ms, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    message_id,
                    thread,
                    role,
                    author,
                    agent_id,
                    text,
                    tokens_in,
                    tokens_out,
                    cache_read,
                    cache_write,
                    spend if spend_source == "pessimistico" else cost_usd,
                    cost_source,
                    ms,
                    created,
                ),
            )
            # Cost Governor (T-006): un solo punto scrive il registro costi,
            # nella stessa transazione, per ogni chiamata AI davvero prezzata
            # (`cost_source` e' vuoto per i messaggi che non sono risposte AI:
            # utente, tool, errore). Nessun secondo calcolo del prezzo: il
            # costo e' quello gia' arrivato in `cost_usd`.
            if priced:
                self._db.execute(
                    "INSERT INTO cost_ledger (id, created_at, task_id, behavior_profile, role,"
                    " provider, model, input_tokens, output_tokens, cached_tokens,"
                    " price_window, estimated_cost, actual_cost, currency, result_quality,"
                    " escalated, reason, behavior_audit, event_id)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'USD', 'unknown', ?, ?, ?, '')",
                    (
                        _id(),
                        created,
                        task_id,
                        behavior_profile,
                        role,
                        provider or "sconosciuto",
                        model or "sconosciuto",
                        tokens_in,
                        tokens_out,
                        cache_read,
                        price_window,
                        str(spend),
                        str(spend),
                        1 if escalated else 0,
                        reason,
                        behavior_audit,
                    ),
                )
            self._db.commit()
        if priced:
            # S01: la stessa voce nel registro firmato, da cui si somma la spesa.
            from .contracts.costs import CostLedgerEntry

            self.ledger.write_cost(
                CostLedgerEntry(
                    id=message_id,
                    provider=provider or "sconosciuto",
                    model=model or "sconosciuto",
                    role=role,
                    task_id=task_id,
                    input_tokens=int(tokens_in or 0),
                    output_tokens=int(tokens_out or 0),
                    cached_tokens=int(cache_read or 0),
                    estimated_cost=Decimal(str(spend)),
                    actual_cost=Decimal(str(spend)),
                    cost_source=spend_source,
                ),
                agent={"id": agent_id, "name": author, "provider": provider, "model": model}
                if agent_id
                else None,
            )
        return {
            "id": message_id,
            "thread": thread,
            "role": role,
            "author": author,
            "agentId": agent_id,
            "text": text,
            "tokensIn": tokens_in,
            "tokensOut": tokens_out,
            "cacheRead": cache_read,
            "cacheWrite": cache_write,
            "costUsd": spend if spend_source == "pessimistico" else cost_usd,
            "costSource": cost_source,
            "ms": ms,
            "createdAt": created,
        }

    def messages(self, thread: str, limit: int = 200) -> list[dict]:
        rows = self._rows(
            "SELECT * FROM messages WHERE thread = ? ORDER BY created_at DESC LIMIT ?",
            (thread, limit),
        )
        rows.reverse()
        return [self._message(r) for r in rows]

    @staticmethod
    def _message(r: dict) -> dict:
        return {
            "id": r["id"],
            "thread": r["thread"],
            "role": r["role"],
            "author": r["author"],
            "agentId": r["agent_id"],
            "text": r["text"],
            "tokensIn": r["tokens_in"],
            "tokensOut": r["tokens_out"],
            "cacheRead": r["cache_read"] or 0,
            "cacheWrite": r["cache_write"] or 0,
            "costUsd": r["cost_usd"],
            "costSource": r["cost_source"] or "",
            "ms": r["ms"],
            "createdAt": r["created_at"],
        }

    def recent_messages(self, limit: int = 100) -> list[dict]:
        """Le ultime risposte, attraverso tutti i fili, col conto di ciascuna.

        E' il «tracciato» dell'osservabilita': chi ha risposto, quanto ha
        impiegato, quanti token e quanto e' costato, in ordine di tempo.
        """
        rows = self._rows(
            "SELECT m.*, a.name AS agent_name"
            " FROM messages m LEFT JOIN agents a ON a.id = m.agent_id"
            " WHERE m.role IN ('agent', 'error')"
            " ORDER BY m.created_at DESC LIMIT ?",
            (int(limit),),
        )
        out = []
        for r in rows:
            row = self._message(r)
            row["agentName"] = r.get("agent_name") or row["author"]
            out.append(row)
        return out

    # -- prompt library ------------------------------------------------

    def add_prompt(self, title: str, text: str, owner: str = "") -> dict:
        """Salva un prompt riusabile: un titolo e il testo, con la prima versione."""
        title = (title or "").strip()[:120] or (text or "").splitlines()[0][:60]
        prompt_id = _id()
        self._write(
            "INSERT INTO prompts (id, title, text, owner, created_at) VALUES (?, ?, ?, ?, ?)",
            (prompt_id, title, text, owner, _now()),
        )
        self._add_version(prompt_id, text, deployed=True)
        return {"id": prompt_id, "title": title, "text": text, "owner": owner}

    def prompts(self, owner: str | None = None) -> list[dict]:
        if owner is None:
            return self._rows(
                "SELECT id, title, text, owner, created_at FROM prompts ORDER BY created_at DESC"
            )
        return self._rows(
            "SELECT id, title, text, owner, created_at FROM prompts"
            " WHERE owner = ? ORDER BY created_at DESC",
            (owner,),
        )

    def prompt(self, prompt_id: str) -> dict | None:
        row = self._row(
            "SELECT id, title, text, owner, created_at FROM prompts WHERE id = ?",
            (prompt_id,),
        )
        return dict(row) if row else None

    def delete_prompt(self, prompt_id: str) -> bool:
        with self._lock:
            self._db.execute("DELETE FROM prompt_runs WHERE prompt_id = ?", (prompt_id,))
            self._db.execute("DELETE FROM prompt_versions WHERE prompt_id = ?", (prompt_id,))
            cur = self._db.execute("DELETE FROM prompts WHERE id = ?", (prompt_id,))
            self._db.commit()
        return cur.rowcount > 0

    # -- versioning dei prompt ------------------------------------------

    def _next_version(self, prompt_id: str) -> int:
        row = self._row(
            "SELECT COALESCE(MAX(version), 0) AS v FROM prompt_versions WHERE prompt_id = ?",
            (prompt_id,),
        )
        assert row is not None
        return int(row["v"]) + 1

    def _add_version(
        self, prompt_id: str, text: str, note: str = "", deployed: bool = False
    ) -> dict:
        version = self._next_version(prompt_id)
        version_id = _id()
        self._write(
            "INSERT INTO prompt_versions (id, prompt_id, version, text, note,"
            " deployed, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (version_id, prompt_id, version, text, note, int(deployed), _now()),
        )
        if deployed:
            self._write(
                "UPDATE prompt_versions SET deployed = 0 WHERE prompt_id = ?",
                (prompt_id,),
            )
            self._write("UPDATE prompt_versions SET deployed = 1 WHERE id = ?", (version_id,))
            self._write("UPDATE prompts SET text = ? WHERE id = ?", (text, prompt_id))
        return {
            "id": version_id,
            "promptId": prompt_id,
            "version": version,
            "text": text,
            "note": note,
            "deployed": bool(deployed),
        }

    def save_prompt_version(
        self, prompt_id: str, text: str, note: str = "", deploy: bool = True
    ) -> dict | None:
        """Una nuova versione del prompt. Con deploy, diventa quella in uso."""
        if not self.prompt(prompt_id):
            return None
        return self._add_version(prompt_id, text, note, deployed=deploy)

    def prompt_versions(self, prompt_id: str) -> list[dict]:
        return self._rows(
            "SELECT id, prompt_id, version, text, note, deployed, created_at"
            " FROM prompt_versions WHERE prompt_id = ? ORDER BY version DESC",
            (prompt_id,),
        )

    def deployed_version(self, prompt_id: str) -> dict | None:
        row = self._row(
            "SELECT id, prompt_id, version, text, note, deployed, created_at"
            " FROM prompt_versions WHERE prompt_id = ? AND deployed = 1",
            (prompt_id,),
        )
        return dict(row) if row else None

    def deploy_prompt_version(self, prompt_id: str, version: int) -> bool:
        """Mette in uso una versione passata (rollback)."""
        row = self._row(
            "SELECT id, text FROM prompt_versions WHERE prompt_id = ? AND version = ?",
            (prompt_id, version),
        )
        if not row:
            return False
        self._write("UPDATE prompt_versions SET deployed = 0 WHERE prompt_id = ?", (prompt_id,))
        self._write("UPDATE prompt_versions SET deployed = 1 WHERE id = ?", (row["id"],))
        self._write("UPDATE prompts SET text = ? WHERE id = ?", (row["text"], prompt_id))
        return True

    # -- metriche per versione (playground) -----------------------------

    def add_prompt_run(
        self,
        prompt_id: str,
        version: int,
        model: str,
        latency_ms: int,
        tokens_in: int,
        tokens_out: int,
        cost_usd: float,
    ) -> dict:
        run_id = _id()
        self._write(
            "INSERT INTO prompt_runs (id, prompt_id, version, model, latency_ms,"
            " tokens_in, tokens_out, cost_usd, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                prompt_id,
                int(version or 0),
                model,
                int(latency_ms or 0),
                int(tokens_in or 0),
                int(tokens_out or 0),
                float(cost_usd or 0),
                _now(),
            ),
        )
        return {"id": run_id, "promptId": prompt_id, "version": int(version or 0)}

    def prompt_metrics(self, prompt_id: str) -> list[dict]:
        """Le prove fatte col playground, aggregate per versione."""
        rows = self._rows(
            "SELECT version, COUNT(*) AS runs, AVG(latency_ms) AS avg_ms,"
            " SUM(cost_usd) AS cost_usd, AVG(tokens_out) AS avg_tokens"
            " FROM prompt_runs WHERE prompt_id = ? GROUP BY version ORDER BY version",
            (prompt_id,),
        )
        return [
            {
                "version": r["version"],
                "runs": r["runs"],
                "avgMs": round(r["avg_ms"] or 0),
                "costUsd": round(r["cost_usd"] or 0, 4),
                "avgTokensOut": round(r["avg_tokens"] or 0),
            }
            for r in rows
        ]

    # -- users ----------------------------------------------------------

    def add_user(self, username: str, password_hash: str, role: str = "operator") -> dict | None:
        """Un utente in piu'. L'hash della password lo prepara chi chiama."""
        username = (username or "").strip()
        if not username or self.user_by_username(username):
            return None
        user_id = _id()
        self._write(
            "INSERT INTO users (id, username, password, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, username, password_hash, role, _now()),
        )
        return self.user(user_id)

    @staticmethod
    def _public_user(row: dict) -> dict:
        return {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "createdAt": row["created_at"],
        }

    def user(self, user_id: str) -> dict | None:
        row = self._row("SELECT * FROM users WHERE id = ?", (user_id,))
        return self._public_user(row) if row else None

    def user_by_username(self, username: str) -> dict | None:
        """Il record completo (con l'hash), per chi deve verificare la password."""
        row = self._row("SELECT * FROM users WHERE username = ?", (username,))
        return dict(row) if row else None

    def users(self) -> list[dict]:
        return [self._public_user(r) for r in self._rows("SELECT * FROM users ORDER BY created_at")]

    def update_user(self, user_id: str, **fields) -> dict | None:
        sets, args = [], []
        if fields.get("password"):
            sets.append("password = ?")
            args.append(fields["password"])
        if fields.get("role") in ("admin", "operator"):
            sets.append("role = ?")
            args.append(fields["role"])
        if sets:
            args.append(user_id)
            self._write("UPDATE users SET " + ", ".join(sets) + " WHERE id = ?", tuple(args))
        return self.user(user_id)

    def delete_user(self, user_id: str) -> bool:
        with self._lock:
            self._db.execute("DELETE FROM api_keys WHERE user_id = ?", (user_id,))
            cur = self._db.execute("DELETE FROM users WHERE id = ?", (user_id,))
            self._db.commit()
        return cur.rowcount > 0

    # -- api keys -------------------------------------------------------

    def add_api_key(
        self, user_id: str, name: str, token_hash: str, scopes: list[str] | None = None
    ) -> dict:
        key_id = _id()
        self._write(
            "INSERT INTO api_keys (id, user_id, name, token_hash, scopes, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                key_id,
                user_id,
                (name or "").strip()[:120],
                token_hash,
                json.dumps(scopes or ["all"]),
                _now(),
            ),
        )
        key = self.api_key(key_id)
        assert key is not None
        return key

    @staticmethod
    def _public_api_key(row: dict) -> dict:
        try:
            scopes = json.loads(row["scopes"])
        except (json.JSONDecodeError, TypeError):
            scopes = ["all"]
        return {
            "id": row["id"],
            "userId": row["user_id"],
            "name": row["name"],
            "scopes": scopes,
            "createdAt": row["created_at"],
            "lastUsed": row["last_used"] or 0,
        }

    def api_key(self, key_id: str) -> dict | None:
        row = self._row("SELECT * FROM api_keys WHERE id = ?", (key_id,))
        return self._public_api_key(row) if row else None

    def api_keys(self, user_id: str) -> list[dict]:
        return [
            self._public_api_key(r)
            for r in self._rows(
                "SELECT * FROM api_keys WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            )
        ]

    def api_key_by_token_hash(self, token_hash: str) -> dict | None:
        row = self._row("SELECT * FROM api_keys WHERE token_hash = ?", (token_hash,))
        return dict(row) if row else None

    def delete_api_key(self, key_id: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM api_keys WHERE id = ?", (key_id,))
            self._db.commit()
        return cur.rowcount > 0

    def touch_api_key(self, key_id: str) -> None:
        """Segna l'uso della chiave, senza scrivere su disco a ogni richiesta."""
        now = _now()
        row = self._row("SELECT last_used FROM api_keys WHERE id = ?", (key_id,))
        if row and row["last_used"] and now - float(row["last_used"]) < KEY_TOUCH_INTERVAL:
            return
        self._write("UPDATE api_keys SET last_used = ? WHERE id = ?", (now, key_id))

    # -- cartelle / tag / pin -------------------------------------------

    @staticmethod
    def _label_view(row: dict) -> dict:
        try:
            tags = json.loads(row["tags"])
        except (json.JSONDecodeError, TypeError):
            tags = []
        return {
            "resource": row["resource"],
            "pinned": bool(row["pinned"]),
            "tags": tags,
            "updatedAt": row["updated_at"],
        }

    def label(self, resource: str) -> dict | None:
        row = self._row("SELECT * FROM conversation_labels WHERE resource = ?", (resource,))
        return self._label_view(row) if row else None

    def set_label(
        self, resource: str, pinned: bool | None = None, tags: list[str] | None = None
    ) -> dict:
        current = self.label(resource) or {"pinned": False, "tags": []}
        new_pinned = current["pinned"] if pinned is None else bool(pinned)
        new_tags = (
            current["tags"]
            if tags is None
            else [str(t).strip() for t in tags if str(t).strip()][:20]
        )
        self._write(
            "INSERT OR REPLACE INTO conversation_labels (resource, pinned, tags,"
            " updated_at) VALUES (?, ?, ?, ?)",
            (
                resource,
                int(new_pinned),
                json.dumps(new_tags, ensure_ascii=False),
                _now(),
            ),
        )
        label = self.label(resource)
        assert label is not None
        return label

    def labels(self) -> list[dict]:
        return [
            self._label_view(r)
            for r in self._rows("SELECT * FROM conversation_labels ORDER BY resource")
        ]

    def adopt_orphans(self, owner: str) -> None:
        """Le risorse nate prima del multi-utente diventano dell'amministratore."""
        for table in ("agents", "rooms", "prompts", "workflows", "eval_datasets"):
            self._write(f"UPDATE {table} SET owner = ? WHERE owner = ''", (owner,))

    # -- workflows -------------------------------------------------------

    def add_workflow(self, name: str, graph: dict, owner: str = "") -> dict:
        workflow_id = _id()
        self._write(
            "INSERT INTO workflows (id, name, graph, owner, created_at) VALUES (?, ?, ?, ?, ?)",
            (workflow_id, name, json.dumps(graph, ensure_ascii=False), owner, _now()),
        )
        return _found(self.workflow(workflow_id))

    @staticmethod
    def _public_workflow(row: dict) -> dict:
        return {
            "id": row["id"],
            "name": row["name"],
            "graph": json.loads(row["graph"] or "{}"),
            "owner": row.get("owner", ""),
            "createdAt": row["created_at"],
        }

    def workflow(self, workflow_id: str) -> dict | None:
        row = self._row("SELECT * FROM workflows WHERE id = ?", (workflow_id,))
        return self._public_workflow(row) if row else None

    def workflows(self, owner: str | None = None) -> list[dict]:
        if owner is None:
            rows = self._rows("SELECT * FROM workflows ORDER BY created_at DESC")
        else:
            rows = self._rows(
                "SELECT * FROM workflows WHERE owner = ? ORDER BY created_at DESC",
                (owner,),
            )
        return [self._public_workflow(r) for r in rows]

    def update_workflow(self, workflow_id: str, **fields) -> dict | None:
        sets, args = [], []
        if "name" in fields:
            sets.append("name = ?")
            args.append(fields["name"])
        if "graph" in fields:
            sets.append("graph = ?")
            args.append(json.dumps(fields["graph"], ensure_ascii=False))
        if sets:
            args.append(workflow_id)
            self._write("UPDATE workflows SET " + ", ".join(sets) + " WHERE id = ?", tuple(args))
        return self.workflow(workflow_id)

    def delete_workflow(self, workflow_id: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM workflows WHERE id = ?", (workflow_id,))
            self._db.commit()
        return cur.rowcount > 0

    def spending(self) -> dict:
        """The bill, broken down the two ways anyone actually asks for it.

        By agent and model, because that is where the money goes, and by day,
        because that is when you notice. Both carry how the figures were
        arrived at, so a total made of guesses cannot pass for one made of
        receipts.
        """
        rows = self._rows(
            "SELECT m.agent_id AS agent_id, COALESCE(a.name, m.author) AS name,"
            " COALESCE(a.provider, '') AS provider, COALESCE(a.model, '') AS model,"
            " COUNT(*) AS replies, COALESCE(SUM(m.tokens_in), 0) AS ti,"
            " COALESCE(SUM(m.tokens_out), 0) AS to_,"
            " COALESCE(SUM(m.cache_read), 0) AS cached,"
            " COALESCE(SUM(m.cost_usd), 0) AS cost,"
            " COALESCE(SUM(m.ms), 0) AS ms,"
            " GROUP_CONCAT(DISTINCT m.cost_source) AS sources"
            " FROM messages m LEFT JOIN agents a ON a.id = m.agent_id"
            " WHERE m.role = 'agent'"
            " GROUP BY m.agent_id, name, provider, model"
            " ORDER BY cost DESC, ti DESC"
        )
        by_agent = [
            {
                "agentId": r["agent_id"],
                "name": r["name"],
                "provider": r["provider"],
                "model": r["model"],
                "replies": r["replies"],
                "tokensIn": r["ti"],
                "tokensOut": r["to_"],
                "cacheRead": r["cached"],
                "costUsd": round(r["cost"] or 0, 6),
                "ms": r["ms"],
                "sources": sorted(set((r["sources"] or "").split(",")) - {""}),
            }
            for r in rows
        ]

        by_day = [
            {
                "day": r["day"],
                "replies": r["replies"],
                "tokensIn": r["ti"],
                "tokensOut": r["to_"],
                "cacheRead": r["cached"],
                "costUsd": round(r["cost"] or 0, 6),
            }
            for r in self._rows(
                "SELECT date(m.created_at, 'unixepoch', 'localtime') AS day,"
                " COUNT(*) AS replies, COALESCE(SUM(m.tokens_in), 0) AS ti,"
                " COALESCE(SUM(m.tokens_out), 0) AS to_,"
                " COALESCE(SUM(m.cache_read), 0) AS cached,"
                " COALESCE(SUM(m.cost_usd), 0) AS cost"
                " FROM messages m WHERE m.role = 'agent'"
                " GROUP BY day ORDER BY day DESC LIMIT 30"
            )
        ]

        unknown = (
            self._row(
                "SELECT COUNT(*) AS n FROM messages WHERE role = 'agent'"
                " AND (cost_source = 'sconosciuto' OR cost_source = '')"
            )
            or {}
        )
        return {"byAgent": by_agent, "byDay": by_day, "unpriced": unknown.get("n", 0)}

    REPORT_GROUPS = ("task", "role", "provider", "model", "window")
    _REPORT_GROUPS = {
        "task": "task_id",
        "role": "role",
        "provider": "provider",
        "model": "model",
        "window": "price_window",
    }

    def costs_report(self, group: str = "provider", start: float = 0.0, end: float = 0.0) -> dict:
        """Il registro costi (T-006): spesa, quota a costo zero e risparmio
        mancato, raggruppati come chiede il pannello. Nessun prezzo ricalcolato
        qui: solo somme sui costi gia' scritti in `cost_ledger`.
        """
        from . import pricing  # import locale: evita un ciclo con pricing -> store

        column = self._REPORT_GROUPS.get(group, "provider")
        clauses = ["1 = 1"]
        args: list = []
        if start:
            clauses.append("created_at >= ?")
            args.append(float(start))
        if end:
            clauses.append("created_at <= ?")
            args.append(float(end))
        where = " AND ".join(clauses)

        rows = self._rows(
            f"SELECT COALESCE(NULLIF({column}, ''), '(nessuno)') AS grp,"
            " COUNT(*) AS calls, SUM(CAST(actual_cost AS REAL)) AS cost,"
            " SUM(CASE WHEN CAST(actual_cost AS REAL) = 0 THEN 1 ELSE 0 END) AS free_calls,"
            " SUM(input_tokens) AS ti, SUM(output_tokens) AS to_"
            f" FROM cost_ledger WHERE {where} GROUP BY grp ORDER BY cost DESC",
            tuple(args),
        )

        missed_rows = self._rows(
            "SELECT provider, model, price_window, task_id, role, created_at, actual_cost"
            f" FROM cost_ledger WHERE {where} AND price_window = 'peak'"
            " AND CAST(actual_cost AS REAL) > 0",
            tuple(args),
        )
        missed_by_group: dict[str, float] = {}
        total_missed = 0.0
        for r in missed_rows:
            when = dt.datetime.fromtimestamp(r["created_at"], tz=dt.timezone.utc)
            missed = pricing.missed_saving(r["provider"], r["model"], when, float(r["actual_cost"]))
            total_missed += missed
            key = {
                "task": r.get("task_id", ""),
                "role": r.get("role", ""),
                "provider": r["provider"],
                "model": r["model"],
                "window": r["price_window"],
            }.get(group, r["provider"])
            missed_by_group[key or "(nessuno)"] = (
                missed_by_group.get(key or "(nessuno)", 0.0) + missed
            )

        total_cost = sum((r["cost"] or 0) for r in rows)
        total_calls = sum(r["calls"] for r in rows)
        total_free = sum(r["free_calls"] for r in rows)
        groups = [
            {
                "group": r["grp"],
                "calls": r["calls"],
                "costUsd": round(r["cost"] or 0, 6),
                "freeCalls": r["free_calls"],
                "tokensIn": r["ti"] or 0,
                "tokensOut": r["to_"] or 0,
                "missedSavingUsd": round(missed_by_group.get(r["grp"], 0.0), 6),
            }
            for r in rows
        ]
        return {
            "group": group,
            "groups": groups,
            "totalCostUsd": round(total_cost, 6),
            "totalCalls": total_calls,
            "freeCalls": total_free,
            "freeShare": round(total_free / total_calls, 4) if total_calls else 0.0,
            "missedSavingUsd": round(total_missed, 6),
        }

    def metrics(self, days: int = 30) -> dict:
        """La salute del lavoro in un colpo: costo, latenza, qualita' ed errori.

        Qui non c'e' una sola classifica: il costo e la latenza vengono dai
        messaggi, gli errori dalle tracce, la qualita' dai voti delle prove.
        """
        summary = (
            self._row(
                "SELECT COUNT(*) AS replies, COALESCE(SUM(cost_usd), 0) AS cost,"
                " COALESCE(AVG(ms), 0) AS ms_avg,"
                " COALESCE(SUM(tokens_in), 0) AS ti,"
                " COALESCE(SUM(tokens_out), 0) AS to_"
                " FROM messages WHERE role = 'agent'"
            )
            or {}
        )

        by_day = [
            {
                "day": r["day"],
                "replies": r["replies"],
                "costUsd": round(r["cost"] or 0, 6),
                "msAvg": int(r["ms_avg"] or 0),
                "tokensIn": r["ti"],
                "tokensOut": r["to_"],
            }
            for r in self._rows(
                "SELECT date(created_at, 'unixepoch', 'localtime') AS day,"
                " COUNT(*) AS replies, COALESCE(SUM(cost_usd), 0) AS cost,"
                " COALESCE(AVG(ms), 0) AS ms_avg,"
                " COALESCE(SUM(tokens_in), 0) AS ti, COALESCE(SUM(tokens_out), 0) AS to_"
                " FROM messages WHERE role = 'agent'"
                " GROUP BY day ORDER BY day DESC LIMIT ?",
                (int(days),),
            )
        ]

        by_model = [
            {
                "provider": r["provider"],
                "model": r["model"],
                "replies": r["replies"],
                "costUsd": round(r["cost"] or 0, 6),
                "msAvg": int(r["ms_avg"] or 0),
                "tokensIn": r["ti"],
                "tokensOut": r["to_"],
            }
            for r in self._rows(
                "SELECT COALESCE(a.provider, '') AS provider,"
                " COALESCE(a.model, '') AS model, COUNT(*) AS replies,"
                " COALESCE(SUM(m.cost_usd), 0) AS cost, COALESCE(AVG(m.ms), 0) AS ms_avg,"
                " COALESCE(SUM(m.tokens_in), 0) AS ti, COALESCE(SUM(m.tokens_out), 0) AS to_"
                " FROM messages m LEFT JOIN agents a ON a.id = m.agent_id"
                " WHERE m.role = 'agent' GROUP BY provider, model ORDER BY cost DESC"
            )
        ]

        errors = (
            self._row(
                "SELECT COUNT(*) AS total,"
                " COALESCE(SUM(CASE WHEN error != '' THEN 1 ELSE 0 END), 0) AS errored"
                " FROM spans WHERE kind = 'modello'"
            )
            or {}
        )
        total = errors.get("total") or 0
        errored = errors.get("errored") or 0

        graded, score_sum = 0, 0.0
        by_agent: dict[str, list] = {}
        for evaluation in self.evaluations(limit=200):
            for result in evaluation.get("results") or []:
                score = result.get("score")
                if not isinstance(score, (int, float)):
                    continue
                name = result.get("agent") or "?"
                by_agent.setdefault(name, [0, 0.0])
                by_agent[name][0] += 1
                by_agent[name][1] += float(score)
                graded += 1
                score_sum += float(score)
        quality = [
            {"agent": name, "graded": pair[0], "scoreAvg": round(pair[1] / pair[0], 2)}
            for name, pair in sorted(by_agent.items(), key=lambda kv: -kv[1][1] / kv[1][0])
        ]

        return {
            "summary": {
                "replies": summary.get("replies", 0),
                "costUsd": round(summary.get("cost") or 0, 6),
                "msAvg": int(summary.get("ms_avg") or 0),
                "tokensIn": summary.get("ti", 0),
                "tokensOut": summary.get("to_", 0),
            },
            "byDay": by_day,
            "byModel": by_model,
            "quality": quality,
            "qualityAvg": round(score_sum / graded, 2) if graded else None,
            "errors": {
                "errored": errored,
                "total": total,
                "rate": round(errored / total, 4) if total else 0.0,
            },
        }

    # -- allegati ------------------------------------------------------

    def add_attachment(
        self,
        message_id: str,
        name: str,
        mime: str,
        size: int,
        path: str = "",
        text: str = "",
    ) -> dict:
        """Lega un file a un messaggio. Il file sta sul disco, non nel database."""
        new_id = _id()
        self._write(
            "INSERT INTO attachments (id, message_id, at, name, mime, size,"
            " path, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id,
                message_id,
                _now(),
                name[:200],
                mime[:80],
                int(size),
                path,
                (text or "")[:200_000],
            ),
        )
        return {
            "id": new_id,
            "messageId": message_id,
            "name": name,
            "mime": mime,
            "size": size,
            "path": path,
            "text": text,
        }

    def attachments_of(self, message_id: str) -> list[dict]:
        return [
            {
                "id": r["id"],
                "messageId": r["message_id"],
                "name": r["name"],
                "mime": r["mime"],
                "size": r["size"],
                "path": r["path"],
                "text": r["text"],
            }
            for r in self._rows(
                "SELECT * FROM attachments WHERE message_id = ? ORDER BY at",
                (message_id,),
            )
        ]

    def attachments_in(self, thread: str) -> dict[str, list[dict]]:
        """Tutti gli allegati di un filo, in una interrogazione sola."""
        rows = self._rows(
            "SELECT a.* FROM attachments a JOIN messages m ON m.id = a.message_id"
            " WHERE m.thread = ? ORDER BY a.at",
            (thread,),
        )
        out: dict[str, list[dict]] = {}
        for row in rows:
            out.setdefault(row["message_id"], []).append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "mime": row["mime"],
                    "size": row["size"],
                }
            )
        return out

    # -- prove di valutazione -------------------------------------------

    def _evaluation_view(self, row: dict) -> dict:
        return {
            "id": row["id"],
            "at": row["at"],
            "state": row["state"],
            "tasks": row["tasks"],
            "agents": json.loads(row["agents"] or "[]"),
            "results": json.loads(row["results"] or "[]"),
            "finishedAt": row["finished_at"],
            "evalType": row["eval_type"],
        }

    def add_evaluation(
        self, tasks: int, agent_names: list[str], eval_type: str = "general"
    ) -> dict:
        new_id = _id()
        self._write(
            "INSERT INTO evaluations (id, at, tasks, agents, eval_type) VALUES (?, ?, ?, ?, ?)",
            (
                new_id,
                _now(),
                int(tasks),
                json.dumps(list(agent_names), ensure_ascii=False),
                eval_type or "general",
            ),
        )
        return _found(self.evaluation(new_id))

    def evaluation(self, evaluation_id: str) -> dict | None:
        row = self._row("SELECT * FROM evaluations WHERE id = ?", (evaluation_id,))
        return self._evaluation_view(row) if row else None

    def evaluations(self, limit: int = 20, eval_type: str = "") -> list[dict]:
        """Le prove piu' recenti, filtrabili per `eval_type` (RFC-009 SS3.5, T-018c1)."""
        if eval_type:
            rows = self._rows(
                "SELECT * FROM evaluations WHERE eval_type = ? ORDER BY at DESC LIMIT ?",
                (eval_type, int(limit)),
            )
        else:
            rows = self._rows("SELECT * FROM evaluations ORDER BY at DESC LIMIT ?", (int(limit),))
        return [self._evaluation_view(r) for r in rows]

    def update_evaluation(
        self, evaluation_id: str, results: list[dict], state: str = ""
    ) -> dict | None:
        if not self.evaluation(evaluation_id):
            return None
        sets = ["results = ?"]
        args: list = [json.dumps(results, ensure_ascii=False)]
        if state:
            sets.append("state = ?")
            args.append(state)
            if state != "in corso":
                sets.append("finished_at = ?")
                args.append(_now())
        args.append(evaluation_id)
        self._write("UPDATE evaluations SET " + ", ".join(sets) + " WHERE id = ?", tuple(args))
        return self.evaluation(evaluation_id)

    def annotate_evaluation(
        self, evaluation_id: str, index: int, score, comment: str = ""
    ) -> dict | None:
        """Un giudizio umano su una risposta gia' raccolta in una prova.

        `score` puo' essere un numero (0-10) o una parola (buona/brutta/...).
        E' il pezzo che il conto non puo' dare: la qualita' la decide chi legge.
        """
        row = self._row("SELECT * FROM evaluations WHERE id = ?", (evaluation_id,))
        if not row:
            return None
        results = json.loads(row["results"] or "[]")
        try:
            target = results[int(index)]
        except (IndexError, ValueError, TypeError):
            return None
        target["humanScore"] = score
        target["humanComment"] = (comment or "").strip()
        self._write(
            "UPDATE evaluations SET results = ? WHERE id = ?",
            (json.dumps(results, ensure_ascii=False), evaluation_id),
        )
        return self.evaluation(evaluation_id)

    # -- dataset di valutazione ------------------------------------------

    def _eval_dataset_view(self, row: dict) -> dict:
        return {
            "id": row["id"],
            "name": row["name"],
            "criteria": row["criteria"],
            "tasks": json.loads(row["tasks"] or "[]"),
            "owner": row.get("owner", ""),
            "at": row["at"],
        }

    def add_eval_dataset(
        self, name: str, tasks: list[str], criteria: str = "", owner: str = ""
    ) -> dict:
        dataset_id = _id()
        self._write(
            "INSERT INTO eval_datasets (id, at, name, criteria, tasks, owner)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                dataset_id,
                _now(),
                (name or "").strip(),
                (criteria or "").strip(),
                json.dumps([t for t in tasks if str(t).strip()], ensure_ascii=False),
                owner,
            ),
        )
        return _found(self.eval_dataset(dataset_id))

    def eval_dataset(self, dataset_id: str) -> dict | None:
        row = self._row("SELECT * FROM eval_datasets WHERE id = ?", (dataset_id,))
        return self._eval_dataset_view(row) if row else None

    def eval_datasets(self, owner: str | None = None) -> list[dict]:
        if owner is None:
            rows = self._rows("SELECT * FROM eval_datasets ORDER BY at DESC")
        else:
            rows = self._rows(
                "SELECT * FROM eval_datasets WHERE owner = ? ORDER BY at DESC", (owner,)
            )
        return [self._eval_dataset_view(r) for r in rows]

    def update_eval_dataset(self, dataset_id: str, **fields) -> dict | None:
        if not self.eval_dataset(dataset_id):
            return None
        allowed = {"name": "name", "criteria": "criteria", "tasks": "tasks"}
        sets, args = [], []
        for key, column in allowed.items():
            if key not in fields:
                continue
            value = fields[key]
            if key == "tasks":
                value = json.dumps([t for t in value if str(t).strip()], ensure_ascii=False)
            sets.append(column + " = ?")
            args.append(value)
        if not sets:
            return self.eval_dataset(dataset_id)
        args.append(dataset_id)
        self._write("UPDATE eval_datasets SET " + ", ".join(sets) + " WHERE id = ?", tuple(args))
        return self.eval_dataset(dataset_id)

    def delete_eval_dataset(self, dataset_id: str) -> bool:
        if not self.eval_dataset(dataset_id):
            return False
        self._write("DELETE FROM eval_datasets WHERE id = ?", (dataset_id,))
        return True

    # -- tracce ad albero ------------------------------------------------

    def _span_view(self, row: dict) -> dict:
        return {
            "id": row["id"],
            "traceId": row["trace_id"],
            "parentId": row["parent_id"],
            "at": row["at"],
            "kind": row["kind"],
            "name": row["name"],
            "agentId": row["agent_id"],
            "agentName": row["agent_name"],
            "model": row["model"],
            "input": row["input"],
            "output": row["output"],
            "tokensIn": row["tokens_in"],
            "tokensOut": row["tokens_out"],
            "costUsd": row["cost_usd"],
            "ms": row["ms"],
            "error": row["error"],
            "thread": row["thread"],
            "eventKind": row["event_kind"],
            "riskLevel": row["risk_level"],
        }

    def add_span(
        self,
        trace_id: str,
        parent_id: str = "",
        kind: str = "modello",
        name: str = "",
        agent: dict | None = None,
        model: str = "",
        input: str = "",
        output: str = "",
        ms: int = 0,
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        error: str = "",
        thread: str = "",
        span_id: str = "",
        event_kind: str = "",
        risk_level: str = "",
    ) -> dict:
        """Una tappa dentro una traccia: una chiamata al modello o a uno strumento.

        `event_kind`/`risk_level` (RFC-009 SS3.6, T-018c1): se non passati esplicitamente
        si derivano in modo deterministico — `event_kind` da `kind` (`derive_event_kind`);
        `risk_level` resta 'low' salvo un errore, che lo porta a 'medium' (nessuna
        valutazione del rischio reale esiste oggi a livello di span: e' un default
        dichiarato, non una misura)."""
        agent = agent or {}
        new_id = span_id or _id()
        event_kind = event_kind if event_kind in EVENT_KINDS else derive_event_kind(kind)
        risk_level = risk_level if risk_level in RISK_LEVELS else ("medium" if error else "low")
        self._write(
            "INSERT INTO spans (id, trace_id, parent_id, at, kind, name, agent_id,"
            " agent_name, model, input, output, tokens_in, tokens_out, cost_usd,"
            " ms, error, thread, event_kind, risk_level)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                new_id,
                trace_id,
                parent_id,
                _now(),
                kind,
                name or "",
                agent.get("id", ""),
                agent.get("name", ""),
                model or agent.get("model", ""),
                (input or "")[:4000],
                (output or "")[:4000],
                int(tokens_in or 0),
                int(tokens_out or 0),
                float(cost_usd or 0),
                int(ms or 0),
                (error or "")[:500],
                thread,
                event_kind,
                risk_level,
            ),
        )
        return _found(self.span(new_id))

    def span(self, span_id: str) -> dict | None:
        row = self._row("SELECT * FROM spans WHERE id = ?", (span_id,))
        return self._span_view(row) if row else None

    def spans_for_trace(self, trace_id: str) -> list[dict]:
        return [
            self._span_view(r)
            for r in self._rows("SELECT * FROM spans WHERE trace_id = ? ORDER BY at", (trace_id,))
        ]

    def events(
        self, kind: str = "", risk_level: str = "", since: float = 0.0, limit: int = 100
    ) -> list[dict]:
        """Eventi discreti e tipizzati (RFC-009 SS3.6, T-018c1): filtro lato database
        su `event_kind`/`risk_level`/`since` (indici dedicati), mai l'intera tabella
        `spans` letta in memoria. Paginazione con limite massimo."""
        limit = max(1, min(int(limit or 100), MAX_OBSERVABILITY_EVENTS))
        clauses: list[str] = []
        args: list = []
        if kind:
            clauses.append("event_kind = ?")
            args.append(kind)
        if risk_level:
            clauses.append("risk_level = ?")
            args.append(risk_level)
        if since:
            clauses.append("at >= ?")
            args.append(float(since))
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._rows(f"SELECT * FROM spans{where} ORDER BY at DESC LIMIT ?", (*args, limit))
        return [self._span_view(r) for r in rows]

    def traces(self, limit: int = 50) -> list[dict]:
        """Le tracce recenti, ognuna con il suo riassunto (span, costo, tempo)."""
        rows = self._rows(
            "SELECT * FROM spans WHERE kind = 'traccia' ORDER BY at DESC LIMIT ?",
            (int(limit),),
        )
        out = []
        for row in rows:
            view = self._span_view(row)
            stats = self._row(
                "SELECT COUNT(*) AS n, COALESCE(SUM(cost_usd), 0) AS cost,"
                " COALESCE(SUM(ms), 0) AS ms FROM spans WHERE trace_id = ?",
                (row["id"],),
            )
            if stats:
                view["spans"] = stats["n"] or 0
                view["costUsd"] = round(stats["cost"] or 0, 6)
                view["ms"] = stats["ms"] or 0
            out.append(view)
        return out

    # -- agenti su orario ----------------------------------------------

    def _schedule_view(self, row: dict) -> dict:
        return {
            "id": row["id"],
            "at": row["at"],
            "agentId": row["agent_id"],
            "prompt": row["prompt"],
            "everyMin": row["every_min"],
            "atHhmm": row["at_hhmm"],
            "enabled": bool(row["enabled"]),
            "lastRun": row["last_run"],
            "nextRun": row["next_run"],
            "lastWhy": row["last_why"],
            # T-007 (RFC-004): campi dei lavori pianificati in fascia economica.
            # Vuoti/zero per gli orari semplici, che restano invariati.
            "kind": row["kind"] or "",
            "priority": row["priority"] or "normal",
            "deadlineUtc": row["deadline_utc"] or "",
            "provider": row["provider"] or "",
            "model": row["model"] or "",
            "maxEstimatedCost": row["max_estimated_cost"] or 0,
            "estimatedCostNow": row["estimated_cost_now"] or 0,
            "estimatedCostScheduled": row["estimated_cost_scheduled"] or 0,
            "estimatedSavings": row["estimated_savings"] or 0,
            "requiresConfirmation": bool(row["requires_confirmation"]),
            "userTimezone": row["user_timezone"] or "Europe/Rome",
            "providerTimezone": row["provider_timezone"] or "UTC",
            "status": row["status"] or "",
        }

    def schedules(self) -> list[dict]:
        return [self._schedule_view(r) for r in self._rows("SELECT * FROM schedules ORDER BY at")]

    def schedule(self, schedule_id: str) -> dict | None:
        row = self._row("SELECT * FROM schedules WHERE id = ?", (schedule_id,))
        return self._schedule_view(row) if row else None

    def add_schedule(
        self,
        agent_id: str,
        prompt: str,
        every_min: int = 0,
        at_hhmm: str = "",
        next_run: float = 0,
        kind: str = "",
        priority: str = "normal",
        deadline_utc: str = "",
        provider: str = "",
        model: str = "",
        max_estimated_cost: float = 0.0,
        user_timezone: str = "Europe/Rome",
        status: str = "",
    ) -> dict:
        new_id = _id()
        self._write(
            "INSERT INTO schedules (id, at, agent_id, prompt, every_min, at_hhmm, next_run,"
            " kind, priority, deadline_utc, provider, model, max_estimated_cost,"
            " user_timezone, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id,
                _now(),
                agent_id,
                (prompt or "").strip(),
                int(every_min or 0),
                at_hhmm or "",
                float(next_run or 0),
                kind or "",
                priority or "normal",
                deadline_utc or "",
                provider or "",
                model or "",
                float(max_estimated_cost or 0),
                user_timezone or "Europe/Rome",
                status or "",
            ),
        )
        return _found(self.schedule(new_id))

    def update_schedule(self, schedule_id: str, **fields) -> dict | None:
        if not self.schedule(schedule_id):
            return None
        allowed = {
            "prompt": "prompt",
            "everyMin": "every_min",
            "atHhmm": "at_hhmm",
            "enabled": "enabled",
            "lastRun": "last_run",
            "nextRun": "next_run",
            "lastWhy": "last_why",
            "agentId": "agent_id",
            "kind": "kind",
            "priority": "priority",
            "deadlineUtc": "deadline_utc",
            "provider": "provider",
            "model": "model",
            "maxEstimatedCost": "max_estimated_cost",
            "estimatedCostNow": "estimated_cost_now",
            "estimatedCostScheduled": "estimated_cost_scheduled",
            "estimatedSavings": "estimated_savings",
            "requiresConfirmation": "requires_confirmation",
            "userTimezone": "user_timezone",
            "providerTimezone": "provider_timezone",
            "status": "status",
        }
        sets, args = [], []
        for key, column in allowed.items():
            if key not in fields:
                continue
            value = fields[key]
            if key in ("enabled", "requiresConfirmation"):
                value = 1 if value else 0
            sets.append(column + " = ?")
            args.append(value)
        if not sets:
            return self.schedule(schedule_id)
        args.append(schedule_id)
        self._write("UPDATE schedules SET " + ", ".join(sets) + " WHERE id = ?", tuple(args))
        return self.schedule(schedule_id)

    def delete_schedule(self, schedule_id: str) -> bool:
        if not self.schedule(schedule_id):
            return False
        self._write("DELETE FROM schedules WHERE id = ?", (schedule_id,))
        return True

    # -- confronto affiancato ------------------------------------------

    def _comparison_view(self, row: dict) -> dict:
        return {
            "id": row["id"],
            "at": row["at"],
            "prompt": row["prompt"],
            "agents": json.loads(row["agents"] or "[]"),
            "winnerId": row["winner_id"],
            "winnerName": row["winner_name"],
            "why": row["why"],
            "decidedAt": row["decided_at"],
            "thread": "confronto:" + row["id"],
        }

    def add_comparison(self, prompt: str, agent_ids: list[str]) -> dict:
        """Apre un confronto: la stessa domanda, piu' modelli, un solo filo."""
        new_id = _id()
        self._write(
            "INSERT INTO comparisons (id, at, prompt, agents) VALUES (?, ?, ?, ?)",
            (
                new_id,
                _now(),
                (prompt or "").strip(),
                json.dumps(list(agent_ids), ensure_ascii=False),
            ),
        )
        return _found(self.comparison(new_id))

    def comparison(self, comparison_id: str) -> dict | None:
        row = self._row("SELECT * FROM comparisons WHERE id = ?", (comparison_id,))
        return self._comparison_view(row) if row else None

    def comparisons(self, limit: int = 50) -> list[dict]:
        return [
            self._comparison_view(r)
            for r in self._rows("SELECT * FROM comparisons ORDER BY at DESC LIMIT ?", (int(limit),))
        ]

    def decide_comparison(self, comparison_id: str, winner_id: str, why: str = "") -> dict | None:
        """Registra quale risposta hai preferito e aggiorna l'arena.

        Non e' un voto fine a se stesso: una preferenza dichiarata fra due
        risposte alla stessa domanda e' esattamente la coppia che serve per
        addestrare, e qui nasce gia' etichettata da te. In piu' diventa un
        incontro d'arena: il rating del vincitore sale e quello degli altri
        scende, tanto piu' quanto il risultato era inatteso.
        """
        comparison = self.comparison(comparison_id)
        if not comparison:
            return None
        winner = self.agent(winner_id) or {}
        self._write(
            "UPDATE comparisons SET winner_id = ?, winner_name = ?, why = ?,"
            " decided_at = ? WHERE id = ?",
            (
                winner_id,
                winner.get("name", ""),
                (why or "")[:300],
                _now(),
                comparison_id,
            ),
        )
        agent_ids = comparison["agents"] or []
        if winner_id and winner_id in agent_ids:
            winner_key = _model_key(winner)
            for loser_id in agent_ids:
                if loser_id == winner_id:
                    continue
                self._record_duel(winner_id, loser_id)
                loser = self.agent(loser_id) or {}
                loser_key = _model_key(loser)
                if winner_key and loser_key and winner_key != loser_key:
                    self._record_duel(winner_key, loser_key, kind="model")
        return self.comparison(comparison_id)

    # -- arena ----------------------------------------------------------

    def _rating_row(self, kind: str, ref: str) -> dict:
        row = self._row("SELECT * FROM ratings WHERE kind = ? AND ref = ?", (kind, ref))
        if row is not None:
            return row
        return {
            "kind": kind,
            "ref": ref,
            "rating": INITIAL,
            "matches": 0,
            "wins": 0,
            "losses": 0,
            "updated_at": 0.0,
        }

    def _write_rating(
        self, kind: str, ref: str, rating: float, matches: int, wins: int, losses: int
    ) -> None:
        self._write(
            "INSERT INTO ratings (kind, ref, rating, matches, wins, losses,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(kind, ref) DO UPDATE SET rating = excluded.rating,"
            " matches = excluded.matches, wins = excluded.wins,"
            " losses = excluded.losses, updated_at = excluded.updated_at",
            (kind, ref, rating, matches, wins, losses, _now()),
        )

    def _record_duel(self, winner_ref: str, loser_ref: str, kind: str = "agent") -> None:
        """Un incontro vinto: i due rating si muovono con la formula di Elo."""
        winner = self._rating_row(kind, winner_ref)
        loser = self._rating_row(kind, loser_ref)
        new_winner, new_loser = duel(winner["rating"], loser["rating"], True)
        self._write_rating(
            kind,
            winner_ref,
            new_winner,
            winner["matches"] + 1,
            winner["wins"] + 1,
            winner["losses"],
        )
        self._write_rating(
            kind,
            loser_ref,
            new_loser,
            loser["matches"] + 1,
            loser["wins"],
            loser["losses"] + 1,
        )

    def ratings(self, kind: str = "agent") -> list[dict]:
        """La classifica dell'arena: rating, incontri, vittorie.

        Per gli agenti (kind="agent") il nome e il modello vengono dall'agente;
        per i modelli (kind="model") il riferimento e' «provider/modello» e
        viene scomposto qui.
        """
        if kind == "agent":
            rows = self._rows(
                "SELECT r.kind, r.ref, r.rating, r.matches, r.wins, r.losses,"
                " r.updated_at, a.name AS name, a.provider AS provider,"
                " a.model AS model"
                " FROM ratings r LEFT JOIN agents a ON a.id = r.ref"
                " WHERE r.kind = ?"
                " ORDER BY r.rating DESC, r.matches DESC, r.wins DESC",
                (kind,),
            )
            return [
                {
                    "kind": row["kind"],
                    "ref": row["ref"],
                    "rating": round(row["rating"], 1),
                    "matches": row["matches"],
                    "wins": row["wins"],
                    "losses": row["losses"],
                    "updatedAt": row["updated_at"],
                    "name": row["name"] or row["ref"],
                    "provider": row["provider"] or "",
                    "model": row["model"] or "",
                }
                for row in rows
            ]
        rows = self._rows(
            "SELECT * FROM ratings WHERE kind = ? ORDER BY rating DESC, matches DESC, wins DESC",
            (kind,),
        )
        out = []
        for row in rows:
            provider, _, model = (row["ref"] or "").partition("/")
            out.append(
                {
                    "kind": row["kind"],
                    "ref": row["ref"],
                    "rating": round(row["rating"], 1),
                    "matches": row["matches"],
                    "wins": row["wins"],
                    "losses": row["losses"],
                    "updatedAt": row["updated_at"],
                    "name": model or row["ref"],
                    "provider": provider,
                    "model": model,
                }
            )
        return out

    # -- ricerca nelle conversazioni -----------------------------------

    def search_messages(
        self,
        query: str,
        limit: int = 60,
        thread: str = "",
        author: str = "",
        role: str = "",
    ) -> list[dict]:
        """Cerca una frase fra tutto quello che e' stato detto.

        Niente indice a parte: i messaggi si scrivono a raffica mentre una
        risposta scorre, e un indice da tenere allineato a ogni pezzo di testo
        costerebbe proprio sulla strada piu' calda del programma. Su un hub
        locale — decine di migliaia di righe, non miliardi — una LIKE su una
        tabella indicizzata per filo risponde in millisecondi, e funziona su
        qualunque SQLite, anche uno compilato senza FTS5.

        Le parole si sommano: chi cerca «errore chiave» vuole le righe che
        contengono tutte e due, non quelle che ne contengono una.
        """
        words = [w for w in (query or "").split() if len(w) > 1][:6]
        if not words:
            return []
        clauses = ["text LIKE ?" for _ in words]
        args: list = ["%" + w + "%" for w in words]
        if thread:
            clauses.append("thread = ?")
            args.append(thread)
        if author:
            clauses.append("author = ?")
            args.append(author)
        if role:
            clauses.append("role = ?")
            args.append(role)
        args.append(int(limit))
        rows = self._rows(
            "SELECT id, thread, role, author, agent_id, text, created_at"
            " FROM messages WHERE " + " AND ".join(clauses) + " ORDER BY created_at DESC LIMIT ?",
            tuple(args),
        )
        first = words[0].lower()
        out = []
        for row in rows:
            text = row["text"] or ""
            where = text.lower().find(first)
            start = max(0, where - 60)
            snippet = text[start : start + 220].replace("\n", " ")
            out.append(
                {
                    "id": row["id"],
                    "thread": row["thread"],
                    "role": row["role"],
                    "author": row["author"],
                    "agentId": row["agent_id"],
                    "at": row["created_at"],
                    "snippet": ("…" if start else "")
                    + snippet
                    + ("…" if len(text) > start + 220 else ""),
                }
            )
        return out

    # -- coda di compiti -----------------------------------------------

    STATI_COMPITO = ("da fare", "in corso", "fatta", "bloccata")
    # In cima quello che sta succedendo adesso, in fondo quello che e' chiuso:
    # chi guarda la coda vuole sapere prima dove sono le mani, poi cosa resta.
    ORDINE_COMPITI = ("in corso", "da fare", "bloccata", "fatta")

    def _task_view(self, row: dict) -> dict:
        return {
            "id": row["id"],
            "at": row["at"],
            "updatedAt": row["updated_at"],
            "title": row["title"],
            "detail": row["detail"],
            "state": row["state"],
            "ownerId": row["owner_id"],
            "ownerName": row["owner_name"],
            "author": row["author"],
            "missionId": row["mission_id"],
            "position": row["position"],
        }

    def tasks(self, limit: int = 300) -> list[dict]:
        """La coda intera: prima quello che resta da fare, poi il fatto."""
        order = {name: index for index, name in enumerate(self.ORDINE_COMPITI)}
        rows = self._rows("SELECT * FROM tasks ORDER BY position, at LIMIT ?", (int(limit),))
        rows.sort(key=lambda r: (order.get(r["state"], 9), r["position"], r["at"]))
        return [self._task_view(row) for row in rows]

    def task(self, task_id: str) -> dict | None:
        row = self._row("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return self._task_view(row) if row else None

    def add_task(
        self,
        title: str,
        detail: str = "",
        state: str = "da fare",
        owner_id: str = "",
        owner_name: str = "",
        author: str = "operatore",
        mission_id: str = "",
    ) -> dict:
        """Aggiunge un compito in fondo alla coda."""
        title = (title or "").strip()
        if not title:
            raise ValueError("un compito senza titolo non e' un compito")
        if state not in self.STATI_COMPITO:
            state = "da fare"
        now = _now()
        last = self._row("SELECT MAX(position) AS p FROM tasks") or {}
        task_id = _id()
        self._write(
            "INSERT INTO tasks (id, at, updated_at, title, detail, state,"
            " owner_id, owner_name, author, mission_id, position)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task_id,
                now,
                now,
                title[:300],
                (detail or "")[:2000],
                state,
                owner_id,
                owner_name,
                author or "operatore",
                mission_id,
                float(last.get("p") or 0) + 1,
            ),
        )
        return _found(self.task(task_id))

    def update_task(self, task_id: str, **fields) -> dict | None:
        """Cambia stato, titolo, dettaglio o incaricato. Tocca l'ora sempre."""
        if not self.task(task_id):
            return None
        allowed = {
            "title": "title",
            "detail": "detail",
            "state": "state",
            "ownerId": "owner_id",
            "ownerName": "owner_name",
            "position": "position",
        }
        sets, args = [], []
        for key, column in allowed.items():
            if key not in fields:
                continue
            value = fields[key]
            if key == "state" and value not in self.STATI_COMPITO:
                continue
            sets.append(column + " = ?")
            args.append(value if key == "position" else str(value or ""))
        if not sets:
            return self.task(task_id)
        sets.append("updated_at = ?")
        args.append(_now())
        args.append(task_id)
        self._write("UPDATE tasks SET " + ", ".join(sets) + " WHERE id = ?", tuple(args))
        return self.task(task_id)

    def delete_task(self, task_id: str) -> bool:
        if not self.task(task_id):
            return False
        self._write("DELETE FROM tasks WHERE id = ?", (task_id,))
        return True

    def clear_done_tasks(self) -> int:
        """Toglie dalla coda cio' che e' finito. Il registro resta."""
        done = [t for t in self.tasks(1000) if t["state"] == "fatta"]
        if done:
            self._write("DELETE FROM tasks WHERE state = 'fatta'")
        return len(done)

    def missions(self) -> list[dict]:
        """The missions that were run, taken from their own threads.

        A mission has no table of its own: it is a thread like any other, and
        deriving the list from the messages means there is one place where the
        truth lives instead of two that can disagree.
        """
        out = []
        for row in self._rows(
            "SELECT thread, MIN(created_at) AS started, COUNT(*) AS n"
            " FROM messages WHERE thread LIKE 'mission:%'"
            " GROUP BY thread ORDER BY started DESC"
        ):
            first = (
                self._row(
                    "SELECT text FROM messages WHERE thread = ? ORDER BY created_at LIMIT 1",
                    (row["thread"],),
                )
                or {}
            )
            # Chiusa o no si legge dal filo stesso: e' li' che la missione ha
            # scritto la propria ultima riga. Se quella riga non c'e', la
            # missione e' rimasta a meta' — di solito per un riavvio.
            closed = self._row(
                "SELECT 1 AS yes FROM messages WHERE thread = ?"
                " AND text LIKE 'Missione chiusa%' LIMIT 1",
                (row["thread"],),
            )
            title = first.get("text") or "missione"
            boss, objective = "", title
            if title.startswith("Missione affidata a ") and ":" in title:
                head, objective = title.split(":", 1)
                boss = head[len("Missione affidata a ") :].strip()
                objective = objective.strip()
            out.append(
                {
                    "id": row["thread"].split(":", 1)[1],
                    "thread": row["thread"],
                    "title": title,
                    "objective": objective,
                    "boss": boss,
                    "closed": bool(closed),
                    "messages": row["n"],
                    "startedAt": row["started"],
                }
            )
        return out

    def context(self, thread: str, limit: int = 200) -> list[dict]:
        """The part of a thread an agent still has to read.

        Everything from the most recent summary onwards, the summary included.
        Before the first compaction this is simply the whole conversation, so
        callers do not need to know whether one ever happened.
        """
        rows = self._rows(
            "SELECT * FROM messages WHERE thread = ? AND created_at >="
            " (SELECT COALESCE(MAX(created_at), 0) FROM messages"
            "  WHERE thread = ? AND role = 'summary')"
            " ORDER BY created_at DESC LIMIT ?",
            (thread, thread, limit),
        )
        rows.reverse()
        return [self._message(r) for r in rows]

    def clear_thread(self, thread: str) -> None:
        self._write("DELETE FROM messages WHERE thread = ?", (thread,))

    def totals(self) -> dict:
        row = (
            self._row(
                "SELECT COUNT(*) AS n, COALESCE(SUM(tokens_in), 0) AS ti,"
                " COALESCE(SUM(tokens_out), 0) AS to_,"
                " COALESCE(SUM(cache_read), 0) AS cached,"
                " COALESCE(SUM(cost_usd), 0) AS cost"
                " FROM messages"
            )
            or {}
        )
        return {
            "messages": row.get("n", 0),
            "tokensIn": row.get("ti", 0),
            "tokensOut": row.get("to_", 0),
            "cacheRead": row.get("cached", 0),
            "costUsd": round(row.get("cost", 0) or 0, 4),
        }
