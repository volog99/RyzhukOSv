"""Memory Curator Agent (RFC-009 §3.2, T-018b2, `docs/rfcs/RFC-009-intelligence-modules.md`
nel repository `ryzhukai.net`).

Pipeline sui candidati di memoria: classificazione -> deduplica -> rilevamento
contraddizioni -> importanza -> decisione (salvataggio automatico oppure coda
di revisione), piu' la coda di revisione persistente e le decisioni del
proprietario su di essa (approve/reject/archive).

Nessuna memoria parallela: estende `quality.py` (punteggio, duplicati esatti)
ed `experience.py` (`contains_secret`) come previsto da RFC-009 §3.2, e scrive
i ricordi approvati tramite `HierarchicalMemory` iniettata (mai un secondo
store per i ricordi). Modulo puro come `context_builder.py` per la pipeline
di classificazione: le dipendenze (punteggio, hash duplicati, rilevazione
segreti, lettura/scrittura della memoria gerarchica, firma sul registro) sono
iniettate tramite `CuratorSources`, cosi' resta testabile senza sqlite ne'
`hub.py`/`store.py`. La coda di revisione (`ReviewQueue`) ha invece una
persistenza propria (SQLite dedicato in `data/memory_curator.sqlite3`, una
connessione aperta e richiusa per ogni operazione) perche' deve sopravvivere
al riavvio del modulo.

Misure dichiarate (RFC-009 §3.2 chiede di dichiararle):

- **duplicato esatto**: due testi il cui hash da `quality.exact_duplicate_hashes`
  coincide (la stessa funzione usata altrove nel progetto per la deduplica -
  nessuna seconda nozione di "uguale"). Per ricavare l'hash del candidato senza
  importare l'hash interno di `quality.py` (iniettato solo come funzione
  batch), lo si richiede duplicando il testo con se stesso: una lista `[t, t]`
  produce sempre esattamente l'hash di `t` nell'insieme restituito.
- **quasi-duplicato**: overlap di Jaccard sulle parole (token: `[a-z0-9]+`
  minuscolo, almeno 3 lettere - stessa tokenizzazione dichiarata di
  `hierarchical_memory._words`, riprodotta qui per non importare un simbolo
  privato di un altro modulo) tra il testo del candidato e quello di un
  ricordo attivo esistente nello stesso livello/ambito >=
  `QUASI_DUPLICATE_THRESHOLD` (0.8), con i due testi non identici (altrimenti
  e' un duplicato esatto, gestito sopra).
- **contraddizione**: due ricordi (candidato + un ricordo attivo esistente
  nello stesso livello/ambito, oppure il ricordo esplicitamente indicato come
  `target_id`) con overlap di Jaccard >= `CONTRADICTION_TEXT_THRESHOLD` (0.6 -
  soglia piu' permissiva della quasi-duplica perche' basta che l'argomento sia
  lo stesso, non l'intera frase) **e** (a) insiemi di numeri estratti diversi
  (regex `\\d+(?:[.,]\\d+)?`) oppure (b) presenza diversa di almeno una
  negazione (`NEGATIONS`, marcatori italiani/inglesi fissi).

Regole vincolanti (RFC-009 §3.2 + incarico T-018b2):

1. Un candidato con un segreto (`sources.contains_secret`) va SEMPRE in coda
   come `sensitive`, mai salvato direttamente, indipendentemente da ogni altro
   controllo - e il suo testo non compare in chiaro nella proiezione pubblica
   della coda (`ReviewQueue.list`/`get_public`), solo mascherato.
2. Un duplicato esatto non si salva due volte: finisce nel gruppo
   `discarded_duplicates` del risultato di `curate_candidates`, mai in coda,
   mai salvato.
3. Un conflitto rilevato da `HierarchicalMemory` (l'eccezione `Conflict`, sia
   durante l'auto-salvataggio sia durante un `approve` successivo) finisce in
   coda con stato `conflict_detected`.
4. Un ricordo `locked` non viene MAI modificato dal curatore: se il candidato
   punta esplicitamente a un ricordo `locked` (`target_id`), il curatore non
   lo tocca (nessuna scrittura tentata) e lo segnala nel gruppo
   `locked_skipped`; se un `approve` successivo colpisce un ricordo diventato
   `locked` nel frattempo, l'eccezione `Locked` di `HierarchicalMemory` si
   propaga e la coda resta invariata (nessuna scrittura riuscita a metà).
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

# Solo i TIPI di eccezione di `HierarchicalMemory` (nessuna logica, nessuno
# stato importato): servono a distinguere un conflitto di revisione o un
# ricordo bloccato da qualunque altro errore durante un salvataggio, cosa che
# un confronto per nome di classe renderebbe fragile. La pipeline resta
# "pura" nel senso che conta qui: non tocca sqlite/ACL/store da sola, tutte
# le operazioni vere passano da `CuratorSources` iniettata.
from ryzhuk_os.hierarchical_memory import AccessDenied, Conflict, Locked

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "memory_curator.sqlite3"

# -- soglie dichiarate (vedi docstring del modulo) --------------------------

QUASI_DUPLICATE_THRESHOLD = 0.8
CONTRADICTION_TEXT_THRESHOLD = 0.6
LOW_CONFIDENCE_THRESHOLD = 0.4
AUTO_SAVE_SCORE_THRESHOLD = 0.5

NEGATIONS = frozenset(
    {"non", "no", "mai", "senza", "nessuno", "nessuna", "niente", "not", "never", "no"}
)

# Stati della coda mentre e' in attesa di decisione (RFC-009 §3.2); una volta
# decisa, l'entry passa a uno di DECISION_STATUSES e non torna indietro.
PENDING_STATUSES = (
    "needs_review",
    "conflict_detected",
    "sensitive",
    "low_confidence",
    "deprecated_candidate",
)
DECISION_ACTIONS = ("approve", "reject", "archive")
DECISION_STATUSES = ("approved", "rejected", "archived")

_MASK = "[segreto rilevato — testo mascherato dal Memory Curator]"


class DecisionDenied(PermissionError):
    """Solo il proprietario puo' decidere su una voce della coda di revisione."""


# -- tokenizzazione e misure di somiglianza ---------------------------------


def _words(text: str) -> set[str]:
    """Le parole che contano: minuscole, niente punteggiatura, almeno 3
    lettere, Unicode (`\\w` di `re` su una stringa `str` e' gia' Unicode-aware
    in Python 3: lettere accentate come "perché"/"città" restano una parola
    sola invece di spezzarsi all'accento). `[^\\W_]+` = caratteri "di parola"
    esclusi gli underscore, cosi' `foo_bar` non diventa un token solo perche'
    `\\w` include anche `_`. Diversa da `hierarchical_memory._words`
    (`[a-z0-9]+`, solo ASCII): quella tokenizzazione spezzava le parole
    accentate italiane a meta' (bug corretto qui, non la' - vedi
    `test_memory_curator.py` per un caso che lo dimostra)."""
    return {w for w in re.findall(r"[^\W_]+", (text or "").lower()) if len(w) > 2}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", text or ""))


def _has_negation(text: str) -> bool:
    return bool(_words(text) & NEGATIONS)


def _candidate_hash(
    text: str, exact_duplicate_hashes: Callable[[list[str]], set[str]]
) -> str:
    """L'hash che `quality.exact_duplicate_hashes` assegnerebbe a `text`,
    senza importare la funzione di hash privata: duplicando il testo con se
    stesso si ottiene sempre esattamente `{hash(text)}`."""
    return next(iter(exact_duplicate_hashes([text, text])))


def find_exact_duplicate(
    text: str,
    others: Sequence[dict],
    exact_duplicate_hashes: Callable[[list[str]], set[str]],
) -> dict | None:
    """Il primo record di `others` (chiave `text`) identico a `text`, secondo
    `quality.exact_duplicate_hashes`, o `None`."""
    if not others:
        return None
    other_texts = [o["text"] for o in others]
    dup_hashes = exact_duplicate_hashes([text, *other_texts])
    if not dup_hashes:
        return None
    if _candidate_hash(text, exact_duplicate_hashes) not in dup_hashes:
        return None
    for other in others:
        if other["text"] == text:
            return other
    return None


def find_near_duplicate(text: str, others: Sequence[dict]) -> tuple[dict, float] | None:
    """Il record di `others` piu' simile a `text` per overlap di Jaccard, se
    >= `QUASI_DUPLICATE_THRESHOLD` e i due testi non sono identici (quello e'
    un duplicato esatto, non un quasi-duplicato)."""
    wanted = _words(text)
    best: tuple[dict, float] | None = None
    for other in others:
        if other["text"] == text:
            continue
        score = _jaccard(wanted, _words(other["text"]))
        if score >= QUASI_DUPLICATE_THRESHOLD and (best is None or score > best[1]):
            best = (other, score)
    return best


def find_contradiction(text: str, others: Sequence[dict]) -> tuple[dict, str] | None:
    """Il primo record di `others` che contraddice `text` (RFC-009 §3.2):
    testo quasi uguale (Jaccard >= `CONTRADICTION_TEXT_THRESHOLD`) ma valori
    numerici o presenza di negazione diversi. Ritorna (record, motivo)."""
    wanted = _words(text)
    numbers = _numbers(text)
    negation = _has_negation(text)
    for other in others:
        if other["text"] == text:
            continue
        score = _jaccard(wanted, _words(other["text"]))
        if score < CONTRADICTION_TEXT_THRESHOLD:
            continue
        other_numbers = _numbers(other["text"])
        other_negation = _has_negation(other["text"])
        if numbers != other_numbers:
            return other, f"valori numerici diversi ({
                sorted(numbers)} vs {
                sorted(other_numbers)})"
        if negation != other_negation:
            return other, "negazione diversa (uno dei due testi nega, l'altro no)"
    return None


# -- dipendenze iniettate ----------------------------------------------------


@dataclass(frozen=True)
class CuratorSources:
    """Le dipendenze del curatore, iniettate come funzioni pure o metodi
    legati di `quality.py`/`experience.py`/`HierarchicalMemory`, cosi' la
    pipeline resta testabile senza sqlite ne' `hub.py`/`store.py` (stesso
    principio di `context_builder.ContextSources`).

    `score_record(factors)` rispecchia `quality.score_record`;
    `exact_duplicate_hashes(texts)` rispecchia `quality.exact_duplicate_hashes`;
    `contains_secret(text)` rispecchia `experience.contains_secret`;
    `existing_records(level, scope_id)` rispecchia
    `HierarchicalMemory.recall` con un attore proprietario (nessun filtro ACL
    aggiuntivo: il curatore deve vedere tutto cio' che classifica);
    `remember`/`patch`/`archive` rispecchiano gli omonimi metodi di
    `HierarchicalMemory`, legati (bound) cosi' da chiamarli con la stessa
    firma di quei metodi meno `self`."""

    score_record: Callable[[dict], float]
    exact_duplicate_hashes: Callable[[list[str]], set[str]]
    contains_secret: Callable[[str], bool]
    existing_records: Callable[[str, str], Sequence[dict]]
    remember: Callable[..., dict]
    patch: Callable[..., dict]
    archive: Callable[..., dict]


# -- pipeline di curatela -----------------------------------------------------


def _classify(
    candidate: dict, existing: Sequence[dict], sources: CuratorSources
) -> dict:
    """Classifica un solo candidato. Ritorna un `dict` con almeno `outcome`
    (`saved` | `queue` | `discard_duplicate` | `locked_skip` | `error`) e i
    campi necessari a quell'esito. Non scrive niente: le scritture (save/coda)
    avvengono nel chiamante, cosi' l'ordine "prima classifico tutti, poi
    scrivo" resta esplicito e la funzione e' facile da testare da sola."""
    text = (candidate.get("text") or "").strip()
    if not text:
        return {"outcome": "error", "reason": "testo vuoto", "candidate": candidate}

    active = [r for r in existing if r.get("status") == "active"]

    # Regola 1: un segreto va SEMPRE in coda, prima di ogni altro controllo.
    if sources.contains_secret(text):
        return {
            "outcome": "queue",
            "status": "sensitive",
            "reason": "segreto rilevato nel testo (experience.contains_secret)",
            "kind": "new",
            "target": None,
            "candidate": candidate,
            "masked": True,
        }

    target_id = candidate.get("target_id") or ""
    target = None
    if target_id:
        target = next((r for r in existing if r["id"] == target_id), None)
        if target is None:
            return {
                "outcome": "error",
                "reason": f"ricordo di riferimento non trovato: {target_id}",
                "candidate": candidate,
            }
        # Regola 4: locked non si tocca mai.
        if target.get("status") == "locked":
            return {
                "outcome": "locked_skip",
                "reason": f"ricordo bloccato, mai modificato dal curatore: {target_id}",
                "candidate": candidate,
                "target": target,
            }
        if target.get("status") in ("deprecated", "archived"):
            return {
                "outcome": "queue",
                "status": "deprecated_candidate",
                "reason": f"il ricordo di riferimento e' gia' {
                    target['status']}: {target_id}",
                "kind": "update",
                "target": target,
                "candidate": candidate,
                "masked": False,
            }

    # Regola 2: duplicato esatto (contro gli attivi, mai duplicato del target
    # se il target coincide col testo - quello sarebbe un no-op, non un dup).
    dup_pool = [r for r in active if r["id"] != target_id]
    exact = find_exact_duplicate(text, dup_pool, sources.exact_duplicate_hashes)
    if exact is not None:
        return {
            "outcome": "discard_duplicate",
            "reason": f"duplicato esatto del ricordo {exact['id']}",
            "candidate": candidate,
            "duplicate_of": exact["id"],
        }

    compare_pool = (
        [target] if target is not None else [r for r in active if r["id"] != target_id]
    )

    contradiction = find_contradiction(text, compare_pool)
    if contradiction is not None:
        other, why = contradiction
        return {
            "outcome": "queue",
            "status": "conflict_detected",
            "reason": f"contraddice il ricordo {other['id']}: {why}",
            "kind": "update",
            "target": other,
            "candidate": candidate,
            "masked": False,
        }

    near = find_near_duplicate(text, compare_pool)
    if near is not None:
        other, score = near
        return {
            "outcome": "queue",
            "status": "needs_review",
            "reason": f"quasi-duplicato del ricordo {other['id']} (somiglianza {score:.2f})",
            "kind": "update" if target is not None else "new",
            "target": other,
            "candidate": candidate,
            "masked": False,
        }

    confidence = candidate.get("confidence")
    if confidence is not None and float(confidence) < LOW_CONFIDENCE_THRESHOLD:
        return {
            "outcome": "queue",
            "status": "low_confidence",
            "reason": f"confidenza {confidence} sotto soglia {LOW_CONFIDENCE_THRESHOLD}",
            "kind": "update" if target is not None else "new",
            "target": target,
            "candidate": candidate,
            "masked": False,
        }

    if candidate.get("deprecated"):
        return {
            "outcome": "queue",
            "status": "deprecated_candidate",
            "reason": "il candidato stesso e' segnalato come superato",
            "kind": "update" if target is not None else "new",
            "target": target,
            "candidate": candidate,
            "masked": False,
        }

    score = sources.score_record(candidate.get("quality_factors") or {})
    if score < AUTO_SAVE_SCORE_THRESHOLD:
        return {
            "outcome": "queue",
            "status": "needs_review",
            "reason": f"punteggio qualita' {score} sotto soglia {AUTO_SAVE_SCORE_THRESHOLD}",
            "kind": "update" if target is not None else "new",
            "target": target,
            "candidate": candidate,
            "masked": False,
        }

    return {
        "outcome": "saved",
        "kind": "update" if target is not None else "new",
        "target": target,
        "candidate": candidate,
        "candidate_score": score,
    }


def _write_new(
    candidate: dict, actor: dict, sources: CuratorSources, audit_ref: str
) -> dict:
    return sources.remember(
        candidate["level"],
        candidate["scope_id"],
        (candidate.get("text") or "").strip(),
        actor,
        kind=candidate.get("memory_kind") or "note",
        title=candidate.get("title") or "",
        importance=candidate.get("importance"),
        confidence=candidate.get("confidence"),
        sensitivity=candidate.get("sensitivity") or "internal",
        source_kind=candidate.get("source_kind") or "",
        source_ref=candidate.get("source_ref") or "",
        audit_ref=audit_ref,
    )


def curate_candidates(
    candidates: Sequence[dict],
    sources: CuratorSources,
    actor: dict,
    queue: "ReviewQueue",
    *,
    force_review: bool = False,
) -> dict:
    """Esegue la pipeline su un insieme di candidati (RFC-009 §3.2,
    `POST /api/memory/curate`). Ogni candidato e' un `dict` con almeno
    `level`, `scope_id`, `text`; opzionalmente `title`, `importance`,
    `confidence`, `sensitivity`, `source_kind`, `source_ref`, `quality_factors`
    (passato a `quality.score_record`), `deprecated` e `target_id` (per
    ricurare un ricordo esistente invece di crearne uno nuovo).

    `force_review` (T-018b3a, ADR-079): quando vero, un candidato che la
    pipeline classificherebbe come `saved` finisce SEMPRE in coda
    (`needs_review`) invece di essere scritto - usato dall'Assistant Adapter
    per le proposte `self_initiative`, che chiedono sempre conferma anche
    quando il curatore le salverebbe. Non cambia nulla per gli altri esiti
    (`discard_duplicate`/`locked_skip`/`queue`/`error`): quelli non scrivono
    comunque memoria, quindi non c'e' nulla da rimandare al proprietario.

    Ritorna `{"saved": [...], "queued": [...], "discarded_duplicates": [...],
    "locked_skipped": [...], "errors": [...]}`. I candidati sono classificati
    nell'ordine dato; i confronti di deduplica/contraddizione avvengono contro
    i ricordi gia' esistenti nel livello/ambito del candidato, MAI contro
    candidati dello stesso lotto ancora da salvare (evita false conferme in
    lotti che contengono la stessa correzione due volte con testi diversi)."""
    saved: list[dict] = []
    queued: list[dict] = []
    discarded: list[dict] = []
    locked_skipped: list[dict] = []
    errors: list[dict] = []

    cache: dict[tuple[str, str], Sequence[dict]] = {}

    def _existing(level: str, scope_id: str) -> Sequence[dict]:
        key = (level, scope_id)
        if key not in cache:
            cache[key] = list(sources.existing_records(level, scope_id))
        return cache[key]

    for candidate in candidates:
        existing = _existing(candidate["level"], candidate["scope_id"])
        result = _classify(candidate, existing, sources)
        outcome = result["outcome"]
        if outcome == "error":
            errors.append({"reason": result["reason"], "candidate": candidate})
        elif outcome == "discard_duplicate":
            discarded.append(
                {"reason": result["reason"], "duplicateOf": result["duplicate_of"]}
            )
        elif outcome == "locked_skip":
            locked_skipped.append(
                {"reason": result["reason"], "targetId": result["target"]["id"]}
            )
        elif outcome == "queue":
            entry = queue.add(
                status=result["status"],
                reason=result["reason"],
                level=candidate["level"],
                scope_id=candidate["scope_id"],
                kind=result["kind"],
                target_id=(result["target"] or {}).get("id", ""),
                base_revision=(result["target"] or {}).get("revision"),
                candidate=candidate,
                masked=result.get("masked", False),
            )
            queued.append(queue.to_public(entry))
        # "saved", ma self_initiative (ADR-079): mai un salvataggio diretto
        elif force_review:
            entry = queue.add(
                status="needs_review",
                reason="proposta self_initiative: in coda anche se il curatore l'avrebbe"
                " salvata direttamente (ADR-079, mai un salvataggio diretto su iniziativa"
                " dell'assistente)",
                level=candidate["level"],
                scope_id=candidate["scope_id"],
                kind=result["kind"],
                target_id=(result["target"] or {}).get("id", ""),
                base_revision=(result["target"] or {}).get("revision"),
                candidate=candidate,
                masked=False,
            )
            queued.append(queue.to_public(entry))
        else:  # "saved"
            ref = uuid.uuid4().hex[:12]
            try:
                if result["kind"] == "new":
                    entry = _write_new(candidate, actor, sources, ref)
                else:
                    target = result["target"]
                    changes = {
                        field: candidate[field]
                        for field in (
                            "text",
                            "title",
                            "importance",
                            "confidence",
                            "sensitivity",
                        )
                        if field in candidate
                    }
                    entry = sources.patch(
                        candidate["level"],
                        candidate["scope_id"],
                        target["id"],
                        actor,
                        target["revision"],
                        changes,
                        audit_ref=ref,
                    )
            except Conflict as error:
                target = result["target"]
                entry = queue.add(
                    status="conflict_detected",
                    reason=f"conflitto di revisione rilevato da HierarchicalMemory: {error}",
                    level=candidate["level"],
                    scope_id=candidate["scope_id"],
                    kind="update",
                    target_id=target["id"],
                    base_revision=target.get("revision"),
                    candidate=candidate,
                    masked=False,
                )
                queued.append(queue.to_public(entry))
                continue
            except Locked as error:
                locked_skipped.append(
                    {
                        "reason": f"ricordo bloccato durante il salvataggio: {error}",
                        "targetId": (result["target"] or {}).get("id", ""),
                    }
                )
                continue
            except (ValueError, KeyError, AccessDenied) as error:
                errors.append(
                    {
                        "reason": str(error) or type(error).__name__,
                        "candidate": candidate,
                    }
                )
                continue
            saved.append(entry)

    return {
        "saved": saved,
        "queued": queued,
        "discardedDuplicates": discarded,
        "lockedSkipped": locked_skipped,
        "errors": errors,
    }


# -- coda di revisione persistente -------------------------------------------


class ReviewQueue:
    """La coda di revisione persistente (RFC-009 §3.2): una tabella SQLite
    propria del modulo, separata da `store.py`/`context_builder.py`. Ogni
    operazione apre e richiude la propria connessione (nessuna connessione
    tenuta aperta tra una chiamata e l'altra, cosi' non c'e' un handle da
    dimenticare su Windows come su Linux)."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or DB_PATH

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE IF NOT EXISTS review_queue ("
            " id TEXT PRIMARY KEY, status TEXT NOT NULL, reason TEXT NOT NULL,"
            " level TEXT NOT NULL, scope_id TEXT NOT NULL, kind TEXT NOT NULL,"
            " target_id TEXT NOT NULL DEFAULT '', base_revision INTEGER,"
            " candidate_json TEXT NOT NULL, masked INTEGER NOT NULL DEFAULT 0,"
            " created_at REAL NOT NULL,"
            " decided_by TEXT NOT NULL DEFAULT '', decided_action TEXT NOT NULL DEFAULT '',"
            " decided_at REAL, resolution_json TEXT NOT NULL DEFAULT ''"
            ")"
        )
        conn.commit()
        return conn

    def add(
        self,
        *,
        status: str,
        reason: str,
        level: str,
        scope_id: str,
        kind: str,
        target_id: str,
        base_revision,
        candidate: dict,
        masked: bool,
    ) -> dict:
        if status not in PENDING_STATUSES:
            raise ValueError("stato di coda sconosciuto: " + status)
        entry_id = uuid.uuid4().hex[:12]
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO review_queue (id, status, reason, level, scope_id, kind,"
                " target_id, base_revision, candidate_json, masked, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    entry_id,
                    status,
                    reason,
                    level,
                    scope_id,
                    kind,
                    target_id,
                    base_revision,
                    json.dumps(candidate),
                    1 if masked else 0,
                    time.time(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        row = self._get_row(entry_id)
        assert row is not None
        return row

    def _get_row(self, entry_id: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM review_queue WHERE id = ?", (entry_id,)
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def get(self, entry_id: str) -> dict | None:
        """La voce completa (testo del candidato in chiaro): solo per uso
        interno (`decide`), mai restituita cosi' com'e' da una rotta HTTP."""
        return self._get_row(entry_id)

    def list(self, status: str | None = None) -> list[dict]:
        conn = self._connect()
        try:
            if status:
                rows = conn.execute(
                    "SELECT * FROM review_queue WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM review_queue ORDER BY created_at DESC"
                ).fetchall()
            return [self.to_public(dict(row)) for row in rows]
        finally:
            conn.close()

    @staticmethod
    def to_public(row: dict) -> dict:
        """La proiezione esposta dalla API: il testo del candidato e'
        mascherato quando `masked` e' vero (regola 1 - un segreto non compare
        mai in chiaro nella coda)."""
        candidate = json.loads(row["candidate_json"])
        if row.get("masked"):
            candidate = dict(candidate)
            candidate["text"] = _MASK
            candidate.pop("quality_factors", None)
        resolution = (
            json.loads(row["resolution_json"]) if row.get("resolution_json") else None
        )
        return {
            "id": row["id"],
            "status": row["status"],
            "reason": row["reason"],
            "level": row["level"],
            "scopeId": row["scope_id"],
            "kind": row["kind"],
            "targetId": row["target_id"] or None,
            "candidate": candidate,
            "createdAt": row["created_at"],
            "decidedBy": row["decided_by"] or None,
            "decidedAction": row["decided_action"] or None,
            "decidedAt": row["decided_at"],
            "resolution": resolution,
        }

    def decide(
        self,
        entry_id: str,
        action: str,
        actor: dict,
        sources: CuratorSources,
        *,
        is_owner: bool,
    ) -> dict:
        """Applica la decisione del proprietario su una voce della coda
        (RFC-009 §3.2): `approve` (salva o applica la modifica), `reject`
        (scarta, nessuna scrittura sulla memoria), `archive` (archivia il
        ricordo di riferimento, richiede `target_id`). Solo il proprietario
        puo' decidere: `is_owner=False` viene rifiutato PRIMA di ogni lettura
        o scrittura, cosi' resta testabile senza passare per l'HTTP."""
        if not is_owner:
            raise DecisionDenied(
                "solo il proprietario puo' decidere sulla coda di revisione"
            )
        if action not in DECISION_ACTIONS:
            raise ValueError("azione sconosciuta: " + action)
        row = self._get_row(entry_id)
        if row is None:
            raise KeyError(entry_id)
        if row["status"] not in PENDING_STATUSES:
            raise ValueError(f"voce gia' decisa: {row['status']}")

        candidate = json.loads(row["candidate_json"])
        resolution: dict = {}
        new_status: str

        if action == "reject":
            new_status = "rejected"
        elif action == "archive":
            if not row["target_id"]:
                raise ValueError(
                    "nessun ricordo di riferimento da archiviare per questa voce"
                )
            resolution = sources.archive(
                row["level"],
                row["scope_id"],
                row["target_id"],
                actor,
                audit_ref=uuid.uuid4().hex[:12],
            )
            new_status = "archived"
        else:  # approve
            ref = uuid.uuid4().hex[:12]
            if row["kind"] == "new":
                resolution = _write_new(candidate, actor, sources, ref)
            else:
                changes = {
                    field: candidate[field]
                    for field in (
                        "text",
                        "title",
                        "importance",
                        "confidence",
                        "sensitivity",
                    )
                    if field in candidate
                }
                resolution = sources.patch(
                    row["level"],
                    row["scope_id"],
                    row["target_id"],
                    actor,
                    row["base_revision"],
                    changes,
                    audit_ref=ref,
                )
            new_status = "approved"

        actor_label = actor.get("id") or actor.get("name") or "proprietario"
        conn = self._connect()
        try:
            conn.execute(
                "UPDATE review_queue SET status = ?, decided_by = ?, decided_action = ?,"
                " decided_at = ?, resolution_json = ? WHERE id = ?",
                (
                    new_status,
                    actor_label,
                    action,
                    time.time(),
                    json.dumps(resolution),
                    entry_id,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        # type: ignore[arg-type]
        return self.to_public(self._get_row(entry_id))
