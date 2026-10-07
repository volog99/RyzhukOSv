"""Valutazione per ruolo dei modelli locali e promozione a `stable` (T-043a, RFC-011 §8 punto 4).

Riusa, senza duplicarli, `model_lab/eval_golden.py` (`score_answer`, `evaluate_model`,
`ask_ollama`: punteggio a gruppi di parole chiave, nessun giudice LLM),
`local_model_profile.py` (profili, `save_profile` con revisioni, audit e ritorno
indietro) ed `embeddings.py` (`cosine`, `ollama_embedder`). Non cambia
`local_team.choose_for_role`.

Set di prova: `ryzhuk_os/eval_sets/roles/<ruolo>.jsonl` (dentro il pacchetto, quindi
versionato: `data/` e' ignorato da git). Ruoli valutabili:

    code       domande a gruppi di parole chiave, con `source`/`symbol` verificabili nel repo
    router     smistamento di un compito verso ruolo/alias reali di `local_team.py`
    embedding  richiamo@k su un mini-corpus di frasi dei documenti in `docs/`
    vision     solo schema (`vision.schema.json`): senza immagini nel repo il report e'
               `blocked_need_context`, mai un punteggio inventato

`ask` ed embedder sono iniettabili: nei test nessuna chiamata di rete. Le esecuzioni
reali su Ollama le fa un blocco successivo sul PC del proprietario.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import jsonschema

from . import embeddings, local_model_profile
from .contracts.common import utc_now
from .model_lab import eval_golden

EVAL_SETS_DIR = Path(__file__).resolve().parent / "eval_sets" / "roles"
DEFAULT_REPORTS_DIR = (
    Path(__file__).resolve().parents[1] / "data" / "eval" / "role_reports"
)
REPORT_SCHEMA_PATH = local_model_profile.SCHEMAS_DIR / "role-eval-report.schema.json"
VISION_SCHEMA_PATH = EVAL_SETS_DIR / "vision.schema.json"

ROLES: tuple[str, ...] = ("code", "router", "embedding", "vision")
DEFAULT_K = 3
BLOCKED = "blocked_need_context"
INCOMPLETE = "incomplete"
# seed fisso della valutazione (riproducibilita'), non tocca il profilo
EVAL_SEED = 42
# secondi, se il profilo non dichiara `limits.timeout_s`
DEFAULT_QUESTION_TIMEOUT = 300.0
MAX_ERROR_RATE = (
    0.30  # oltre questa quota di domande in errore il report e' `incomplete`
)

EmbedFunc = Callable[[str], "list[float] | None"]


class RoleEvalError(RuntimeError):
    """Set di prova o report non validi, ruolo non valutabile."""


# ------------------------------------------------------------------ set di prova


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise RoleEvalError(f"ruolo non valutabile: {
                role!r} (validi: {
                ', '.join(ROLES)})")


def set_path(role: str, sets_dir: Path | str | None = None) -> Path:
    _check_role(role)
    return Path(sets_dir or EVAL_SETS_DIR) / f"{role}.jsonl"


def load_set(role: str, sets_dir: Path | str | None = None) -> list[dict]:
    """Le righe del set del ruolo; lista vuota se il file non esiste (vision)."""
    path = set_path(role, sets_dir)
    if not path.exists():
        return []
    rows: list[dict] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise RoleEvalError(
                f"{path.name} riga {number}: JSON non valido ({error})"
            ) from None
    return rows


def eval_set_id(role: str, sets_dir: Path | str | None = None) -> str:
    """`roles/<ruolo>@<12 hex sha256>`: cambia se il contenuto del set cambia."""
    path = set_path(role, sets_dir)
    if not path.exists():
        return f"roles/{role}@none"
    # Line endings are normalised (CRLF/CR -> LF) so a Windows checkout with autocrlf and a
    # Linux one give the same id for the same content.
    content = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return f"roles/{role}@{hashlib.sha256(content).hexdigest()[:12]}"


def _groups_errors(row: dict) -> list[str]:
    groups = row.get("must_include_any_of_each")
    if not isinstance(groups, list) or not groups:
        return ["must_include_any_of_each: serve una lista non vuota"]
    if not all(
        isinstance(g, str) and any(a.strip() for a in g.split("|")) for g in groups
    ):
        return [
            "must_include_any_of_each: ogni gruppo e' una stringa con almeno un'alternativa"
        ]
    return []


def validate_rows(role: str, rows: list[dict]) -> list[str]:
    """Errori di validita' delle righe (lista vuota = set valido)."""
    _check_role(role)
    errors: list[str] = []
    seen: set[str] = set()
    doc_ids = {r.get("id") for r in rows if r.get("type") == "doc"}
    for index, row in enumerate(rows, 1):
        rid = row.get("id")
        where = f"riga {index} ({rid})"
        if not isinstance(rid, str) or not rid:
            errors.append(f"riga {index}: manca 'id'")
            continue
        if rid in seen:
            errors.append(f"{where}: id ripetuto")
        seen.add(rid)
        if role == "embedding":
            if row.get("type") == "doc":
                if not str(row.get("text") or "").strip() or not str(
                    row.get("source") or ""
                ):
                    errors.append(f"{where}: doc senza 'text' o 'source'")
            elif row.get("type") == "query":
                relevant = row.get("relevant")
                if not str(row.get("query") or "").strip():
                    errors.append(f"{where}: query vuota")
                if not isinstance(relevant, list) or not relevant:
                    errors.append(
                        f"{where}: 'relevant' deve essere una lista non vuota"
                    )
                elif not set(relevant) <= doc_ids:
                    errors.append(f"{where}: 'relevant' cita doc inesistenti")
                if "k" in row and (not isinstance(row["k"], int) or row["k"] < 1):
                    errors.append(f"{where}: 'k' deve essere un intero >= 1")
            else:
                errors.append(f"{where}: 'type' deve essere 'doc' o 'query'")
            continue
        if not str(row.get("question") or "").strip():
            errors.append(f"{where}: 'question' vuota")
        errors += [f"{where}: {e}" for e in _groups_errors(row)]
        if role == "vision":
            if row.get("kind") not in ("tavola", "pagina"):
                errors.append(f"{where}: 'kind' deve essere 'tavola' o 'pagina'")
            if not str(row.get("image") or ""):
                errors.append(f"{where}: manca 'image'")
    if role == "embedding":
        if not any(r.get("type") == "query" for r in rows):
            errors.append("nessuna query")
        if not doc_ids:
            errors.append("nessun doc")
    return errors


def vision_schema() -> dict:
    return json.loads(VISION_SCHEMA_PATH.read_text(encoding="utf-8"))


def report_schema() -> dict:
    return json.loads(REPORT_SCHEMA_PATH.read_text(encoding="utf-8"))


def validate_report(report: dict) -> list[str]:
    """Errori rispetto al contratto; `reportPath` e' solo un campo di trasporto."""
    report = {k: v for k, v in report.items() if k != "reportPath"}
    validator = jsonschema.Draft202012Validator(report_schema())
    return [
        ("/".join(str(p) for p in e.path) or "(radice)") + ": " + e.message
        for e in sorted(validator.iter_errors(report), key=lambda e: list(e.path))
    ]


# ------------------------------------------------------------------- punteggio


def _embedding_parts(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    return (
        [r for r in rows if r.get("type") == "doc"],
        [r for r in rows if r.get("type") == "query"],
    )


def evaluate_embedding(
    model: str, rows: list[dict], embed: EmbedFunc, default_k: int = DEFAULT_K
) -> dict:
    """Richiamo@k: per ogni query, quota dei doc rilevanti fra i primi k per coseno.

    Parita' di punteggio risolte con l'ordine dei doc nel set (deterministico). Se
    l'embedder non da' un vettore per la query (None) o solleva, la query vale 0.
    """
    docs, queries = _embedding_parts(rows)
    doc_vectors: dict[str, list[float]] = {}
    for doc in docs:
        vector = embed(doc["text"])
        if vector:
            doc_vectors[doc["id"]] = vector
    details: list[dict] = []
    total = 0.0
    for query in queries:
        k = int(query.get("k") or default_k)
        relevant = list(query["relevant"])
        vector = embed(query["query"])
        retrieved: list[str] = []
        if vector:
            ranked = sorted(
                (
                    (-embeddings.cosine(vector, doc_vectors[d["id"]]), i, d["id"])
                    for i, d in enumerate(docs)
                    if d["id"] in doc_vectors
                )
            )
            retrieved = [doc_id for _s, _i, doc_id in ranked[:k]]
        score = len(set(retrieved) & set(relevant)) / len(relevant)
        total += score
        details.append(
            {
                "id": query["id"],
                "question": query["query"],
                "relevant": relevant,
                "retrieved": retrieved,
                "k": k,
                "score": round(score, 4),
            }
        )
    average = total / len(queries) if queries else 0.0
    return {"model": model, "average": round(average, 4), "details": details}


def evaluate_vision(
    model: str,
    rows: list[dict],
    ask: eval_golden.AskFunc,
    *,
    base_url: str,
    repo_root: Path,
) -> dict:
    """Punteggio per `kind` (tavola vs pagina) e complessivo, a gruppi di parole chiave.

    `ask` riceve in piu' `images=[percorso assoluto]`. Un'immagine mancante e'
    un errore del set, mai un punteggio zero silenzioso.
    """
    details: list[dict] = []
    per_kind: dict[str, list[float]] = {}
    for row in rows:
        image = Path(repo_root) / row["image"]
        if not image.is_file():
            raise RoleEvalError(f"vision {
                    row['id']}: immagine mancante {
                    row['image']}")
        answer = ask(model, row["question"], base_url=base_url, images=[str(image)])
        score = eval_golden.score_answer(answer, row["must_include_any_of_each"])
        per_kind.setdefault(row["kind"], []).append(score)
        details.append(
            {
                "id": row["id"],
                "kind": row["kind"],
                "image": row["image"],
                "question": row["question"],
                "answer": answer,
                "score": round(score, 4),
            }
        )
    every = [s for scores in per_kind.values() for s in scores]
    return {
        "model": model,
        "average": round(sum(every) / len(every), 4) if every else 0.0,
        "byKind": {k: round(sum(v) / len(v), 4) for k, v in per_kind.items()},
        "details": details,
    }


# --------------------------------------------------------- default sostituibili


def _archive_dir(dest_dir: Path | str | None) -> Path | str:
    return dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR


def question_timeout(profile: dict, override: float | None = None) -> float:
    """Timeout per domanda: parametro esplicito, poi `limits.timeout_s` del profilo, poi 300 s."""
    if override is not None:
        return float(override)
    declared = (profile.get("limits") or {}).get("timeout_s")
    try:
        if declared is not None and float(declared) > 0:
            return float(declared)
    except (TypeError, ValueError):
        pass
    return DEFAULT_QUESTION_TIMEOUT


# Campi sovrascrivibili per la sola valutazione (T-044a): mai `temperature`/`seed`, che la
# valutazione fissa per la riproducibilita'.
OVERRIDABLE_FIELDS: frozenset[str] = frozenset(
    {"num_ctx", "num_predict", "think", "keep_alive"}
)


def eval_fields(
    model: str,
    dest_dir: Path | str | None = None,
    param_overrides: dict | None = None,
) -> dict:
    """Parametri di invio del profilo (`ollama_payload_fields`, lo stesso punto unico di
    `providers._ollama`/`ollama_quick_test`) con, per la sola valutazione,
    `temperature = 0` e `seed` fisso. Il profilo non viene modificato.

    `param_overrides` (T-044a) sovrascrive campi di invio solo per questa valutazione:
    quelli di `OVERRIDABLE_FIELDS`, nel posto giusto (`options` o livello superiore).
    """
    fields = local_model_profile.ollama_payload_fields(
        model, dest_dir=_archive_dir(dest_dir)
    )
    options = {**fields["options"]}
    top_level = {k: v for k, v in fields.items() if k != "options"}
    for name, value in (param_overrides or {}).items():
        if name not in OVERRIDABLE_FIELDS:
            raise RoleEvalError(f"parametro non sovrascrivibile: {
                    name!r} (validi: {
                    ', '.join(
                        sorted(OVERRIDABLE_FIELDS))})")
        if name in local_model_profile.OLLAMA_OPTIONS_FIELDS:
            options[name] = value
        else:
            top_level[name] = value
    options.update({"temperature": 0, "seed": EVAL_SEED})
    return {**top_level, "options": options}


def default_ask(
    model: str,
    question: str,
    *,
    base_url: str,
    dest_dir: Path | str | None = None,
    timeout: float = DEFAULT_QUESTION_TIMEOUT,
    trace: dict | None = None,
    param_overrides: dict | None = None,
    **kwargs: Any,
) -> str:
    """Chiamata reale a Ollama con i parametri del profilo; le prove la sostituiscono.

    Ritorna solo `response`: il campo `thinking` non entra mai nel punteggio. Se `trace`
    e' un dizionario, vi scrive `thinking` (bool: c'e' pensiero separato).
    """
    payload = {
        "model": model,
        "prompt": question,
        "stream": False,
        **eval_fields(model, dest_dir, param_overrides),
    }
    response = httpx.post(
        base_url.rstrip("/") + "/api/generate", json=payload, timeout=timeout
    )
    response.raise_for_status()
    data = response.json()
    if trace is not None:
        trace["thinking"] = bool(str(data.get("thinking") or "").strip())
    return str(data.get("response") or "")


def default_embedder(model: str, base_url: str) -> EmbedFunc:
    """Embedder reale via Ollama; le prove lo sostituiscono."""
    return embeddings.ollama_embedder(base_url, model)


# ----------------------------------------------------------------- esecuzione


def _evaluate_tracked(
    model: str,
    rows: list[dict],
    ask: eval_golden.AskFunc | None,
    base_url: str,
    dest_dir: Path | str | None,
    timeout: float,
    param_overrides: dict | None = None,
) -> dict:
    """`eval_golden.evaluate_model` con errori per domanda tracciati (senza modificarlo).

    Una domanda in errore vale 0 (risposta vuota) e porta `error` col tipo; una risposta
    vuota con `thinking` non vuoto porta `emptyResponse: true`.
    """
    traces: list[dict] = []
    first_error: list[BaseException] = []

    def tracked(m: str, question: str, *, base_url: str) -> str:
        trace: dict = {}
        traces.append(trace)
        # `param_overrides` viaggia solo se c'e': le `ask` senza override restano invariate.
        extra = {"param_overrides": param_overrides} if param_overrides else {}
        try:
            if ask is not None:
                return ask(m, question, base_url=base_url, **extra)
            return default_ask(
                m,
                question,
                base_url=base_url,
                dest_dir=dest_dir,
                timeout=timeout,
                trace=trace,
                **extra,
            )
        except httpx.HTTPError as error:
            trace["error"] = type(error).__name__
            first_error.append(error)
            trace["connect"] = isinstance(error, httpx.ConnectError)
            return ""

    result = eval_golden.evaluate_model(model, rows, base_url=base_url, ask=tracked)
    errors = sum(1 for t in traces if "error" in t)
    if (
        errors
        and all(t.get("connect") for t in traces if "error" in t)
        and errors == len(traces)
    ):
        raise first_error[0]  # Ollama spento: nessun report, come prima
    for detail, trace in zip(result["details"], traces, strict=False):
        if "error" in trace:
            detail["error"] = trace["error"]
        elif trace.get("thinking") and not str(detail["answer"]).strip():
            detail["emptyResponse"] = True
    return {**result, "errors": errors}


def _profile_or_raise(profile_id: str, dest_dir: Path | str | None) -> dict:
    profile = local_model_profile.get_profile(
        profile_id,
        dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR,
    )
    if profile is None:
        raise RoleEvalError(f"profilo sconosciuto: {profile_id}")
    return profile


def run_role_eval(
    profile_id: str,
    role: str,
    *,
    ask: eval_golden.AskFunc | None = None,
    embedder: EmbedFunc | None = None,
    dest_dir: Path | str | None = None,
    reports_dir: Path | str | None = None,
    sets_dir: Path | str | None = None,
    base_url: str = eval_golden.DEFAULT_OLLAMA_URL,
    repo_root: Path | str | None = None,
    write: bool = True,
    per_question_timeout: float | None = None,
    param_overrides: dict | None = None,
) -> dict:
    """Valuta il modello del profilo per un ruolo e scrive il report JSON.

    `param_overrides` (T-044a, solo ruoli a domande: code/router) sovrascrive i campi di
    invio per questa sola valutazione, senza salvare il profilo; e' riportato in
    `appliedParameters.paramOverrides`. Una `ask` iniettata lo riceve come argomento
    `param_overrides` (solo se presente).

    Con l'`ask` predefinito la domanda parte con i parametri del profilo (vedi
    `eval_fields`) e il timeout per domanda e' `per_question_timeout`, altrimenti
    `limits.timeout_s` del profilo, altrimenti 300 s. Un errore di rete/timeout su
    una domanda (code/router) la fa valere 0 con `error` nel dettaglio e conta in
    `errors`; oltre il 30% il report e' `incomplete` e non promuove. Se Ollama non
    e' raggiungibile per nessuna domanda (solo `ConnectError`) l'errore risale a chi
    chiama, senza report. Il report riporta `reportPath` se scritto.
    """
    _check_role(role)
    if param_overrides and role in ("embedding", "vision"):
        raise RoleEvalError(f"param_overrides non supportato per il ruolo '{role}'")
    profile = _profile_or_raise(profile_id, dest_dir)
    model = str(profile["ollama_tag"])
    rows = load_set(role, sets_dir)
    problems = validate_rows(role, rows) if rows else []
    if problems:
        raise RoleEvalError(f"set '{role}' non valido: " + "; ".join(problems[:5]))
    set_id = eval_set_id(role, sets_dir)
    started = time.monotonic()
    extra: dict[str, Any] = {}
    metric = "recall_at_k" if role == "embedding" else "keyword_groups"
    status = "completed"
    average: float | None
    details: list[dict]

    if role == "vision" and not rows:
        status = BLOCKED
        extra["reason"] = (
            "nel repository non ci sono tavole di design ne' schermate di pagine da usare: "
            "manca `vision.jsonl` (schema in `vision.schema.json`); non si inventano file"
        )
        average, details = None, []
    elif role == "vision" and ask is None:
        status = BLOCKED
        extra["reason"] = (
            "il set vision esiste ma manca una `ask` con immagini: la chiamata reale a "
            "Ollama con immagini non e' ancora implementata"
        )
        average, details = None, []
    elif role == "vision":
        result = evaluate_vision(
            model,
            rows,
            ask,  # type: ignore[arg-type]  # ask is not None (ramo precedente)
            base_url=base_url,
            repo_root=(
                Path(repo_root) if repo_root else Path(__file__).resolve().parents[1]
            ),
        )
        average, details, extra["byKind"] = (
            result["average"],
            result["details"],
            result["byKind"],
        )
    elif role == "embedding":
        embed = embedder if embedder is not None else default_embedder(model, base_url)
        result = evaluate_embedding(model, rows, embed)
        average, details = result["average"], result["details"]
        extra["k"] = DEFAULT_K
        extra["appliedParameters"] = {"model": model}
    else:
        timeout = question_timeout(profile, per_question_timeout)
        if ask is None or param_overrides:
            extra["appliedParameters"] = {
                "model": model,
                **eval_fields(model, dest_dir, param_overrides),
                "per_question_timeout_s": timeout,
            }
            if param_overrides:
                extra["appliedParameters"]["paramOverrides"] = dict(param_overrides)
        result = _evaluate_tracked(
            model, rows, ask, base_url, dest_dir, timeout, param_overrides
        )
        average, details = result["average"], result["details"]
        extra["errors"] = result["errors"]
        if result["errors"] > MAX_ERROR_RATE * len(rows):
            status = INCOMPLETE
            extra["reason"] = (
                f"{result['errors']} domande su {len(rows)} in errore (timeout/rete): "
                "valutazione non attendibile"
            )

    report = {
        "schema_version": "1.0",
        "contract": "rz.data.role_eval_report",
        "model": model,
        "profileId": profile["id"],
        "profileRevision": int(profile["revision"]),
        "role": role,
        "evalSetId": set_id,
        "metric": metric,
        "status": status,
        "average": average,
        "details": details,
        "durationSeconds": round(time.monotonic() - started, 3),
        "generatedAt": utc_now(),
        **extra,
    }
    errors = validate_report(report)
    if errors:  # difetto interno: mai scrivere un report fuori contratto
        raise RoleEvalError("report non conforme al contratto: " + "; ".join(errors))
    if write:
        report["reportPath"] = str(_write_report(report, reports_dir))
    return report


def _write_report(report: dict, reports_dir: Path | str | None) -> Path:
    directory = Path(
        reports_dir or DEFAULT_REPORTS_DIR
    ) / local_model_profile.profile_id_for_tag(report["profileId"])
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    path = directory / f"{report['role']}-{stamp}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def latest_report_path(
    profile_id: str, role: str, reports_dir: Path | str | None = None
) -> Path | None:
    _check_role(role)
    directory = Path(
        reports_dir or DEFAULT_REPORTS_DIR
    ) / local_model_profile.profile_id_for_tag(profile_id)
    files = sorted(directory.glob(f"{role}-*.json")) if directory.exists() else []
    return files[-1] if files else None


def read_report(path: Path | str) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RoleEvalError(f"report illeggibile: {error}") from None


# ------------------------------------------------------------------- promozione

# un report piu' vecchio di una settimana non promuove
DEFAULT_MAX_AGE_HOURS = 24.0 * 7


class PromotionError(RoleEvalError):
    """La promozione a `stable` e' rifiutata: nessuna scrittura e' avvenuta."""


def _parse_utc(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise PromotionError(f"generatedAt non e' una data valida: {
                value!r}") from None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _with_quality(profile: dict, **changes: Any) -> dict:
    quality = {**(profile.get("quality") or {}), **changes}
    return {**profile, "quality": quality}


def promote_to_stable(
    profile_id: str,
    role: str,
    report_path: Path | str,
    approved_by_owner: bool,
    *,
    dest_dir: Path | str | None = None,
    store: Any = None,
    actor: str = "operatore",
    why: str = "",
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
    now: datetime | None = None,
    sets_dir: Path | str | None = None,
) -> dict:
    """Porta il profilo a `quality.status="stable"` per un ruolo (RFC-011 §8 punto 4).

    Solo se, insieme: `approved_by_owner is True` (esattamente True, mai un valore
    "vero"); il report e' valido (contratto), completo, dello stesso profilo/modello/
    ruolo, della revisione attuale del profilo e del set attuale, piu' recente di
    `max_age_hours`; `quality.min_score` del profilo e' esplicito (> 0) e il
    punteggio lo raggiunge (>=). Scrive con `save_profile` (revisione, audit, ritorno
    indietro con `rollback_profile`). Altrimenti solleva `PromotionError` senza
    toccare l'archivio.
    """
    if approved_by_owner is not True:
        raise PromotionError("serve l'approvazione esplicita del proprietario")
    _check_role(role)
    directory = (
        dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
    )
    profile = local_model_profile.get_profile(profile_id, directory)
    if profile is None:
        raise PromotionError(f"profilo sconosciuto: {profile_id}")
    if role not in (profile.get("roles") or {}).get("assigned", []):
        raise PromotionError(
            f"il profilo {profile_id} non ha il ruolo '{role}' assegnato"
        )
    min_score = float((profile.get("quality") or {}).get("min_score") or 0)
    if min_score <= 0:
        raise PromotionError(
            "quality.min_score e' 0: serve una soglia minima esplicita (> 0) prima di promuovere"
        )

    report = read_report(report_path)
    errors = validate_report(report)
    if errors:
        raise PromotionError("report non valido: " + "; ".join(errors))
    if report["status"] != "completed" or report["average"] is None:
        raise PromotionError(f"valutazione non completata ({
                report['status']}): niente promozione")
    if report["role"] != role:
        raise PromotionError(f"il report e' del ruolo '{
                report['role']}', non '{role}'")
    if report["profileId"] != profile["id"] or report["model"] != profile["ollama_tag"]:
        raise PromotionError("il report non e' di questo profilo/modello")
    if report["profileRevision"] != int(profile["revision"]):
        raise PromotionError(
            f"il profilo e' cambiato dopo la valutazione (revisione {report['profileRevision']} "
            f"-> {profile['revision']}): rivaluta"
        )
    if report["evalSetId"] != eval_set_id(role, sets_dir):
        raise PromotionError(
            "il set di prova e' cambiato dopo la valutazione: rivaluta"
        )
    current = now or datetime.now(timezone.utc)
    age_hours = (current - _parse_utc(report["generatedAt"])).total_seconds() / 3600
    if age_hours > max_age_hours:
        raise PromotionError(f"report troppo vecchio ({
                age_hours:.1f} h, massimo {
                max_age_hours:g} h): rivaluta")
    if age_hours < -1:
        raise PromotionError("il report e' datato nel futuro")
    score = float(report["average"])
    if score < min_score:
        raise PromotionError(f"punteggio {
                score:.4f} sotto la soglia min_score {
                min_score:.4f}")

    return local_model_profile.save_profile(
        _with_quality(
            profile,
            status="stable",
            last_evaluation=report["generatedAt"],
            eval_set_id=report["evalSetId"],
        ),
        dest_dir=directory,
        store=store,
        actor=actor,
        why=why or (f"promosso a stable per il ruolo '{role}': punteggio {
                score:.4f} >= {
                    min_score:.4f}, " "approvato dal proprietario"),
    )


def register_evaluation(
    report: dict,
    *,
    dest_dir: Path | str | None = None,
    store: Any = None,
    actor: str = "operatore",
) -> dict | None:
    """Registra l'esito di una nuova valutazione sul profilo (regola inversa).

    Un modello `stable` la cui nuova valutazione sta sotto `min_score` passa a
    `recovery` (mai a `disabled`), con `last_evaluation` aggiornata; se era stato
    promosso per un altro ruolo (dal prefisso di `quality.eval_set_id`) resta com'e'.
    Negli altri casi non tocca il profilo (nessuna revisione in piu') e restituisce
    None. Restituisce il profilo salvato solo se lo ha cambiato.
    """
    errors = validate_report(report)
    if errors:
        raise RoleEvalError("report non valido: " + "; ".join(errors))
    if report["status"] != "completed" or report["average"] is None:
        return None
    directory = (
        dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
    )
    profile = local_model_profile.get_profile(report["profileId"], directory)
    if profile is None:
        return None
    quality = profile.get("quality") or {}
    min_score = float(quality.get("min_score") or 0)
    promoted_for = str(quality.get("eval_set_id") or "")
    same_role = not promoted_for or promoted_for.startswith(f"roles/{report['role']}@")
    if (
        quality.get("status") != "stable"
        or not same_role
        or float(report["average"]) >= min_score
    ):
        return None
    return local_model_profile.save_profile(
        _with_quality(
            profile, status="recovery", last_evaluation=report["generatedAt"]
        ),
        dest_dir=directory,
        store=store,
        actor=actor,
        why=(f"regola inversa: punteggio {
                float(
                    report['average']):.4f} sotto min_score " f"{
                        min_score:.4f} per il ruolo '{
                            report['role']}': stable -> recovery"),
    )
