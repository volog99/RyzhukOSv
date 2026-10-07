"""RYZHUK Code Memory V1 (T-009, RFC-006): trova e riusa in millisecondi i
pezzi di codice gia' verificati, senza letture massive.

Sorgente di verita': i file `piece.yml` sotto `docs/code-memory/pieces/<id>/`
nel repository del sito. Questo modulo li legge (formato YAML ridotto,
controllato in scrittura solo da noi: niente dipendenza nuova) e mantiene un
indice locale in SQLite (`data/hub.sqlite3`, tabella `code_memory` + FTS5)
per interrogarli senza rileggere i file a ogni domanda.

Ricerca sempre in tre passi, mai il contrario (PRECISION_ENGINEERING.md
SS4.35.14): filtro sui metadati -> full-text FTS5 -> embedding opzionale.
Le sette query predefinite (SS4.35.17 / RFC-006 SS3) sono funzioni sopra
`CodeMemory.search`. `registry.md`, nel repository del sito, e' generato da
`reindex`: non si scrive a mano (requisito 1 di RFC-006).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from . import embeddings
from .contracts.code_memory import (
    ALLOWED_TRANSITIONS,
    STATUSES,
    CodePiece,
    CodePieceUsage,
)
from .contracts.common import ContractValidationError

MAX_RESULTS = 5  # mai piu' di 5 candidati per risposta (RFC-006 SS3)
SIMILARITY_FLOOR = 0.05

_INDEXED_FIELDS = (
    "piece_id",
    "name",
    "type",
    "asset_level",
    "status",
    "language",
    "framework",
    "runtime",
    "project_scope",
    "contract_ids",
    "capability_ids",
    "search_keys",
    "facet_tags",
    "domain_tags",
    "customer_use_case_tags",
    "source_mode",
    "owner_authorized",
    "reuse_level",
    "inputs",
    "outputs",
    "dependencies",
    "required_env",
    "files",
    "entrypoints",
    "tests",
    "test_status",
    "last_sandbox_result",
    "usage_count",
    "success_count",
    "known_failures",
    "adaptation_notes",
    "when_to_use",
    "when_not_to_use",
    "quality_score",
    "token_saving_estimate",
    "visibility",
    "sensitive",
    "client_export_allowed",
    "client_import_instructions",
    "stable_api",
    "copy_paste_ready",
    "training_candidate",
    "training_approved",
    "last_reviewed",
)
_LIST_FIELDS = {
    "contract_ids",
    "capability_ids",
    "search_keys",
    "facet_tags",
    "domain_tags",
    "customer_use_case_tags",
    "inputs",
    "outputs",
    "dependencies",
    "required_env",
    "files",
    "entrypoints",
    "tests",
    "known_failures",
}
_BOOL_FIELDS = {
    "owner_authorized",
    "sensitive",
    "client_export_allowed",
    "stable_api",
    "copy_paste_ready",
    "training_candidate",
    "training_approved",
}
_INT_FIELDS = {"usage_count", "success_count", "quality_score"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS code_memory (
    piece_id TEXT PRIMARY KEY,
    path TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS code_memory_usage (
    id TEXT PRIMARY KEY,
    piece_id TEXT NOT NULL,
    data TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_code_memory_usage_piece ON code_memory_usage (piece_id);
"""


def _yaml_lite_load(text: str) -> dict:
    """Legge il sottoinsieme di YAML usato da `piece.yml`: chiave: valore per
    riga, scalari fra virgolette o nudi, liste in linea `[a, b]`. Basta perche'
    e' anche l'unico formato in cui questi file vengono scritti."""
    data: dict[str, object] = {}
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("---"):
            continue
        if ":" not in line:
            continue
        key, _, rest = line.partition(":")
        key = key.strip()
        if not key or key.startswith(" ") or line.startswith((" ", "-")):
            continue
        data[key] = _yaml_lite_scalar(rest.strip())
    return data


def _split_top_level(text: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    in_str = False
    for ch in text:
        if ch == '"':
            in_str = not in_str
        if ch == "," and not in_str:
            parts.append("".join(current))
            current = []
            continue
        current.append(ch)
    if current:
        parts.append("".join(current))
    return parts


def _yaml_lite_scalar(rest: str):
    if rest == "":
        return ""
    if rest.startswith("[") and rest.endswith("]"):
        inner = rest[1:-1].strip()
        if not inner:
            return []
        return [_yaml_lite_scalar(part.strip()) for part in _split_top_level(inner)]
    if rest in ("true", "false"):
        return rest == "true"
    if len(rest) >= 2 and rest[0] == rest[-1] == '"':
        return rest[1:-1]
    if len(rest) >= 2 and rest[0] == rest[-1] == "'":
        return rest[1:-1]
    if re.fullmatch(r"-?\d+", rest):
        return int(rest)
    if re.fullmatch(r"-?\d+\.\d+", rest):
        return float(rest)
    return rest


def _yaml_scalar_dump(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_yaml_scalar_dump(v) for v in value) + "]"
    text = str(value).replace('"', "'")
    return f'"{text}"'


def piece_from_yaml_text(text: str) -> CodePiece:
    """Una `CodePiece` da un `piece.yml`: solleva `ContractValidationError`
    se manca un campo o se la scheda porta dati sensibili."""
    raw = _yaml_lite_load(text)
    payload: dict[str, object] = {}
    camel = {
        "piece_id": "pieceId",
        "asset_level": "assetLevel",
        "project_scope": "projectScope",
        "contract_ids": "contractIds",
        "capability_ids": "capabilityIds",
        "search_keys": "searchKeys",
        "facet_tags": "facetTags",
        "domain_tags": "domainTags",
        "customer_use_case_tags": "customerUseCaseTags",
        "source_mode": "sourceMode",
        "owner_authorized": "ownerAuthorized",
        "reuse_level": "reuseLevel",
        "required_env": "requiredEnv",
        "test_status": "testStatus",
        "last_sandbox_result": "lastSandboxResult",
        "usage_count": "usageCount",
        "success_count": "successCount",
        "known_failures": "knownFailures",
        "adaptation_notes": "adaptationNotes",
        "when_to_use": "whenToUse",
        "when_not_to_use": "whenNotToUse",
        "quality_score": "qualityScore",
        "token_saving_estimate": "tokenSavingEstimate",
        "client_export_allowed": "clientExportAllowed",
        "client_import_instructions": "clientImportInstructions",
        "stable_api": "stableApi",
        "copy_paste_ready": "copyPasteReady",
        "training_candidate": "trainingCandidate",
        "training_approved": "trainingApproved",
        "last_reviewed": "lastReviewed",
    }
    for snake, value in raw.items():
        payload[camel.get(snake, snake)] = value
    return CodePiece.from_dict(payload)


def default_root() -> Path | None:
    """Nessuna euristica sul disco: mai indovinare una cartella da
    indicizzare (correzione T-009b). L'impostazione `code_memory_root` ha
    sempre l'ultima parola (vedi `Store.code_memory_root`); come ripiego
    resta solo la variabile d'ambiente `RYZHUK_OS_CODE_MEMORY_ROOT`. Senza
    nessuna delle due, nessuna radice: le rotte lo dicono esplicitamente."""
    env = os.environ.get("RYZHUK_OS_CODE_MEMORY_ROOT")
    return Path(env) if env else None


def rank_piece(piece: dict, filters: dict | None = None) -> int:
    """Punteggio 0-100 (PRECISION_ENGINEERING.md SS4.35.8): contratto 0-20,
    framework 0-15, stato 0-15, test 0-15, successi 0-10, dipendenze 0-10,
    adattamento 0-10, recency 0-5."""
    filters = filters or {}
    score = 0
    wanted_contracts = set(filters.get("contract_ids") or [])
    if wanted_contracts:
        overlap = len(wanted_contracts & set(piece.get("contract_ids") or []))
        score += round(20 * overlap / len(wanted_contracts))
    else:
        score += 10
    wanted_framework = filters.get("framework")
    if wanted_framework:
        score += 15 if piece.get("framework") == wanted_framework else 0
    else:
        score += 8
    status_points = {
        "approved": 15,
        "tested": 12,
        "sandboxed": 6,
        "draft": 2,
        "deprecated": 1,
        "rejected": 0,
    }
    score += status_points.get(str(piece.get("status") or ""), 0)
    test_points = {"passing": 15, "partial": 8, "not_tested": 3, "failing": 0}
    score += test_points.get(str(piece.get("test_status") or ""), 0)
    usage = int(piece.get("usage_count") or 0)
    success = int(piece.get("success_count") or 0)
    score += round(10 * success / usage) if usage > 0 else 5
    deps = len(piece.get("dependencies") or [])
    if deps == 0:
        score += 10
    elif deps <= 2:
        score += 8
    elif deps <= 5:
        score += 5
    else:
        score += 2
    notes = piece.get("adaptation_notes") or ""
    if not notes:
        score += 10
    elif len(notes) < 80:
        score += 7
    else:
        score += 4
    score += 5 if piece.get("last_reviewed") else 0
    return min(100, score)


def rank_tier(score: int) -> str:
    if score >= 80:
        return "candidato forte"
    if score >= 60:
        return "candidato buono ma da adattare"
    if score >= 40:
        return "usare solo come pattern"
    return "non conviene"


_CAMEL_BOUNDARY = re.compile(r"(?<!^)(?=[A-Z])")


def _to_snake(key: str) -> str:
    return _CAMEL_BOUNDARY.sub("_", key).lower()


class CodeMemory:
    """Indice locale della Code Memory, sopra lo stesso file SQLite di tutto
    il resto (`data/hub.sqlite3`)."""

    def __init__(self, db: sqlite3.Connection, lock, embed=None) -> None:
        self._db = db
        self._lock: threading.RLock = lock
        self.embed = embed if embed is not None else embeddings.embed
        self._failure_catalog = None  # T-018c2: vedi attach_failure_catalog
        with self._lock:
            self._db.executescript(_SCHEMA)
            self._db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS code_memory_fts USING fts5("
                " piece_id UNINDEXED, text)"
            )
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS code_memory_embeddings ("
                " piece_id TEXT PRIMARY KEY, embedding TEXT NOT NULL)"
            )
            self._db.commit()

    # -- lettura/scrittura riga -----------------------------------------

    @staticmethod
    def _to_row(piece: CodePiece, path: str) -> dict:
        return {"piece_id": piece.piece_id, "path": path, "data": piece.to_dict()}

    def _upsert(self, piece: CodePiece, path: str) -> None:
        payload = piece.to_dict()
        with self._lock:
            self._db.execute(
                "INSERT INTO code_memory (piece_id, path, data, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(piece_id) DO UPDATE SET path = excluded.path,"
                " data = excluded.data, updated_at = excluded.updated_at",
                (
                    piece.piece_id,
                    path,
                    json.dumps(payload, ensure_ascii=False),
                    time.time(),
                ),
            )
            self._db.execute(
                "DELETE FROM code_memory_fts WHERE piece_id = ?", (piece.piece_id,)
            )
            text = " ".join(
                filter(
                    None,
                    [
                        piece.name,
                        piece.when_to_use,
                        piece.when_not_to_use,
                        piece.adaptation_notes,
                        piece.last_sandbox_result,
                        " ".join(piece.search_keys),
                        " ".join(piece.facet_tags),
                        " ".join(piece.domain_tags),
                        " ".join(piece.customer_use_case_tags),
                        " ".join(piece.known_failures),
                    ],
                )
            )
            self._db.execute(
                "INSERT INTO code_memory_fts (piece_id, text) VALUES (?, ?)",
                (piece.piece_id, text),
            )
            self._db.commit()
        vector = self._embedding(piece.when_to_use + " " + piece.adaptation_notes)
        with self._lock:
            if vector is not None:
                self._db.execute(
                    "INSERT OR REPLACE INTO code_memory_embeddings (piece_id, embedding)"
                    " VALUES (?, ?)",
                    (piece.piece_id, json.dumps(vector)),
                )
            else:
                self._db.execute(
                    "DELETE FROM code_memory_embeddings WHERE piece_id = ?",
                    (piece.piece_id,),
                )
            self._db.commit()

    def _embedding(self, text: str) -> list[float] | None:
        if self.embed is None or not (text or "").strip():
            return None
        try:
            vector = self.embed(text)
        except Exception:  # noqa: BLE001 - un vettore non blocca niente
            return None
        return vector if vector else None

    def _delete(self, piece_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM code_memory WHERE piece_id = ?", (piece_id,))
            self._db.execute(
                "DELETE FROM code_memory_fts WHERE piece_id = ?", (piece_id,)
            )
            self._db.execute(
                "DELETE FROM code_memory_embeddings WHERE piece_id = ?", (piece_id,)
            )
            self._db.commit()

    def get(self, piece_id: str) -> dict | None:
        with self._lock:
            row = self._db.execute(
                "SELECT piece_id, path, data FROM code_memory WHERE piece_id = ?",
                (piece_id,),
            ).fetchone()
        if row is None:
            return None
        return self._public(row)

    @staticmethod
    def _public(row) -> dict:
        data = json.loads(row["data"])
        out = {_to_snake(k): v for k, v in data.items()}
        out["path"] = row["path"]
        return out

    def all_pieces(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT piece_id, path, data FROM code_memory"
            ).fetchall()
        return [self._public(r) for r in rows]

    # -- reindex (requisito 2 di RFC-006, idempotente) --------------------

    def reindex(self, root: Path) -> dict:
        """Rilegge tutti i `piece.yml` sotto `root`, aggiorna l'indice e
        rimuove le schede sparite. Chiamare due volte senza modifiche produce
        lo stesso risultato (nessun duplicato, nessuna riga persa)."""
        root = Path(root)
        found: dict[str, str] = {}
        errors: list[dict] = []
        if root.exists():
            for piece_file in sorted(root.glob("*/piece.yml")):
                try:
                    piece = piece_from_yaml_text(piece_file.read_text(encoding="utf-8"))
                except (ContractValidationError, OSError, ValueError) as error:
                    errors.append({"path": str(piece_file), "error": str(error)})
                    continue
                if piece.piece_id != piece_file.parent.name:
                    errors.append(
                        {
                            "path": str(piece_file),
                            "error": (
                                "piece_id diverso dal nome della cartella: "
                                f"{piece.piece_id} != {piece_file.parent.name}"
                            ),
                        }
                    )
                    continue
                found[piece.piece_id] = str(piece_file)
                self._upsert(piece, str(piece_file))
        existing = {r["piece_id"] for r in self.all_pieces()}
        stale = existing - set(found)
        for piece_id in stale:
            self._delete(piece_id)
        self._write_registry(root)
        return {"indexed": len(found), "removed": len(stale), "errors": errors}

    def _write_registry(self, root: Path) -> None:
        """Genera `registry.md` (la cartella sopra `pieces/`) dall'indice:
        non si scrive a mano (requisito 1 di RFC-006)."""
        registry_path = root.parent / "registry.md"
        pieces = sorted(self.all_pieces(), key=lambda p: p["piece_id"])
        lines = [
            "# Registro Code Memory — generato da `ryzhuk-os code-memory reindex`",
            "",
            "Non modificare a mano: si rigenera dall'indice ad ogni reindex (RFC-006).",
            "",
            "| ID | Tipo | Livello | Stato | Linguaggio | Framework | Test | Punteggio | Usi | Successi |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for piece in pieces:
            lines.append(
                "| {id} | {type} | {level} | {status} | {lang} | {fw} | {test} | {score} | {usage} | {success} |".format(
                    id=piece["piece_id"],
                    type=piece["type"],
                    level=piece["asset_level"],
                    status=piece["status"],
                    lang=piece.get("language") or "-",
                    fw=piece.get("framework") or "-",
                    test=piece["test_status"],
                    score=rank_piece(piece),
                    usage=piece["usage_count"],
                    success=piece["success_count"],
                )
            )
        registry_path.parent.mkdir(parents=True, exist_ok=True)
        registry_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # -- ricerca in tre passi (RFC-006 SS3, mai il contrario) -------------

    def _metadata_filter(self, filters: dict) -> list[dict]:
        """Passo 1: solo i metadati, mai testo libero. Restituisce le
        schede che rispettano ogni filtro passato."""
        pieces = self.all_pieces()
        out = []
        for piece in pieces:
            ok = True
            for key in (
                "type",
                "status",
                "language",
                "framework",
                "runtime",
                "project_scope",
                "test_status",
                "visibility",
                "reuse_level",
                "source_mode",
            ):
                wanted = filters.get(key)
                if wanted and piece.get(key) != wanted:
                    ok = False
                    break
            if not ok:
                continue
            if filters.get("client_export_allowed") is not None:
                if bool(piece.get("client_export_allowed")) != bool(
                    filters["client_export_allowed"]
                ):
                    continue
            for tag_field in ("domain_tags", "customer_use_case_tags", "facet_tags"):
                wanted_tag = filters.get(tag_field)
                if wanted_tag and wanted_tag not in (piece.get(tag_field) or []):
                    ok = False
                    break
            if not ok:
                continue
            min_score = filters.get("min_quality_score")
            if min_score is not None and (piece.get("quality_score") or 0) < min_score:
                continue
            out.append(piece)
        return out

    def _fts(self, query: str, piece_ids: set[str]) -> list[str]:
        """Passo 2: full-text FTS5, ristretto ai `piece_id` gia' filtrati."""
        query = (query or "").strip()
        if not query:
            return list(piece_ids)
        terms = re.findall(r"[a-z0-9_]+", query.lower())
        if not terms:
            return list(piece_ids)
        match = " OR ".join(f'"{t}"' for t in terms)
        with self._lock:
            rows = self._db.execute(
                "SELECT piece_id, bm25(code_memory_fts) AS rank FROM code_memory_fts"
                " WHERE code_memory_fts MATCH ? ORDER BY rank",
                (match,),
            ).fetchall()
        ranked = [r["piece_id"] for r in rows if r["piece_id"] in piece_ids]
        # una FTS senza esito non deve azzerare i candidati gia' filtrati:
        # restano tutti, pronti per il passo semantico o per il ranking.
        return ranked or list(piece_ids)

    def _semantic_order(self, query: str, piece_ids: list[str]) -> list[str]:
        """Passo 3 (opzionale): riordina per vicinanza di significato."""
        vector = self._embedding(query)
        if vector is None or not piece_ids:
            return piece_ids
        with self._lock:
            rows = self._db.execute(
                "SELECT piece_id, embedding FROM code_memory_embeddings"
                " WHERE piece_id IN (%s)" % ",".join("?" for _ in piece_ids),
                piece_ids,
            ).fetchall()
        scored = []
        for row in rows:
            try:
                other = json.loads(row["embedding"])
            except (json.JSONDecodeError, TypeError):
                continue
            similarity = embeddings.cosine(vector, other)
            if similarity > SIMILARITY_FLOOR:
                scored.append((similarity, row["piece_id"]))
        if not scored:
            return piece_ids
        scored.sort(key=lambda pair: -pair[0])
        ordered = [pid for _, pid in scored]
        ordered += [pid for pid in piece_ids if pid not in ordered]
        return ordered

    def search(
        self, filters: dict | None = None, query: str = "", k: int = MAX_RESULTS
    ) -> list[dict]:
        """I passi, sempre in questo ordine: metadati -> FTS5 -> embedding.
        Restituisce al massimo `k` (default 5) schede sintetiche, ordinate
        per punteggio di ranking (SS4.35.8)."""
        filters = filters or {}
        candidates = self._metadata_filter(filters)
        by_id = {p["piece_id"]: p for p in candidates}
        ordered_ids = self._fts(query, set(by_id))
        ordered_ids = self._semantic_order(query, ordered_ids)
        ranked = sorted(
            (by_id[pid] for pid in ordered_ids if pid in by_id),
            key=lambda p: -rank_piece(p, filters),
        )
        return [self._candidate_card(p, filters) for p in ranked[: min(k, MAX_RESULTS)]]

    @staticmethod
    def _candidate_card(piece: dict, filters: dict) -> dict:
        score = rank_piece(piece, filters)
        return {
            "pieceId": piece["piece_id"],
            "name": piece["name"],
            "type": piece["type"],
            "status": piece["status"],
            "path": piece.get("path", ""),
            "score": score,
            "tier": rank_tier(score),
            "whenToUse": piece.get("when_to_use", ""),
            "whenNotToUse": piece.get("when_not_to_use", ""),
            "tests": piece.get("tests", []),
            "testStatus": piece.get("test_status", ""),
            "files": piece.get("files", []),
        }

    # -- le sette query predefinite (RFC-006 SS3 / SS4.35.17) -------------

    def find_exact_piece(self, piece_id: str) -> dict | None:
        piece = self.get(piece_id)
        return self._candidate_card(piece, {}) if piece else None

    def find_feature_pack(
        self, use_case: str = "", stack: str = "", status: str = ""
    ) -> list[dict]:
        filters: dict = {"customer_use_case_tags": use_case} if use_case else {}
        if status:
            filters["status"] = status
        candidates = [
            p
            for p in self._metadata_filter(filters)
            if p["type"]
            in (
                "feature_blueprint",
                "full_feature",
                "client_feature_pack",
                "project_starter",
            )
        ]
        if stack:
            candidates = [
                p for p in candidates if stack in (p["language"], p["framework"])
            ]
        ranked = sorted(candidates, key=lambda p: -rank_piece(p, filters))
        return [self._candidate_card(p, filters) for p in ranked[:MAX_RESULTS]]

    def find_component(
        self,
        domain: str = "",
        framework: str = "",
        client_export_allowed: bool | None = None,
    ) -> list[dict]:
        filters: dict = {}
        if framework:
            filters["framework"] = framework
        if client_export_allowed is not None:
            filters["client_export_allowed"] = client_export_allowed
        candidates = [
            p
            for p in self._metadata_filter(filters)
            if p["type"] in ("component", "module")
            and (not domain or domain in (p.get("domain_tags") or []))
        ]
        ranked = sorted(candidates, key=lambda p: -rank_piece(p, filters))
        return [self._candidate_card(p, filters) for p in ranked[:MAX_RESULTS]]

    def find_test_template(
        self, language: str = "", framework: str = "", feature_type: str = ""
    ) -> list[dict]:
        filters: dict = {"type": "test"}
        if language:
            filters["language"] = language
        if framework:
            filters["framework"] = framework
        candidates = self._metadata_filter(filters)
        if feature_type:
            candidates = [
                p
                for p in candidates
                if feature_type
                in (p.get("domain_tags") or []) + (p.get("facet_tags") or [])
            ]
        ranked = sorted(candidates, key=lambda p: -rank_piece(p, filters))
        return [self._candidate_card(p, filters) for p in ranked[:MAX_RESULTS]]

    def find_adapter(
        self, provider: str = "", runtime: str = "", status: str = ""
    ) -> list[dict]:
        filters: dict = {"type": "adapter"}
        if runtime:
            filters["runtime"] = runtime
        if status:
            filters["status"] = status
        candidates = self._metadata_filter(filters)
        if provider:
            candidates = [
                p
                for p in candidates
                if provider
                in (p.get("search_keys") or []) + (p.get("domain_tags") or [])
            ]
        ranked = sorted(candidates, key=lambda p: -rank_piece(p, filters))
        return [self._candidate_card(p, filters) for p in ranked[:MAX_RESULTS]]

    def attach_failure_catalog(self, catalog) -> None:
        """T-018c2 (RFC-009 §3.7): collega il catalogo `errors-and-fixes/CATALOG.md`
        (`failure_memory.FailureCatalog`) cosi' che `find_error_fix` — la
        ricerca gia' prevista da RFC-006 §3 — restituisca anche le sue voci,
        non solo i pezzi `error_fix` indicizzati da `piece.yml`. Nessuna
        riscrittura di Code Memory: solo l'aggiunta richiesta dal requisito 2
        ("una voce nuova... trovabile da find_error_fix")."""
        self._failure_catalog = catalog

    def find_error_fix(self, error_signature: str = "", stack: str = "") -> list[dict]:
        filters: dict = {"type": "error_fix"}
        candidates = self._metadata_filter(filters)
        if stack:
            candidates = [
                p for p in candidates if stack in (p["language"], p["framework"])
            ]
        by_id = {p["piece_id"]: p for p in candidates}
        ordered_ids = self._fts(error_signature, set(by_id))
        ranked = sorted(
            (by_id[i] for i in ordered_ids if i in by_id),
            key=lambda p: -rank_piece(p, filters),
        )
        cards = [self._candidate_card(p, filters) for p in ranked[:MAX_RESULTS]]
        if self._failure_catalog is not None:
            for entry in self._failure_catalog.search(q=error_signature):
                cards.append(
                    {
                        "pieceId": entry.id,
                        "name": entry.symptoms[:80],
                        "type": "error_fix",
                        "status": entry.status,
                        "path": str(getattr(self._failure_catalog, "path", "")),
                        "score": 0,
                        "tier": "catalogo errori (CATALOG.md)",
                        "whenToUse": entry.solution,
                        "whenNotToUse": "",
                        "tests": list(entry.tests),
                        "testStatus": "",
                        "files": list(entry.files),
                        "source": "failure_memory",
                    }
                )
        return cards[:MAX_RESULTS]

    def find_customer_safe_assets(
        self, use_case: str = "", stack: str = ""
    ) -> list[dict]:
        candidates = [
            p
            for p in self.all_pieces()
            if p.get("visibility") == "customer_safe" or p.get("client_export_allowed")
        ]
        if use_case:
            candidates = [
                p
                for p in candidates
                if use_case in (p.get("customer_use_case_tags") or [])
            ]
        if stack:
            candidates = [
                p for p in candidates if stack in (p["language"], p["framework"])
            ]
        filters = {"client_export_allowed": True}
        ranked = sorted(candidates, key=lambda p: -rank_piece(p, filters))
        return [self._candidate_card(p, filters) for p in ranked[:MAX_RESULTS]]

    # -- ciclo di vita -----------------------------------------------------

    def transition(self, piece_id: str, new_status: str) -> dict:
        piece = self.get(piece_id)
        if piece is None:
            raise ValueError(f"pezzo sconosciuto: {piece_id}")
        current = piece["status"]
        if new_status not in STATUSES:
            raise ContractValidationError(f"stato sconosciuto: {new_status}")
        if new_status not in ALLOWED_TRANSITIONS.get(current, ()):
            raise ContractValidationError(
                f"transizione non ammessa: {current} -> {new_status}"
            )
        updated = CodePiece.from_dict({**_to_camel(piece), "status": new_status})
        self._upsert(updated, piece.get("path", ""))
        return self.get(piece_id) or {}

    # -- registrazione d'uso (SS4.35.9) ------------------------------------

    def record_usage(self, usage: CodePieceUsage) -> dict:
        piece = self.get(usage.piece_id)
        if piece is None:
            raise ValueError(f"pezzo sconosciuto: {usage.piece_id}")
        import uuid

        with self._lock:
            self._db.execute(
                "INSERT INTO code_memory_usage (id, piece_id, data, recorded_at)"
                " VALUES (?, ?, ?, ?)",
                (
                    uuid.uuid4().hex[:12],
                    usage.piece_id,
                    json.dumps(usage.to_dict(), ensure_ascii=False),
                    usage.recorded_at,
                ),
            )
            self._db.commit()
        camel = _to_camel(piece)
        camel["usageCount"] = int(piece["usage_count"]) + 1
        if usage.reuse_again == "yes":
            camel["successCount"] = int(piece["success_count"]) + 1
        if usage.bugs:
            camel["knownFailures"] = list(piece.get("known_failures") or []) + [
                usage.bugs[:200]
            ]
        updated = CodePiece.from_dict(camel)
        self._upsert(updated, piece.get("path", ""))
        return self.get(usage.piece_id) or {}

    def usage_history(self, piece_id: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT data FROM code_memory_usage WHERE piece_id = ? ORDER BY recorded_at",
                (piece_id,),
            ).fetchall()
        return [json.loads(r["data"]) for r in rows]


def _to_camel(piece: dict) -> dict:
    mapping = {
        "piece_id": "pieceId",
        "asset_level": "assetLevel",
        "project_scope": "projectScope",
        "contract_ids": "contractIds",
        "capability_ids": "capabilityIds",
        "search_keys": "searchKeys",
        "facet_tags": "facetTags",
        "domain_tags": "domainTags",
        "customer_use_case_tags": "customerUseCaseTags",
        "source_mode": "sourceMode",
        "owner_authorized": "ownerAuthorized",
        "reuse_level": "reuseLevel",
        "required_env": "requiredEnv",
        "test_status": "testStatus",
        "last_sandbox_result": "lastSandboxResult",
        "usage_count": "usageCount",
        "success_count": "successCount",
        "known_failures": "knownFailures",
        "adaptation_notes": "adaptationNotes",
        "when_to_use": "whenToUse",
        "when_not_to_use": "whenNotToUse",
        "quality_score": "qualityScore",
        "token_saving_estimate": "tokenSavingEstimate",
        "client_export_allowed": "clientExportAllowed",
        "client_import_instructions": "clientImportInstructions",
        "stable_api": "stableApi",
        "copy_paste_ready": "copyPasteReady",
        "training_candidate": "trainingCandidate",
        "training_approved": "trainingApproved",
        "last_reviewed": "lastReviewed",
    }
    out = {}
    for key, value in piece.items():
        if key == "path":
            continue
        out[mapping.get(key, key)] = value
    return out
