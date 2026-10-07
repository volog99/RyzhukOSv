"""Profili dei modelli locali (T-040, RFC-011 §3.1-§3.2, ADR-082/ADR-096).

Un profilo per modello Ollama, validato su `rz.data.local_model_profile` 1.0
(schema in `schemas/contracts/local-model-profile.schema.json`, copia locale
del canonico in `ryzhukai.net/docs/contracts/data/`). L'archivio e' file per
file, uno per modello: `data/local_models/<id>.json` (attuale) + una cartella
`data/local_models/<id>/history/<revisione>.json` con ogni versione precedente
(lo "snapshot" del requisito 5).

Non si duplica nulla di gia' esistente:
    registro firmato   riusa `ledger.py` via `Store.ledger` (stesso file
                        `data/registro.log` di costi e credenziali)
    evento firmato      riusa `contracts/events.py` (`EventEnvelope`) via
                        `Store.contracts.append_event` (stessa tabella
                        `domain_events` di `contract_store.py`)
nessun nuovo bus, nessun nuovo file di firma.

Precedenza (requisito 6, stessa regola restrittiva di ADR-069/§3.6 di
`behavior_profiles.py`): default del contratto -> profilo del modello ->
regole del ruolo -> Behavior Profile del task. Per i campi "tetto" (limiti di
quantita': `num_ctx`, `num_predict`, i campi di `limits`) un livello piu'
specifico puo' solo restringere, mai allargare, il tetto posto da uno piu'
generale. Per i campi di stile (`temperature`, `think`, `format`, ...) vince
il livello piu' specifico che li definisce.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import jsonschema

from .contracts.events import EventEnvelope

SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "schemas" / "contracts"
PROFILE_SCHEMA_PATH = SCHEMAS_DIR / "local-model-profile.schema.json"
SERVER_SETTINGS_SCHEMA_PATH = SCHEMAS_DIR / "ollama-server-settings.schema.json"

_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_ARCHIVE_DIR = _DATA_DIR / "local_models"
DEFAULT_SERVER_SETTINGS_PATH = Path("data/local_models") / "_server_settings.json"
LEGACY_CAPABILITIES_PATH = _DATA_DIR / "local_models.json"

# Campi "tetto" (RFC-011 §3.1 'Limiti' + num_ctx/num_predict di 'Parametri di
# generazione'): un livello piu' specifico puo' solo restringerli (min),
# mai allargarli oltre quanto posto da un livello piu' generale.
CEILING_FIELDS: frozenset[str] = frozenset(
    {
        "num_ctx",
        "num_predict",
        "max_input_tokens",
        "max_output_tokens",
        "timeout_s",
        "parallel_requests",
        "max_calls_per_hour",
        "max_tokens_per_day",
        "vram_max_gb",
    }
)
# Campi "di stile": vince il livello piu' specifico che li definisce, nessuna
# restrizione numerica.
OVERRIDE_FIELDS: frozenset[str] = frozenset(
    {
        "temperature",
        "top_p",
        "top_k",
        "min_p",
        "repeat_penalty",
        "repeat_last_n",
        "seed",
        "stop",
        "think",
        "format",
        "keep_alive",
    }
)


class ProfileError(RuntimeError):
    """Il profilo non esiste, non si legge, o non rispetta lo schema."""


# --------------------------------------------------------------- schema


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ProfileError(f"schema illeggibile in {path}: {error}") from None


def profile_schema() -> dict:
    return _load_json(PROFILE_SCHEMA_PATH)


def server_settings_schema() -> dict:
    return _load_json(SERVER_SETTINGS_SCHEMA_PATH)


def _errors(data: dict, schema: dict) -> list[str]:
    validator = jsonschema.Draft202012Validator(schema)
    out = []
    for error in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        where = "/".join(str(p) for p in error.path) or "(radice)"
        out.append(f"{where}: {error.message}")
    return out


def validate_profile(data: dict, schema: dict | None = None) -> list[str]:
    """Gli errori del profilo rispetto allo schema completo (jsonschema Draft 2020-12)."""
    return _errors(data, schema if schema is not None else profile_schema())


def validate_server_settings(data: dict, schema: dict | None = None) -> list[str]:
    return _errors(data, schema if schema is not None else server_settings_schema())


def _apply_defaults(schema: dict, data: dict) -> dict:
    """Riempie i campi assenti con i `default` dello schema, ricorsivamente.

    Questo e' "il codice contiene solo i default del contratto" (RFC §3.1):
    nessun valore fisso altrove, solo quello dichiarato qui nello schema.
    """
    out = dict(data)
    for name, spec in (schema.get("properties") or {}).items():
        if name not in out:
            if "default" in spec:
                out[name] = copy.deepcopy(spec["default"])
            elif spec.get("type") == "object":
                out[name] = {}
        if spec.get("type") == "object" and isinstance(out.get(name), dict):
            out[name] = _apply_defaults(spec, out[name])
    return out


def apply_profile_defaults(data: dict) -> dict:
    return _apply_defaults(profile_schema(), data)


def apply_server_settings_defaults(data: dict) -> dict:
    return _apply_defaults(server_settings_schema(), data)


def contract_defaults() -> dict:
    """I soli default del contratto: un profilo "vuoto" passato per lo schema."""
    return apply_profile_defaults({})


# ---------------------------------------------------------------- diff


def diff_profiles(before: dict | None, after: dict) -> list[dict]:
    """Differenza campo per campo, mostrata prima di salvare (requisito 5)."""
    before = before or {}
    changes: list[dict] = []

    def walk(prefix: str, old: Any, new: Any) -> None:
        if isinstance(old, dict) or isinstance(new, dict):
            old = old if isinstance(old, dict) else {}
            new = new if isinstance(new, dict) else {}
            for key in sorted(set(old) | set(new)):
                walk(f"{prefix}.{key}" if prefix else key, old.get(key), new.get(key))
            return
        if old != new:
            changes.append({"path": prefix, "before": old, "after": new})

    walk("", before, after)
    return changes


# ------------------------------------------------------------- archivio


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9._-]", "-", value.strip().lower())


def _profile_path(profile_id: str, dest_dir: Path) -> Path:
    return Path(dest_dir) / f"{_slug(profile_id)}.json"


def _history_dir(profile_id: str, dest_dir: Path) -> Path:
    return Path(dest_dir) / _slug(profile_id) / "history"


def _history_path(profile_id: str, revision: int, dest_dir: Path) -> Path:
    return _history_dir(profile_id, dest_dir) / f"{revision:06d}.json"


def get_profile(
    profile_id: str, dest_dir: Path | str = DEFAULT_ARCHIVE_DIR
) -> dict | None:
    path = _profile_path(profile_id, Path(dest_dir))
    if not path.exists():
        return None
    return _load_json(path)


def get_profile_revision(
    profile_id: str, revision: int, dest_dir: Path | str = DEFAULT_ARCHIVE_DIR
) -> dict | None:
    """Il profilo a una revisione data: quella attuale o una snapshot di storico."""
    dest_dir = Path(dest_dir)
    current = get_profile(profile_id, dest_dir)
    if current is not None and int(current.get("revision", 0)) == revision:
        return current
    path = _history_path(profile_id, revision, dest_dir)
    if not path.exists():
        return None
    return _load_json(path)


def profile_id_for_tag(ollama_tag: str) -> str:
    """Lo `id` che avrebbe il profilo di questo tag Ollama (stesso slug di
    `save_profile`/`migrate_local_models_json`): usato dal pannello (T-041)
    per capire se un modello installato e' gia' profilato."""
    return _slug(ollama_tag)


def history_revisions(
    profile_id: str, dest_dir: Path | str = DEFAULT_ARCHIVE_DIR
) -> list[int]:
    """Le revisioni disponibili per un profilo (requisito 1, "storico
    revisioni"): quelle salvate come snapshot piu' la revisione attuale.
    Ordinate crescenti; vuota se il profilo non esiste."""
    dest_dir = Path(dest_dir)
    out: set[int] = set()
    history_dir = _history_dir(profile_id, dest_dir)
    if history_dir.exists():
        for path in history_dir.glob("*.json"):
            try:
                out.add(int(path.stem))
            except ValueError:
                continue
    current = get_profile(profile_id, dest_dir)
    if current is not None:
        out.add(int(current.get("revision", 0)))
    return sorted(out)


def list_profiles(dest_dir: Path | str = DEFAULT_ARCHIVE_DIR) -> list[dict]:
    directory = Path(dest_dir)
    if not directory.exists():
        return []
    out = []
    for path in sorted(directory.glob("*.json")):
        if path.name.startswith("_"):
            continue
        out.append(_load_json(path))
    return out


def _audit(
    store: Any,
    action: str,
    outcome: str,
    profile_id: str,
    changes: list[dict],
    actor: str,
    agent: dict | None,
    why: str,
    event_type: str,
    extra_data: dict | None = None,
) -> None:
    """Registro firmato (riuso di `ledger.py`) + evento (riuso di `contracts/events.py`).

    Se `store` e' `None` (es. una prova senza `Store`), non scrive niente: chi
    chiama `save_profile`/`rollback_profile` senza `store` accetta di restare
    senza audit, mai un errore silenzioso su un percorso di prova.
    """
    if store is None:
        return
    detail = f"{profile_id}: {
        len(changes)} campo/i cambiati" if changes else profile_id
    if hasattr(store, "ledger"):
        store.ledger.write(
            action=action,
            outcome=outcome,
            actor=actor,
            agent=agent or {},
            detail=detail,
            why=why,
        )
    if hasattr(store, "contracts"):
        data = {"profileId": profile_id, "diff": changes, "author": actor}
        data.update(extra_data or {})
        event = EventEnvelope.new(
            event_type=event_type,
            source="ryzhukos://local_model_profile",
            subject=f"local-model-profile/{profile_id}",
            data=data,
            correlation_id=profile_id,
        )
        store.contracts.append_event(event)


def save_profile(
    data: dict,
    dest_dir: Path | str = DEFAULT_ARCHIVE_DIR,
    store: Any = None,
    actor: str = "operatore",
    agent: dict | None = None,
    why: str = "",
) -> dict:
    """Valida, calcola la differenza, salva e registra (requisiti 3, 5, 6).

    Ordine: validazione sullo schema -> differenza con la revisione attuale ->
    registro firmato -> snapshot della revisione sostituita -> scrittura ->
    evento. Una modifica che non passa la validazione non tocca l'archivio.
    """
    dest_dir = Path(dest_dir)
    if not data.get("id"):
        raise ProfileError("manca 'id'")
    filled = apply_profile_defaults(data)
    errors = validate_profile(filled)
    if errors:
        raise ProfileError("profilo non valido: " + "; ".join(errors))

    existing = get_profile(filled["id"], dest_dir)
    from .contracts.common import utc_now  # importazione tardiva: modulo leggero

    now = utc_now()
    next_revision = int(existing["revision"]) + 1 if existing else 1
    saved = {
        **filled,
        "revision": next_revision,
        "schema_version": "1.0",
        "created_at": existing["created_at"] if existing else now,
        "updated_at": now,
    }
    changes = diff_profiles(existing, saved)

    dest_dir.mkdir(parents=True, exist_ok=True)
    if existing is not None:
        history_dir = _history_dir(filled["id"], dest_dir)
        history_dir.mkdir(parents=True, exist_ok=True)
        _history_path(filled["id"], existing["revision"], dest_dir).write_text(
            json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    _profile_path(filled["id"], dest_dir).write_text(
        json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _audit(
        store,
        action="local_model_profile.saved",
        outcome="ok",
        profile_id=filled["id"],
        changes=changes,
        actor=actor,
        agent=agent,
        why=why,
        event_type="rz.event.local_model_profile_changed",
        extra_data={"revision": next_revision, "kind": "save"},
    )
    return saved


def rollback_profile(
    profile_id: str,
    dest_dir: Path | str = DEFAULT_ARCHIVE_DIR,
    to_revision: int | None = None,
    store: Any = None,
    actor: str = "operatore",
    agent: dict | None = None,
    why: str = "",
) -> dict:
    """Ritorno indietro con un clic: ripristina bit per bit una revisione precedente.

    Senza `to_revision`, torna alla revisione appena prima dell'attuale (la
    modifica piu' recente viene annullata). Non crea una nuova revisione: il
    file torna esattamente come quella snapshot, cosi' "applica e poi annulla"
    riporta l'oggetto identico a prima (requisito 5).
    """
    dest_dir = Path(dest_dir)
    current = get_profile(profile_id, dest_dir)
    if current is None:
        raise ProfileError(f"profilo sconosciuto: {profile_id}")
    target_revision = (
        to_revision if to_revision is not None else int(current["revision"]) - 1
    )
    if target_revision < 1:
        raise ProfileError("non c'e' una revisione precedente a cui tornare")
    restored = get_profile_revision(profile_id, target_revision, dest_dir)
    if restored is None:
        raise ProfileError(f"nessuna snapshot per la revisione {target_revision}")

    changes = diff_profiles(current, restored)
    _profile_path(profile_id, dest_dir).write_text(
        json.dumps(restored, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _audit(
        store,
        action="local_model_profile.rollback",
        outcome="ok",
        profile_id=profile_id,
        changes=changes,
        actor=actor,
        agent=agent,
        why=why or f"ritorno alla revisione {target_revision}",
        event_type="rz.event.local_model_profile_changed",
        extra_data={"revision": target_revision, "kind": "rollback"},
    )
    return restored


# --------------------------------------------------------- impostazioni server


def get_server_settings(path: Path | str = DEFAULT_SERVER_SETTINGS_PATH) -> dict:
    path = Path(path)
    if not path.exists():
        return apply_server_settings_defaults({"id": "default"})
    return _load_json(path)


def save_server_settings(
    data: dict,
    path: Path | str = DEFAULT_SERVER_SETTINGS_PATH,
    store: Any = None,
    actor: str = "operatore",
    agent: dict | None = None,
    why: str = "",
) -> dict:
    path = Path(path)
    filled = apply_server_settings_defaults({**data, "id": "default"})
    errors = validate_server_settings(filled)
    if errors:
        raise ProfileError("impostazioni server non valide: " + "; ".join(errors))
    existing = get_server_settings(path) if path.exists() else None
    from .contracts.common import utc_now

    now = utc_now()
    next_revision = int(existing["revision"]) + 1 if existing else 1
    saved = {
        **filled,
        "revision": next_revision,
        "schema_version": "1.0",
        "created_at": existing["created_at"] if existing else now,
        "updated_at": now,
    }
    changes = diff_profiles(existing, saved)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    _audit(
        store,
        action="ollama_server_settings.saved",
        outcome="ok",
        profile_id="default",
        changes=changes,
        actor=actor,
        agent=agent,
        why=why,
        event_type="rz.event.local_model_profile_changed",
        extra_data={"revision": next_revision, "kind": "server_settings"},
    )
    return saved


# ------------------------------------------------------------- migrazione


def migrate_local_models_json(
    source_path: Path | str = LEGACY_CAPABILITIES_PATH,
    dest_dir: Path | str = DEFAULT_ARCHIVE_DIR,
    store: Any = None,
) -> list[dict]:
    """Converte `data/local_models.json` (solo capacita') in profili iniziali.

    Idempotente (requisito 4): un modello gia' presente nell'archivio non
    viene ritoccato, cosi' rilanciare la migrazione piu' volte non produce
    revisioni in piu' ne' sovrascrive modifiche gia' fatte dal proprietario.
    I default dei parametri di generazione sono quelli di RFC-011 §3.3
    (`think` spento per i compiti veloci).
    """
    source = Path(source_path)
    if not source.exists():
        return []
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ProfileError(f"'{source}' illeggibile: {error}") from None

    created: list[dict] = []
    for model_tag, capabilities in (raw or {}).items():
        profile_id = _slug(str(model_tag))
        if get_profile(profile_id, dest_dir) is not None:
            continue  # gia' migrato: non si sovrascrive (idempotente)
        roles = ["general"]
        if "coding-light" in (capabilities or []):
            roles.append("code")
        data = {
            "id": profile_id,
            "ollama_tag": str(model_tag),
            "origin": "library",
            "enabled": True,
            "roles": {"assigned": roles, "capabilities": list(capabilities or [])},
            "generation": {"think": False},
        }
        created.append(
            save_profile(
                data,
                dest_dir=dest_dir,
                store=store,
                actor="migrazione",
                why=f"conversione automatica di {source}",
            )
        )
    return created


# ------------------------------------------------------------- precedenza


def _combine_ceiling(current: Any, incoming: Any) -> Any:
    if current is None:
        return incoming
    if incoming is None:
        return current
    try:
        return min(float(current), float(incoming))
    except (TypeError, ValueError):
        return current  # valore non numerico (non dovrebbe capitare qui)


def resolve_request_params(
    profile: dict,
    role_rules: dict | None = None,
    task_behavior: dict | None = None,
) -> dict:
    """Il set di parametri effettivo per la richiesta (requisito 6, requisito 7).

    Livelli, dal meno al piu' specifico: default del contratto -> profilo del
    modello -> regole del ruolo -> Behavior Profile del task. `role_rules` e
    `task_behavior` sono dizionari opzionali con lo stesso spazio di chiavi di
    `generation`/`limits` (li passa chi conosce il ruolo/il Behavior Profile
    attivi; il Model Router che li ricava resta fuori da T-040/T-042).

    Ritorna sempre `num_ctx` esplicito (requisito 7: mai assente), preso dal
    profilo o, in mancanza, dal default del contratto.

    Il "default del contratto" e' un ripiego, non un tetto: un profilo puo'
    dichiarare `num_ctx` (o qualunque altro campo) piu' grande del default
    del contratto — il default esiste solo per i campi che ne' il profilo,
    ne' le regole del ruolo, ne' il Behavior Profile del task definiscono
    (altrimenti un `num_ctx` piccolo per default troncherebbe in silenzio
    proprio il contesto lungo che il requisito 2 impone di non troncare). La
    restrizione "un livello piu' specifico non allarga il tetto" vale fra i
    tre livelli che sono davvero una scelta — profilo -> regole del ruolo ->
    Behavior Profile del task.
    """
    operative_levels: dict[str, dict] = {
        "profile": {
            **(profile.get("generation") or {}),
            **(profile.get("limits") or {}),
        },
        "role": dict(role_rules or {}),
        "task": dict(task_behavior or {}),
    }
    contract_level = {
        **contract_defaults()["generation"],
        **contract_defaults()["limits"],
    }
    origins: dict[str, str] = {}
    parameters: dict[str, Any] = {}
    all_fields = CEILING_FIELDS | OVERRIDE_FIELDS
    for field_name in all_fields:
        value: Any = None
        origin = ""
        for level in ("profile", "role", "task"):
            level_value = operative_levels[level].get(field_name)
            if level_value is None:
                continue
            if field_name in CEILING_FIELDS:
                combined = _combine_ceiling(value, level_value)
                if value is None or combined != value:
                    value, origin = combined, level
            else:  # override: l'ultimo livello che lo definisce vince, senza restrizione
                value, origin = level_value, level
        if value is None:
            fallback = contract_level.get(field_name)
            if fallback is not None:
                value, origin = fallback, "contract"
        if value is not None:
            parameters[field_name] = value
            origins[field_name] = origin
    if "num_ctx" not in parameters:
        parameters["num_ctx"] = contract_defaults()["generation"]["num_ctx"]
        origins["num_ctx"] = "contract"
    return {"parameters": parameters, "origins": origins}


def ollama_request_options(
    model_tag: str,
    dest_dir: Path | str = DEFAULT_ARCHIVE_DIR,
    role_rules: dict | None = None,
    task_behavior: dict | None = None,
) -> dict:
    """I parametri pronti per la richiesta a Ollama (requisito 7), risolti dal
    profilo del modello per tag Ollama. Se il modello non ha un profilo, usa
    solo i default del contratto: `num_ctx` resta comunque sempre esplicito.
    """
    profile = None
    for candidate in list_profiles(dest_dir):
        if candidate.get("ollama_tag") == model_tag:
            profile = candidate
            break
    resolved = resolve_request_params(profile or {}, role_rules, task_behavior)
    return resolved["parameters"]


# Divisione fra i campi che Ollama vuole dentro `options` (parametri di
# campionamento) e quelli che vuole a livello di richiesta (`/api/chat`).
# Unico punto che conosce questa divisione: `providers.py` la importa invece
# di ridefinirla (requisito 7, "nessun secondo punto di invio parametri").
OLLAMA_OPTIONS_FIELDS: frozenset[str] = frozenset(
    {
        "temperature",
        "top_p",
        "top_k",
        "min_p",
        "num_ctx",
        "num_predict",
        "repeat_penalty",
        "repeat_last_n",
        "seed",
        "stop",
    }
)
OLLAMA_TOP_LEVEL_FIELDS: frozenset[str] = frozenset({"keep_alive", "format", "think"})


def ollama_payload_fields(
    model_tag: str,
    dest_dir: Path | str = DEFAULT_ARCHIVE_DIR,
    role_rules: dict | None = None,
    task_behavior: dict | None = None,
) -> dict:
    """`{"options": {...}, <campi top-level>}` pronto da fondere nel payload
    Ollama. `options["num_ctx"]` c'e' sempre (requisito 7).
    """
    resolved = ollama_request_options(model_tag, dest_dir, role_rules, task_behavior)
    options = {k: v for k, v in resolved.items() if k in OLLAMA_OPTIONS_FIELDS}
    top_level = {k: v for k, v in resolved.items() if k in OLLAMA_TOP_LEVEL_FIELDS}
    if top_level.get("format") == "text":
        # "text" e' l'assenza di vincolo di formato nel nostro schema, ma
        # Ollama accetta solo "json" o uno schema: "text" non e' un valore
        # suo, quindi non lo mandiamo (nessun vincolo = nessun campo).
        top_level.pop("format")
    return {"options": options, **top_level}
