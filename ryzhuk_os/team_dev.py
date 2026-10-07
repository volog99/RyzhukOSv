"""Auto-sviluppo della squadra di modelli locali, primo blocco (T-044a, RFC-011 §3.6).

Ciclo deterministico OSSERVA -> PROPONE -> SPERIMENTA (in isolamento) -> APPLICA (solo con
conferma del proprietario) -> ANNULLA, limitato ai PARAMETRI del profilo di un ruolo
(`num_ctx`, `think`, ...). Niente download di modelli, niente addestramento, niente
giudice LLM: il punteggio e' quello di `role_eval` (gruppi di parole chiave), riusato e
non duplicato.

Garanzie:
    * osservare e proporre non chiamano mai Ollama;
    * sperimentare non modifica il profilo ne' il routing: i due report di esperimento
      (baseline e candidato, stesso set e stesso seed) stanno in `<data_dir>/experiments/`,
      separati dai report ufficiali (`role_eval.DEFAULT_REPORTS_DIR`), che restano gli unici
      letti da `observe_team`;
    * applicare richiede `approved_by_owner is True` e i parametri effettivi del profilo ancora
      quelli della base (impronta `params_fingerprint`: una revisione di sola `quality` non conta);
      passa da `local_model_profile.save_profile` (revisione, audit) e non promuove: `quality`
      resta com'e' (la promozione a `stable` e' `role_eval.promote_to_stable`);
    * annullare e' `local_model_profile.rollback_profile` alla revisione base ed e' legato al
      NUMERO di revisione applicata (ritorno indietro esatto): se dopo l'applicazione il profilo
      e' cambiato in qualunque campo, anche solo `quality`, rifiuta (scelta conservativa).

Dati: `data/team_dev/settings.json`, `data/team_dev/proposals/<id>.json` (`data/` e' ignorato
da git); `data_dir` e' un parametro di ogni funzione per le prove. Nessun percorso assoluto
nei file scritti.
"""

from __future__ import annotations

import copy
import hashlib
import itertools
import json
import math
import os
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import jsonschema

from . import local_model_profile, role_eval
from .contracts.common import utc_now
from .model_lab import eval_golden

SCHEMAS_DIR = local_model_profile.SCHEMAS_DIR
SETTINGS_SCHEMA_PATH = SCHEMAS_DIR / "team-dev-settings.schema.json"
PROPOSAL_SCHEMA_PATH = SCHEMAS_DIR / "team-proposal.schema.json"
OBSERVATION_SCHEMA_PATH = SCHEMAS_DIR / "team-observation.schema.json"
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "team_dev"

# Ruoli su cui un cambio di soli parametri ha senso e che hanno un set a domande:
# `embedding` (solo il modello conta) e `vision` (senza set) restano osservati, non proposti.
PROPOSABLE_ROLES: tuple[str, ...] = ("code", "router")
PROPOSAL_FLAGS: frozenset[str] = frozenset(
    {"weak", "stale", "revision_mismatch", "eval_set_mismatch"}
)
GENERATION_KEYS: frozenset[str] = frozenset({"num_ctx", "num_predict", "think"})
LIMITS_KEYS: frozenset[str] = frozenset({"keep_alive"})
# denominatore minimo del rapporto di durata (evita rumore da ~0 s)
MIN_BASELINE_SECONDS = 1.0
GAIN_EPSILON = 1e-9

STATUSES = (
    "proposed",
    "running",
    "experimented",
    "approved",
    "applied",
    "rejected",
    "rolled_back",
    "failed",
)

# Un solo esperimento alla volta (GPU): acquisito da `begin_experiment`, rilasciato
# da `execute_experiment`. E' un lock di processo.
_EXPERIMENT_LOCK = threading.Lock()


class TeamDevError(RuntimeError):
    """Errore del ciclo. `kind`: not_found | conflict | invalid | forbidden | busy."""

    def __init__(self, message: str, kind: str = "invalid"):
        super().__init__(message)
        self.kind = kind


class ExperimentTimeout(TeamDevError):
    def __init__(self, message: str):
        super().__init__(message, "conflict")


# ------------------------------------------------------------------ schemi


def _load_schema(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise TeamDevError(f"schema illeggibile in {
                path.name}: {error}") from None


def _errors(data: dict, schema: dict) -> list[str]:
    validator = jsonschema.Draft202012Validator(schema)
    return [
        ("/".join(str(p) for p in e.path) or "(radice)") + ": " + e.message
        for e in sorted(
            validator.iter_errors(data), key=lambda e: [str(p) for p in e.path]
        )
    ]


def validate_settings(data: dict) -> list[str]:
    errors = _errors(data, _load_schema(SETTINGS_SCHEMA_PATH))
    window = data.get("gpu_window")
    if isinstance(window, dict) and window.get("start") == window.get("end"):
        errors.append("gpu_window: start e end coincidono (finestra vuota o ambigua)")
    return errors


def validate_proposal(data: dict) -> list[str]:
    return _errors(data, _load_schema(PROPOSAL_SCHEMA_PATH))


def validate_observation(data: dict) -> list[str]:
    return _errors(data, _load_schema(OBSERVATION_SCHEMA_PATH))


# ------------------------------------------------------------ file e registro


def _dir(data_dir: Path | str | None) -> Path:
    return Path(data_dir) if data_dir is not None else Path(DEFAULT_DATA_DIR)


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)  # atomico: chi legge non vede mai un file a meta'


def _ledger(store: Any, action: str, actor: str, detail: str, why: str = "") -> None:
    """Riga nel registro firmato (come `local_model_profile._audit`); senza `store`, niente."""
    if store is not None and hasattr(store, "ledger"):
        store.ledger.write(
            action=action, outcome="ok", actor=actor, agent={}, detail=detail, why=why
        )


# --------------------------------------------------------------- impostazioni


def default_settings() -> dict:
    schema = _load_schema(SETTINGS_SCHEMA_PATH)
    return local_model_profile._apply_defaults(schema, {})


def get_settings(data_dir: Path | str | None = None) -> dict:
    path = _dir(data_dir) / "settings.json"
    if not path.exists():
        return default_settings()
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise TeamDevError(f"impostazioni illeggibili: {error}") from None
    filled = local_model_profile._apply_defaults(
        _load_schema(SETTINGS_SCHEMA_PATH), stored
    )
    errors = validate_settings(filled)
    if errors:
        raise TeamDevError("impostazioni non valide: " + "; ".join(errors))
    return filled


def save_settings(
    data: dict,
    data_dir: Path | str | None = None,
    store: Any = None,
    actor: str = "operatore",
    why: str = "",
) -> dict:
    """Valida (schema + finestra), scrive e registra il cambio. Non valide: nulla e' scritto."""
    data = {k: v for k, v in data.items() if k not in ("updated_at", "why")}
    filled = local_model_profile._apply_defaults(
        _load_schema(SETTINGS_SCHEMA_PATH), data
    )
    errors = validate_settings(filled)
    if errors:
        raise TeamDevError("impostazioni non valide: " + "; ".join(errors))
    before = (
        get_settings(data_dir) if (_dir(data_dir) / "settings.json").exists() else None
    )
    saved = {**filled, "updated_at": utc_now()}
    _write_json(_dir(data_dir) / "settings.json", saved)
    changed = sorted(
        k
        for k in saved
        if k != "updated_at" and (before is None or before.get(k) != saved[k])
    )
    _ledger(
        store,
        "team_dev.settings_saved",
        actor,
        f"impostazioni auto-sviluppo: {', '.join(changed) or 'nessun campo'} cambiati",
        why,
    )
    return saved


def in_gpu_window(window: dict | None, local_now: datetime | None = None) -> bool:
    """True se `local_now` (ora locale) e' nella finestra; `None` = sempre. Attraversa la mezzanotte."""
    if not window:
        return True
    current = (local_now or datetime.now()).strftime("%H:%M")
    start, end = window["start"], window["end"]
    if start < end:
        return start <= current < end
    return current >= start or current < end


# ----------------------------------------------------------------- osservazione


def _parse_utc(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _report_rel(path: Path) -> str:
    return f"{path.parent.name}/{path.name}"


def _latest_report(
    profile_id: str, role: str, reports_dir: Path | str | None
) -> tuple[dict | None, str]:
    path = role_eval.latest_report_path(profile_id, role, reports_dir)
    if path is None:
        return None, ""
    try:
        return role_eval.read_report(path), _report_rel(path)
    except role_eval.RoleEvalError:
        return None, ""


def observe_team(
    *,
    dest_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
    reports_dir: Path | str | None = None,
    sets_dir: Path | str | None = None,
    settings: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """Stato della squadra per ruolo e profilo, dai soli report gia' scritti.

    Non chiama Ollama. Segnali (`flags`): `weak` (media < min_score con min_score > 0),
    `no_evaluation`, `incomplete` (report non completato), `stale` (piu' vecchio di
    `stale_days`), `revision_mismatch` / `eval_set_mismatch` (report di un'altra revisione
    del profilo o di un altro set), `not_evaluable` (ruolo senza set di prova).
    """
    settings = settings or get_settings(data_dir)
    current = now or datetime.now(timezone.utc)
    directory = (
        dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
    )
    profiles = local_model_profile.list_profiles(directory)
    role_names = sorted(
        {r for p in profiles for r in (p.get("roles") or {}).get("assigned", [])}
    )
    roles_out: list[dict] = []
    attention: list[dict] = []
    for role in role_names:
        evaluable = role in role_eval.ROLES and bool(role_eval.load_set(role, sets_dir))
        set_id = role_eval.eval_set_id(role, sets_dir) if evaluable else None
        entries: list[dict] = []
        for profile in profiles:
            roles = profile.get("roles") or {}
            if role not in roles.get("assigned", []):
                continue
            quality = profile.get("quality") or {}
            min_score = float(quality.get("min_score") or 0)
            flags: list[str] = []
            latest: dict | None = None
            gap: float | None = None
            if not evaluable:
                flags.append("not_evaluable")
            else:
                report, rel = _latest_report(profile["id"], role, reports_dir)
                if report is None:
                    flags.append("no_evaluation")
                else:
                    generated = _parse_utc(report.get("generatedAt"))
                    age = (
                        round((current - generated).total_seconds() / 86400, 3)
                        if generated
                        else None
                    )
                    average = report.get("average")
                    latest = {
                        "average": average,
                        "status": str(report.get("status")),
                        "durationSeconds": report.get("durationSeconds"),
                        "errors": int(report.get("errors") or 0),
                        "profileRevision": report.get("profileRevision"),
                        "evalSetId": report.get("evalSetId"),
                        "generatedAt": report.get("generatedAt"),
                        "ageDays": age,
                        "reportPath": rel,
                    }
                    if report.get("status") != "completed" or average is None:
                        flags.append("incomplete")
                    else:
                        gap = round(float(average) - min_score, 4)
                        if min_score > 0 and float(average) < min_score:
                            flags.append("weak")
                    if age is None or age > float(settings["stale_days"]):
                        flags.append("stale")
                    if _report_revision_mismatch(report, profile, directory):
                        flags.append("revision_mismatch")
                    if report.get("evalSetId") != set_id:
                        flags.append("eval_set_mismatch")
            entries.append(
                {
                    "profileId": profile["id"],
                    "ollamaTag": profile["ollama_tag"],
                    "enabled": bool(profile.get("enabled")),
                    "priority": (roles.get("priority") or {}).get(role),
                    "revision": int(profile["revision"]),
                    "minScore": min_score,
                    "qualityStatus": str(quality.get("status") or "candidate"),
                    "latest": latest,
                    "gap": gap,
                    "flags": flags,
                }
            )
            if flags and flags != ["not_evaluable"]:
                attention.append(
                    {"role": role, "profileId": profile["id"], "flags": flags}
                )
        roles_out.append({"role": role, "evaluable": evaluable, "profiles": entries})
    observation = {
        "schema_version": "1.0",
        "contract": "rz.data.team_observation",
        "generatedAt": utc_now(),
        "staleDays": float(settings["stale_days"]),
        "roles": roles_out,
        "attention": attention,
    }
    problems = validate_observation(observation)
    if problems:  # difetto interno: mai restituire un'osservazione fuori contratto
        raise TeamDevError(
            "osservazione non conforme al contratto: " + "; ".join(problems)
        )
    return observation


# ---------------------------------------------------------------------- proposte

BLOCKED_FILE = "blocked_overrides.json"


def _blocked_path(data_dir: Path | str | None) -> Path:
    return _dir(data_dir) / BLOCKED_FILE


def _blocked_entry_ok(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and isinstance(entry.get("proposalId"), str)
        and isinstance(entry.get("profileId"), str)
        and isinstance(entry.get("role"), str)
        and isinstance(entry.get("baseRevision"), int)
        and not isinstance(entry.get("baseRevision"), bool)
        and isinstance(entry.get("overrides"), dict)
    )


def load_blocked_overrides(data_dir: Path | str | None = None) -> list[dict]:
    """Blocked override combinations (file `blocked_overrides.json` in `data_dir`).

    A missing, unreadable or malformed file yields an empty list and malformed entries are
    dropped: a damaged block list must never stop the proposal cycle."""
    path = _blocked_path(data_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    entries = data.get("blocked") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    return [e for e in entries if _blocked_entry_ok(e)]


def _block_override(proposal: dict, reason: str, data_dir: Path | str | None) -> None:
    """Remember that this combination cannot be evaluated for this profile revision."""
    entries = [
        e for e in load_blocked_overrides(data_dir) if e["proposalId"] != proposal["id"]
    ]
    entries.append(
        {
            "proposalId": proposal["id"],
            "profileId": proposal["profileId"],
            "role": proposal["role"],
            "baseRevision": int(proposal["baseline"]["revision"]),
            "paramsFingerprint": proposal["baseline"].get("paramsFingerprint"),
            "overrides": proposal["candidate"]["overrides"],
            "reason": reason,
            "at": utc_now(),
        }
    )
    _write_json(_blocked_path(data_dir), {"schema_version": "1.0", "blocked": entries})


def _proposal_path(proposal_id: str, data_dir: Path | str | None) -> Path:
    if not (
        isinstance(proposal_id, str)
        and proposal_id.startswith("tp-")
        and proposal_id[3:].isalnum()
    ):
        raise TeamDevError(f"id proposta non valido: {
                proposal_id!r}", "not_found")
    return _dir(data_dir) / "proposals" / f"{proposal_id}.json"


def params_fingerprint(profile: dict) -> str:
    """Stable hash of the profile fields that change what is sent to Ollama.

    Choice (checked against `local_model_profile.resolve_request_params` and
    `ollama_payload_fields`): the request parameters are resolved only from
    `generation` and `limits` (profile level; role rules and task behaviour come from
    outside the profile), and the evaluated model is `ollama_tag`. Everything else
    (`quality`, `roles`, `enabled`, notes, audit) does not reach the Ollama payload, so a
    revision touching only those keeps the same fingerprint.
    """
    canonical = json.dumps(
        {
            "ollama_tag": profile.get("ollama_tag"),
            "generation": profile.get("generation") or {},
            "limits": profile.get("limits") or {},
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def effective_params_unchanged(
    profile: dict, reference: dict | int | None, dest_dir: Path | str | None = None
) -> bool:
    """True if `profile` has the same effective parameters as `reference`.

    `reference` is a profile snapshot or a revision number (rebuilt through
    `local_model_profile.get_profile_revision`). A missing snapshot counts as changed.
    """
    if isinstance(reference, int) and not isinstance(reference, bool):
        directory = (
            dest_dir
            if dest_dir is not None
            else local_model_profile.DEFAULT_ARCHIVE_DIR
        )
        reference = local_model_profile.get_profile_revision(
            profile["id"], reference, directory
        )
    if not isinstance(reference, dict):
        return False
    return params_fingerprint(profile) == params_fingerprint(reference)


def _report_revision_mismatch(
    report: dict, profile: dict, directory: Path | str
) -> bool:
    """A report is "of another revision" only if the effective parameters differ."""
    revision = report.get("profileRevision")
    if revision == int(profile["revision"]):
        return False
    if not isinstance(revision, int) or isinstance(revision, bool):
        return True
    return not effective_params_unchanged(profile, revision, directory)


def _base_changed(proposal: dict, profile: dict) -> bool:
    """Has the profile moved away from the proposal base? Fingerprint if the proposal has
    one; older proposals (no `paramsFingerprint`) fall back to the revision number."""
    baseline = proposal["baseline"]
    fingerprint = baseline.get("paramsFingerprint")
    if isinstance(fingerprint, str) and fingerprint:
        return params_fingerprint(profile) != fingerprint
    return int(profile["revision"]) != int(baseline["revision"])


def proposal_id_for(
    profile_id: str, role: str, base_fingerprint: str, overrides: dict
) -> str:
    """Stable id: same combination + same effective base parameters = same proposal."""
    canonical = json.dumps(
        [profile_id, role, base_fingerprint, overrides],
        sort_keys=True,
        ensure_ascii=False,
    )
    return "tp-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def _legacy_proposal_id(
    profile_id: str, role: str, base_revision: int, overrides: dict
) -> str:
    """Id of the pre-T-045c format (revision number); only to honour old blocked entries."""
    canonical = json.dumps(
        [profile_id, role, int(base_revision), overrides],
        sort_keys=True,
        ensure_ascii=False,
    )
    return "tp-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def get_proposal(proposal_id: str, data_dir: Path | str | None = None) -> dict:
    path = _proposal_path(proposal_id, data_dir)
    if not path.exists():
        raise TeamDevError(f"proposta sconosciuta: {proposal_id}", "not_found")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise TeamDevError(f"proposta illeggibile: {error}") from None


def list_proposals(
    data_dir: Path | str | None = None,
    *,
    status: str | None = None,
    role: str | None = None,
) -> list[dict]:
    directory = _dir(data_dir) / "proposals"
    out: list[dict] = []
    for path in sorted(directory.glob("tp-*.json")) if directory.exists() else []:
        try:
            proposal = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (status is None or proposal.get("status") == status) and (
            role is None or proposal.get("role") == role
        ):
            out.append(proposal)
    return sorted(out, key=lambda p: (p.get("createdAt", ""), p["id"]))


def _save_proposal(proposal: dict, data_dir: Path | str | None) -> dict:
    proposal["updatedAt"] = utc_now()
    problems = validate_proposal(proposal)
    if problems:  # difetto interno: mai scrivere una proposta fuori contratto
        raise TeamDevError("proposta non conforme al contratto: " + "; ".join(problems))
    _write_json(_proposal_path(proposal["id"], data_dir), proposal)
    return proposal


def _transition(
    proposal: dict, status: str, note: str = "", actor: str = "team_dev"
) -> None:
    proposal["status"] = status
    entry = {"at": utc_now(), "status": status}
    if note:
        entry["note"] = note
    if actor:
        entry["actor"] = actor
    proposal["history"].append(entry)


def _candidate_overrides(profile: dict, grid: dict) -> list[dict]:
    """Combinazioni della griglia diverse dai parametri correnti; ogni override porta solo
    le chiavi che differiscono. Valori sopra i tetti del profilo (`max_input_tokens` per
    `num_ctx`, `max_output_tokens` per `num_predict`) sono esclusi."""
    effective = local_model_profile.resolve_request_params(profile)["parameters"]
    limits = profile.get("limits") or {}
    keys = sorted(k for k, values in grid.items() if values)
    allowed: dict[str, list] = {}
    for key in keys:
        values = list(grid[key])
        if key == "num_ctx" and limits.get("max_input_tokens"):
            values = [v for v in values if v <= int(limits["max_input_tokens"])]
        if key == "num_predict" and limits.get("max_output_tokens"):
            values = [
                v for v in values if v < 0 or v <= int(limits["max_output_tokens"])
            ]
        if values:
            allowed[key] = values
    out: list[dict] = []
    for combo in itertools.product(*(allowed[k] for k in allowed)):
        # `is` per i booleani: `think: False == 0` non deve confondersi
        diff = {
            k: v
            for k, v in zip(allowed, combo, strict=True)
            if type(effective.get(k)) is not type(v) or effective.get(k) != v
        }
        if diff:
            out.append(diff)
    return out


def _risks_for(overrides: dict, profile: dict) -> list[str]:
    effective = local_model_profile.resolve_request_params(profile)["parameters"]
    risks = [
        "cambia solo parametri del profilo: nessun modello scaricato, nessun addestramento",
        "il punteggio e' a parole chiave: puo' non cogliere un peggioramento di qualita'",
    ]
    ctx = overrides.get("num_ctx")
    if ctx is not None and ctx < int(effective.get("num_ctx") or 0):
        risks.append(
            f"num_ctx {ctx}: contesto ridotto, prompt lunghi possono venire troncati"
        )
    if ctx is not None and ctx > int(effective.get("num_ctx") or 0):
        risks.append(f"num_ctx {ctx}: piu' VRAM per la cache (consumo non misurato)")
    if overrides.get("think") not in (None, False):
        risks.append("think attivo: risposte piu' lente e piu' lunghe")
    if "keep_alive" in overrides:
        risks.append("keep_alive: cambia quanto il modello resta in memoria")
    return risks


def propose_changes(
    *,
    dest_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
    reports_dir: Path | str | None = None,
    sets_dir: Path | str | None = None,
    settings: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """Genera e salva proposte `param_change` per i ruoli deboli/obsoleti (nessun Ollama).

    Idempotente: una proposta gia' presente (stesso id) non e' toccata ne' duplicata.
    Ritorna `{"created": [...], "existing": [...], "skipped": [{role, profileId, reason}]}`.
    """
    settings = settings or get_settings(data_dir)
    directory = (
        dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
    )
    observation = observe_team(
        dest_dir=dest_dir,
        data_dir=data_dir,
        reports_dir=reports_dir,
        sets_dir=sets_dir,
        settings=settings,
        now=now,
    )
    created: list[dict] = []
    existing: list[dict] = []
    skipped: list[dict] = []
    blocked_entries = load_blocked_overrides(data_dir)
    # entries with a fingerprint match by id (which embeds it); older ones by
    # (id, revision)
    blocked_ids = {
        e["proposalId"] for e in blocked_entries if e.get("paramsFingerprint")
    }
    blocked_legacy = {
        (e["proposalId"], e["baseRevision"])
        for e in blocked_entries
        if not e.get("paramsFingerprint")
    }
    for item in observation["attention"]:
        role, profile_id, flags = item["role"], item["profileId"], item["flags"]
        trigger = sorted(set(flags) & PROPOSAL_FLAGS)
        if not trigger:
            continue  # es. solo `no_evaluation`/`incomplete`: prima serve una valutazione
        profile = local_model_profile.get_profile(profile_id, directory)
        if profile is None:
            continue
        if role not in PROPOSABLE_ROLES:
            skipped.append(
                {
                    "role": role,
                    "profileId": profile_id,
                    "reason": "ruolo non ottimizzabile con soli parametri",
                }
            )
            continue
        if not profile.get("enabled"):
            skipped.append(
                {
                    "role": role,
                    "profileId": profile_id,
                    "reason": "profilo disabilitato",
                }
            )
            continue
        entry = next(
            e
            for r in observation["roles"]
            if r["role"] == role
            for e in r["profiles"]
            if e["profileId"] == profile_id
        )
        latest = entry["latest"] or {}
        limits = profile.get("limits") or {}
        minutes = max(
            1.0, math.ceil(2 * float(latest.get("durationSeconds") or 0) / 60)
        )
        overrides_list = _candidate_overrides(profile, settings["param_grid"])
        if not overrides_list:
            skipped.append(
                {
                    "role": role,
                    "profileId": profile_id,
                    "reason": "nessuna combinazione diversa nella griglia",
                }
            )
        for overrides in overrides_list:
            fingerprint = params_fingerprint(profile)
            proposal_id = proposal_id_for(profile_id, role, fingerprint, overrides)
            legacy_id = _legacy_proposal_id(
                profile_id, role, int(profile["revision"]), overrides
            )
            if (
                proposal_id in blocked_ids
                or (legacy_id, int(profile["revision"])) in blocked_legacy
            ):
                skipped.append(
                    {
                        "role": role,
                        "profileId": profile_id,
                        "reason": "blocked_override",
                        "overrides": overrides,
                    }
                )
                continue
            path = _proposal_path(proposal_id, data_dir)
            if path.exists():
                existing.append(get_proposal(proposal_id, data_dir))
                continue
            now_iso = utc_now()
            proposal = {
                "schema_version": "1.0",
                "contract": "rz.data.team_proposal",
                "id": proposal_id,
                "kind": "param_change",
                "role": role,
                "profileId": profile_id,
                "status": "proposed",
                "triggers": trigger,
                "baseline": {
                    "revision": int(profile["revision"]),
                    "paramsFingerprint": fingerprint,
                    "average": latest.get("average"),
                    "reportPath": latest.get("reportPath") or None,
                    "evalSetId": latest.get("evalSetId"),
                },
                "candidate": {"overrides": overrides},
                "cost": {
                    "minutes_est": (
                        minutes if latest else float(settings["max_experiment_minutes"])
                    ),
                    "vram_gb_max": limits.get("vram_max_gb"),
                    "disk_gb": 0,
                },
                "risks": _risks_for(overrides, profile),
                "history": [
                    {
                        "at": now_iso,
                        "status": "proposed",
                        "note": "segnali: " + ", ".join(trigger),
                        "actor": "team_dev",
                    }
                ],
                "createdAt": now_iso,
                "updatedAt": now_iso,
            }
            created.append(_save_proposal(proposal, data_dir))
    return {"created": created, "existing": existing, "skipped": skipped}


# -------------------------------------------------------------------- esperimento


def _profile_of(proposal: dict, dest_dir: Path | str | None) -> dict:
    directory = (
        dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
    )
    profile = local_model_profile.get_profile(proposal["profileId"], directory)
    if profile is None:
        raise TeamDevError(f"profilo sconosciuto: {
                proposal['profileId']}", "not_found")
    return profile


def begin_experiment(
    proposal_id: str,
    *,
    dest_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
    settings: dict | None = None,
    local_now: datetime | None = None,
    store: Any = None,
    actor: str = "team_dev",
) -> dict:
    """Controlli sincroni + passaggio a `running` con il lock acquisito.

    Rifiuta (nessuna modifica) se: auto-sviluppo disattivato, fuori dalla finestra GPU,
    altro esperimento in corso, stato non idoneo, profilo non piu' alla revisione base.
    Chi ha ottenuto `running` DEVE chiamare `execute_experiment`, che rilascia il lock.
    """
    proposal = get_proposal(proposal_id, data_dir)
    settings = settings or get_settings(data_dir)
    if not settings["enabled"]:
        raise TeamDevError("auto-sviluppo disattivato (enabled = false)", "conflict")
    if not in_gpu_window(settings["gpu_window"], local_now):
        window = settings["gpu_window"]
        raise TeamDevError(
            f"fuori dalla finestra GPU {window['start']}-{window['end']}", "conflict"
        )
    if proposal["status"] not in ("proposed", "failed", "running"):
        raise TeamDevError(f"la proposta e' in stato '{
                proposal['status']}': non si puo' sperimentare", "conflict")
    profile = _profile_of(proposal, dest_dir)
    if _base_changed(proposal, profile):
        raise TeamDevError(
            "base cambiata: i parametri effettivi del profilo non sono piu' quelli della proposta "
            f"(revisione {proposal['baseline']['revision']} -> {profile['revision']})",
            "conflict",
        )
    if not _EXPERIMENT_LOCK.acquire(blocking=False):
        raise TeamDevError("un altro esperimento e' in corso", "busy")
    try:
        # uno stato `running` con lock libero e' un residuo di un processo
        # interrotto
        _transition(proposal, "running", "esperimento avviato", actor)
        proposal.pop("reason", None)
        proposal.pop("comparison", None)
        _save_proposal(proposal, data_dir)
    except BaseException:
        _EXPERIMENT_LOCK.release()
        raise
    _ledger(
        store,
        "team_dev.experiment_started",
        actor,
        f"{proposal_id} ({proposal['profileId']}/{proposal['role']})",
    )
    return proposal


def _fail(
    proposal: dict, reason: str, data_dir: Path | str | None, store: Any, actor: str
) -> dict:
    proposal["reason"] = reason
    _transition(proposal, "failed", reason, actor)
    _save_proposal(proposal, data_dir)
    _ledger(store, "team_dev.experiment_failed", actor, f"{proposal['id']}: {reason}")
    return proposal


def execute_experiment(
    proposal_id: str,
    *,
    ask: eval_golden.AskFunc | None = None,
    dest_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
    sets_dir: Path | str | None = None,
    settings: dict | None = None,
    base_url: str = eval_golden.DEFAULT_OLLAMA_URL,
    clock: Callable[[], float] = time.monotonic,
    store: Any = None,
    actor: str = "team_dev",
) -> dict:
    """Rivaluta baseline (parametri correnti) e candidato (`param_overrides`) sullo stesso set
    e con lo stesso seed, dentro `max_experiment_minutes`. Rilascia il lock. Non modifica mai
    il profilo. Ritorna la proposta aggiornata (`experimented` o `failed`)."""
    try:
        proposal = get_proposal(proposal_id, data_dir)
        settings = settings or get_settings(data_dir)
        overrides = proposal["candidate"]["overrides"]
        role, profile_id = proposal["role"], proposal["profileId"]
        try:
            profile = _profile_of(proposal, dest_dir)
            deadline = clock() + float(settings["max_experiment_minutes"]) * 60
            timeout = role_eval.question_timeout(profile)
            directory = (
                dest_dir
                if dest_dir is not None
                else local_model_profile.DEFAULT_ARCHIVE_DIR
            )
            experiments = _dir(data_dir) / "experiments"

            def bounded(
                model: str,
                question: str,
                *,
                base_url: str,
                param_overrides: dict | None = None,
                **kw: Any,
            ) -> str:
                remaining = deadline - clock()
                if remaining <= 0:
                    raise ExperimentTimeout(f"superato il tempo massimo di {
                            settings['max_experiment_minutes']:g} minuti")
                extra = {"param_overrides": param_overrides} if param_overrides else {}
                if ask is not None:
                    return ask(model, question, base_url=base_url, **extra)
                return role_eval.default_ask(
                    model,
                    question,
                    base_url=base_url,
                    dest_dir=directory,
                    timeout=max(1.0, min(timeout, remaining)),
                    **extra,
                    **kw,
                )

            common: dict[str, Any] = {
                "ask": bounded,
                "dest_dir": dest_dir,
                "reports_dir": experiments,
                "sets_dir": sets_dir,
                "base_url": base_url,
                "write": True,
            }
            base_report = role_eval.run_role_eval(profile_id, role, **common)
            cand_report = role_eval.run_role_eval(
                profile_id, role, param_overrides=overrides, **common
            )
            current = local_model_profile.get_profile(profile_id, directory)
            if current is None or _base_changed(proposal, current):
                return _fail(
                    proposal,
                    "base cambiata durante l'esperimento",
                    data_dir,
                    store,
                    actor,
                )
        except ExperimentTimeout as error:
            return _fail(proposal, str(error), data_dir, store, actor)
        except (
            role_eval.RoleEvalError,
            TeamDevError,
            httpx.HTTPError,
            OSError,
        ) as error:
            return _fail(
                proposal, f"esperimento non riuscito: {error}", data_dir, store, actor
            )

        for label, report in (("baseline", base_report), ("candidato", cand_report)):
            if report["status"] != "completed" or report["average"] is None:
                reason = f"valutazione del {label} non completata ({
                    report['status']})"
                if (
                    label == "candidato"
                ):  # baseline is fine: the override itself is the culprit
                    _block_override(proposal, reason, data_dir)
                return _fail(proposal, reason, data_dir, store, actor)
        base_avg, cand_avg = float(base_report["average"]), float(
            cand_report["average"]
        )
        delta = round(cand_avg - base_avg, 4)
        ratio = round(
            float(cand_report["durationSeconds"])
            / max(float(base_report["durationSeconds"]), MIN_BASELINE_SECONDS),
            4,
        )
        errors = int(cand_report.get("errors") or 0)
        comparison: dict[str, Any] = {
            "baselineAverage": base_avg,
            "candidateAverage": cand_avg,
            "delta": delta,
            "durationRatio": ratio,
            "errors": errors,
            "baselineErrors": int(base_report.get("errors") or 0),
            "evalSetId": cand_report["evalSetId"],
            "reports": {
                "baseline": _experiment_rel(base_report, experiments),
                "candidate": _experiment_rel(cand_report, experiments),
            },
            "improved": bool(
                delta + GAIN_EPSILON >= float(settings["min_gain"])
                and errors == 0
                and ratio <= float(settings["max_duration_ratio"])
            ),
        }
        if cand_report.get("byKind"):
            comparison["perKind"] = {
                "baseline": base_report.get("byKind") or {},
                "candidate": cand_report["byKind"],
            }
        proposal["comparison"] = comparison
        _transition(
            proposal,
            "experimented",
            f"delta {
                delta:+.4f}, durata x{
                ratio:.2f}, errori {errors}, migliorato: {
                comparison['improved']}",
            actor,
        )
        _save_proposal(proposal, data_dir)
        _ledger(store, "team_dev.experiment_done", actor, f"{proposal_id}: delta {
                delta:+.4f}")
        return proposal
    finally:
        _EXPERIMENT_LOCK.release()


def _experiment_rel(report: dict, experiments: Path) -> str | None:
    raw = report.get("reportPath")
    if not raw:
        return None
    try:
        return Path(raw).relative_to(experiments).as_posix()
    except ValueError:
        return Path(raw).name


def run_experiment(proposal_id: str, **kwargs: Any) -> dict:
    """`begin_experiment` + `execute_experiment` in modo sincrono (per prove e script)."""
    begin_keys = {"dest_dir", "data_dir", "settings", "local_now", "store", "actor"}
    begin_experiment(
        proposal_id, **{k: v for k, v in kwargs.items() if k in begin_keys}
    )
    execute_kwargs = {k: v for k, v in kwargs.items() if k != "local_now"}
    return execute_experiment(proposal_id, **execute_kwargs)


# ------------------------------------------------------- applica / annulla / rifiuta


def apply_proposal(
    proposal_id: str,
    approved_by_owner: bool,
    *,
    dest_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
    store: Any = None,
    approved_by: str = "",
) -> dict:
    """Applica gli override al profilo (nuova revisione, `actor="team_dev"`). Non promuove:
    `quality` resta com'e'. Richiede `approved_by_owner is True` (identita' stretta)."""
    if approved_by_owner is not True:
        raise TeamDevError(
            "serve l'approvazione esplicita del proprietario", "forbidden"
        )
    proposal = get_proposal(proposal_id, data_dir)
    if proposal["status"] != "experimented":
        raise TeamDevError(
            f"la proposta e' in stato '{
                proposal['status']}': si applica solo dopo l'esperimento",
            "conflict",
        )
    comparison = proposal.get("comparison") or {}
    if comparison.get("improved") is not True:
        raise TeamDevError(
            "l'esperimento non ha mostrato un miglioramento: niente applicazione",
            "conflict",
        )
    profile = _profile_of(proposal, dest_dir)
    base = int(proposal["baseline"]["revision"])
    if _base_changed(proposal, profile):
        raise TeamDevError(
            "base cambiata: i parametri effettivi del profilo sono cambiati "
            f"(revisione {profile['revision']}, la proposta parte dalla {base})",
            "conflict",
        )
    updated = copy.deepcopy(profile)
    for name, value in proposal["candidate"]["overrides"].items():
        if name in GENERATION_KEYS:
            updated.setdefault("generation", {})[name] = value
        elif name in LIMITS_KEYS:
            updated.setdefault("limits", {})[name] = value
        else:
            raise TeamDevError(f"parametro non applicabile: {name!r}")
    directory = (
        dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
    )
    try:
        saved = local_model_profile.save_profile(
            updated,
            dest_dir=directory,
            store=store,
            actor="team_dev",
            why=(f"proposta {proposal_id} ({
                    proposal['role']}): " f"{
                    json.dumps(
                        proposal['candidate']['overrides'], sort_keys=True)}, " f"delta {
                        comparison['delta']:+.4f}, approvata dal proprietario"),
        )
    except local_model_profile.ProfileError as error:
        raise TeamDevError(f"profilo non valido dopo la modifica: {error}") from None
    proposal["appliedRevision"] = int(saved["revision"])
    _transition(proposal, "applied", f"applicata come revisione {
            saved['revision']}", approved_by or "owner")
    return _save_proposal(proposal, data_dir)


def undo_proposal(
    proposal_id: str,
    *,
    dest_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
    store: Any = None,
    actor: str = "operatore",
) -> dict:
    """Riporta il profilo alla revisione base (bit per bit). Solo da `applied` e solo se il
    profilo e' ancora alla revisione applicata (altrimenti si perderebbero modifiche altrui).
    """
    proposal = get_proposal(proposal_id, data_dir)
    if proposal["status"] != "applied":
        raise TeamDevError(f"la proposta e' in stato '{
                proposal['status']}': niente da annullare", "conflict")
    profile = _profile_of(proposal, dest_dir)
    if int(profile["revision"]) != int(proposal["appliedRevision"]):
        raise TeamDevError(
            "il profilo e' cambiato dopo l'applicazione: annullare perderebbe modifiche successive",
            "conflict",
        )
    directory = (
        dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
    )
    try:
        local_model_profile.rollback_profile(
            proposal["profileId"],
            dest_dir=directory,
            to_revision=int(proposal["baseline"]["revision"]),
            store=store,
            actor=actor,
            why=f"annullata la proposta {proposal_id}",
        )
    except local_model_profile.ProfileError as error:
        raise TeamDevError(
            f"ritorno indietro impossibile: {error}", "conflict"
        ) from None
    _transition(
        proposal,
        "rolled_back",
        f"profilo riportato alla revisione {proposal['baseline']['revision']}",
        actor,
    )
    return _save_proposal(proposal, data_dir)


def reject_proposal(
    proposal_id: str,
    *,
    data_dir: Path | str | None = None,
    store: Any = None,
    actor: str = "operatore",
) -> dict:
    proposal = get_proposal(proposal_id, data_dir)
    if proposal["status"] not in ("proposed", "experimented", "failed"):
        raise TeamDevError(f"la proposta e' in stato '{
                proposal['status']}': non si rifiuta", "conflict")
    _transition(proposal, "rejected", "rifiutata", actor)
    _save_proposal(proposal, data_dir)
    _ledger(store, "team_dev.proposal_rejected", actor, proposal_id)
    return proposal
