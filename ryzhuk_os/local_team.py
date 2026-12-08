"""Squadra di modelli locali e budget VRAM (T-042, RFC-011 §3.3-§3.5, ADR-096).

Non duplica niente di gia' esistente:
    profili                `local_model_profile.py` (T-040): archivio, validazione,
                            precedenza; qui solo i valori iniziali per ruolo.
    router                 `model_routing.route()` (T-018a): usato tale e quale
                            per il ripiego a pagamento quando nessun modello
                            locale copre il ruolo. Nessun secondo router.
    HTTP Ollama             `httpx`, stesso client gia' usato da `providers.py`
                            e `embeddings.py`; qui solo `/api/ps` (chi e'
                            caricato) e lo scarico (`keep_alive: 0`).
    embedding               `embeddings.py` (`set_embedder`/`ollama_embedder`):
                            qui solo la scelta di QUALE modello agganciare.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any

import httpx

from . import embeddings, local_model_profile, model_routing
from .contracts.common import ContractValidationError
from .model_gateway import CatalogEntry

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
_PREVIEW_MAX_BYTES = 256 * 1024
_PREVIEW_TIMEOUT = 1.5


def _preview_inventory() -> list[dict]:
    """Read only a bounded, uncompressed listing from the loopback daemon."""
    deadline = monotonic() + _PREVIEW_TIMEOUT
    with httpx.stream(
        "GET",
        DEFAULT_BASE_URL + "/api/tags",
        timeout=_PREVIEW_TIMEOUT,
        follow_redirects=False,
        trust_env=False,
        headers={"Accept-Encoding": "identity"},
    ) as response:
        response.raise_for_status()
        encoding = response.headers.get("content-encoding", "").lower().strip()
        if encoding not in {"", "identity"}:
            raise ValueError("Invalid local inventory")
        length = response.headers.get("content-length")
        if length is not None and not 0 <= int(length) <= _PREVIEW_MAX_BYTES:
            raise ValueError("Invalid local inventory")
        body = bytearray()
        for block in response.iter_raw():
            if len(body) + len(block) > _PREVIEW_MAX_BYTES or monotonic() > deadline:
                raise ValueError("Invalid local inventory")
            body.extend(block)
    payload = json.loads(body)
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        raise ValueError("Invalid local inventory")
    return payload["models"]


@dataclass(frozen=True)
class LocalPreviewCatalog:
    status: str
    entries: tuple[CatalogEntry, ...] = ()


def preview_catalog(
    dest_dir: Path | str | None = None,
) -> LocalPreviewCatalog:
    """Inventory only: uses a fixed loopback URL and never sends an incarico."""
    try:
        archive = dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
        profiles = local_model_profile.list_profiles(archive)
        eligible = {
            p["ollama_tag"]: p
            for p in profiles
            if isinstance(p, dict)
            and isinstance(p.get("ollama_tag"), str)
            and p.get("enabled", True)
            and (p.get("quality") or {}).get("status") != "disabled"
        }
    except (OSError, AttributeError, RecursionError, ValueError):
        return LocalPreviewCatalog("profiles_unreadable")
    if not eligible:
        return LocalPreviewCatalog("not_configured")
    try:
        installed = _preview_inventory()
    except (OSError, httpx.HTTPError):
        return LocalPreviewCatalog("unavailable")
    except (RecursionError, ValueError):
        return LocalPreviewCatalog("invalid")

    capability_by_role = {
        "general": {"balanced-general", "economy-fast"},
        "code": {"coding-strong"},
        "review": {"independent-review"},
        "router": {"economy-fast"},
    }
    entries = []
    for row in installed[:64]:
        if not isinstance(row, dict):
            continue
        tag = row.get("name")
        if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,160}", tag):
            continue
        if (
            tag.lower().endswith(("-cloud", ":cloud"))
            or row.get("remote_model")
            or row.get("remote_host")
        ):
            continue
        if tag not in eligible or type(row.get("size")) is not int or row["size"] <= 0:
            continue
        profile = eligible[tag]
        roles = profile.get("roles")
        assigned = roles.get("assigned", ()) if isinstance(roles, dict) else ()
        aliases = (
            {
                alias
                for role in assigned
                if isinstance(role, str)
                for alias in capability_by_role.get(role, ())
            }
            if isinstance(assigned, (list, tuple))
            else set()
        )
        if not aliases:
            continue
        try:
            window = int(
                local_model_profile.resolve_request_params(profile)["parameters"]["num_ctx"]
            )
            entries.append(
                CatalogEntry(
                    "Ollama",
                    tag,
                    "ollama/" + tag,
                    tuple(sorted(aliases)),
                    window,
                    "free",
                    free=True,
                )
            )
        except (ContractValidationError, TypeError, ValueError, OverflowError):
            continue
    return LocalPreviewCatalog("listed" if entries else "no_eligible_model", tuple(entries))


# RFC-011 §3.3 (fonti verificate il 2026-09-28, ADR-096): squadra iniziale per
# i modelli gia' installati sul PC del proprietario. `roles` = {ruolo: priorita'},
# priorita' piu' alta = preferito prima (RFC-011 §3.5); l'ordine qui e' quello
# "in ordine di prova" della tabella §3.3. `keep_alive` per ruolo (§3.4: embedding
# e smistatore lunghi, il resto breve). I candidati restano "candidate"
# (default dello schema) finche' T-043 non decide chi diventa "stable".
INITIAL_TEAM: tuple[dict[str, Any], ...] = (
    {
        "ollama_tag": "qwen3.5:9b",
        "roles": {"general": 3, "code": 3, "vision": 2},
        "vram_max_gb": 6.6,
        "keep_alive": "5m",
    },
    {
        "ollama_tag": "gemma4:12b",
        "roles": {"general": 2, "code": 2, "vision": 1},
        "vram_max_gb": 7.6,
        "keep_alive": "5m",
    },
    {
        "ollama_tag": "qwen2.5-coder:7b",
        "roles": {"code": 1},
        "vram_max_gb": 4.7,
        "keep_alive": "5m",
    },
    {
        "ollama_tag": "qwen3-embedding:0.6b",
        "roles": {"embedding": 1},
        "vram_max_gb": 0.64,
        "keep_alive": "30m",
    },
    {
        "ollama_tag": "qwen3.5:2b",
        "roles": {"router": 1, "local_setter": 1},
        "vram_max_gb": 2.7,
        "keep_alive": "30m",
        "think": False,
    },
)


# ------------------------------------------------- requisito 1: profili iniziali


def sync_initial_team_profiles(
    dest_dir: Path | str = local_model_profile.DEFAULT_ARCHIVE_DIR,
    store: Any = None,
    team: tuple[dict[str, Any], ...] = INITIAL_TEAM,
    installed_tags: set[str] | None = None,
) -> list[dict]:
    """Crea i profili iniziali per ruolo (requisito 1), uno per modello installato.

    Idempotente come `migrate_local_models_json` (T-040): un profilo gia'
    presente (creato qui, dalla migrazione di T-040, o modificato a mano dal
    pannello) non viene mai toccato, cosi' rilanciare la sincronizzazione ad
    ogni avvio non perde modifiche del proprietario ne' crea revisioni in piu'.
    `installed_tags`, se dato, limita la creazione ai soli tag davvero presenti
    in Ollama (altrimenti si crea per l'intera squadra dichiarata in RFC-011).
    """
    dest_dir = Path(dest_dir)
    created: list[dict] = []
    for entry in team:
        tag = entry["ollama_tag"]
        if installed_tags is not None and tag not in installed_tags:
            continue
        profile_id = local_model_profile.profile_id_for_tag(tag)
        if local_model_profile.get_profile(profile_id, dest_dir) is not None:
            continue  # idempotente: non si sovrascrive un profilo esistente
        roles = entry["roles"]
        data = {
            "id": profile_id,
            "ollama_tag": tag,
            "origin": "library",
            "enabled": True,
            "roles": {"assigned": sorted(roles), "priority": dict(roles)},
            "generation": {"think": bool(entry.get("think", False))},
            "limits": {
                "vram_max_gb": float(entry["vram_max_gb"]),
                "keep_alive": str(entry.get("keep_alive", "5m")),
            },
        }
        created.append(
            local_model_profile.save_profile(
                data,
                dest_dir=dest_dir,
                store=store,
                actor="local_team",
                why="profilo iniziale per ruolo (T-042, RFC-011 §3.3)",
            )
        )
    return created


# ------------------------------------------------- requisito 2: scelta per ruolo

# Alias del catalogo (T-018a/T-011a) usati come catena di ripiego quando nessun
# modello locale copre il ruolo: stesso Model Router, nessuno nuovo. Per
# 'embedding' non c'e' alias a pagamento (requisito 4: il ripiego e' sempre il
# vettore deterministico di embeddings.py, mai un modello a pagamento).
ROLE_FALLBACK_ALIAS: dict[str, str] = {
    "general": "balanced-general",
    "code": "coding-strong",
    "vision": "vision-design",
    "router": "economy-fast",
    "archivist": "research-grounded",
    # 'local_setter' non ha un ripiego a pagamento apposta: RFC-009 §9.4/
    # model_routing.py, purpose 'final_setting' - il proprietario decide il
    # comportamento finale, nessun modello a pagamento puo' farlo al suo posto.
}


@dataclass(frozen=True)
class RoleChoice:
    role: str
    ollama_tag: str | None
    profile_id: str | None
    source: str  # "local_profile" | "fallback_chain" | "router" | "none"
    reason: str
    # Campo additivo (T-019d, E-06): "ollama" per "local_profile"/"fallback_chain"
    # (ollama_tag e' sempre un tag installato in quei due casi); il provider
    # vero per "router" (il ripiego puo' finire su un provider a pagamento).
    provider: str = "ollama"


def _eligible(role: str, dest_dir: Path) -> list[dict]:
    out = [
        profile
        for profile in local_model_profile.list_profiles(dest_dir)
        if profile.get("enabled", True)
        and (profile.get("quality") or {}).get("status") != "disabled"
        and role in ((profile.get("roles") or {}).get("assigned") or [])
    ]
    out.sort(
        key=lambda p: (p.get("roles") or {}).get("priority", {}).get(role, 0),
        reverse=True,
    )
    return out


def choose_for_role(
    role: str,
    dest_dir: Path | str = local_model_profile.DEFAULT_ARCHIVE_DIR,
    gateway: Any = None,
    ready: tuple[str, ...] | None = None,
) -> RoleChoice:
    """Il modello per un ruolo (requisito 2, RFC-011 §3.5).

    Ordine: prima il ruolo del compito -> i profili locali che lo dichiarano
    in `roles.assigned`, priorita' piu' alta prima ("regole compatibili" =
    abilitato e non disattivato dalla qualita', T-043/T-044 aggiungeranno
    altre regole sulla stessa struttura) -> la catena di ripiego di un
    profilo (`rules.fallback_chain`) che nomina questo ruolo -> il Model
    Router esistente (T-018a, nessun secondo router) su un alias del
    catalogo, se il ruolo ne ha uno.
    """
    dest_dir = Path(dest_dir)
    candidates = _eligible(role, dest_dir)
    if candidates:
        chosen = candidates[0]
        return RoleChoice(
            role,
            chosen.get("ollama_tag"),
            chosen.get("id"),
            "local_profile",
            f"ruolo '{role}': profilo locale di priorita' piu' alta ({chosen.get('id')})",
        )
    for profile in local_model_profile.list_profiles(dest_dir):
        if not profile.get("enabled", True):
            continue
        chain = (profile.get("rules") or {}).get("fallback_chain") or []
        if role in chain:
            return RoleChoice(
                role,
                profile.get("ollama_tag"),
                profile.get("id"),
                "fallback_chain",
                f"ruolo '{role}': catena di ripiego del profilo {profile.get('id')}",
            )
    alias = ROLE_FALLBACK_ALIAS.get(role)
    if alias is None:
        return RoleChoice(role, None, None, "none", f"nessun modello locale per il ruolo '{role}'")
    try:
        decision = model_routing.route(
            model_routing.RouteRequest(alias=alias, role=role),
            gateway=gateway,
            ready=ready,
        )
    except ContractValidationError as error:
        return RoleChoice(role, None, None, "none", f"router (T-018a): {error}")
    return RoleChoice(
        role,
        decision.chosen_id,
        None,
        "router",
        decision.reason,
        provider=decision.provider,
    )


# ------------------------------------------- T-019d: mappa ruoli di missione

MISSION_ROLE_MAP_SETTING = "mappa_ruoli_missione"

# Ruolo di missione (Assistant, RFC-008: "executor"/"reviewer"/"planner") ->
# ruolo della squadra locale (requisito 2/3, E-14 "regole come dati"): non
# costanti nel codice per chi la usa - `mission_role_map` legge prima la
# manopola del proprietario, questo e' solo il default.
DEFAULT_MISSION_ROLE_MAP: dict[str, str] = {
    "executor": "code",
    "reviewer": "general",
    "planner": "general",
}


def mission_role_map(store: Any = None) -> dict[str, str]:
    """La mappa ruolo di missione -> ruolo della squadra locale (T-019d
    requisito 3, E-14).

    `store.setting(MISSION_ROLE_MAP_SETTING)` sovrascrive per intero la mappa
    se presente e valida (stessa forma di `ROLE_FALLBACK_ALIAS`: dizionario
    {ruolo di missione: ruolo squadra}), modificabile dal pannello «Modelli
    locali» o dalle impostazioni (`POST /api/settings`) - nessuna seconda via.
    Un valore malformato (non un dizionario, chiavi/valori non stringa, tutto
    vuoto) torna silenziosamente al default: una manopola scritta male non
    deve rompere l'istradamento, solo non avere effetto."""
    if store is not None:
        stored = store.setting(MISSION_ROLE_MAP_SETTING)
        if isinstance(stored, dict) and stored:
            cleaned = {
                str(key): str(value)
                for key, value in stored.items()
                if isinstance(key, str) and isinstance(value, str) and value.strip()
            }
            if cleaned:
                return cleaned
    return dict(DEFAULT_MISSION_ROLE_MAP)


def choose_for_mission_role(
    mission_role: str,
    store: Any = None,
    dest_dir: Path | str | None = None,
    gateway: Any = None,
    ready: tuple[str, ...] | None = None,
) -> RoleChoice | None:
    """Un ruolo di missione tradotto nel ruolo della squadra locale e scelto
    con `choose_for_role` (T-019d requisito 2) - nessuna seconda logica di
    scelta, cosi' modalita' costi ed escalation restano quelle gia' applicate
    da `choose_for_role`/`model_routing.route` e, a valle, dal Cost Governor
    su ogni chiamata a pagamento. `None` se il ruolo di missione non e'
    registrato in `mission_role_map` (nessuna euristica implicita).

    `dest_dir` non e' vincolato come default del parametro (valutato una sola
    volta alla definizione, quindi cieco a un cambio successivo di
    `local_model_profile.DEFAULT_ARCHIVE_DIR`, per esempio nei test): con
    `None` (il caso comune, chiamanti come `assistant_adapter.py`) si legge
    l'archivio predefinito ORA, dentro la funzione."""
    team_role = mission_role_map(store).get(mission_role)
    if not team_role:
        return None
    resolved_dir = dest_dir if dest_dir is not None else local_model_profile.DEFAULT_ARCHIVE_DIR
    return choose_for_role(team_role, dest_dir=resolved_dir, gateway=gateway, ready=ready)


# ------------------------------------------------- requisito 3: budget VRAM


def _ollama_ps(base_url: str = DEFAULT_BASE_URL) -> list[dict]:
    """I modelli caricati ora in Ollama (`/api/ps`). Vuota se Ollama e' spento:
    non e' un errore, e' un fatto (stesso principio di `providers.installed_models_detailed`).
    """
    try:
        response = httpx.get(base_url.rstrip("/") + "/api/ps", timeout=3)
        response.raise_for_status()
        return list(response.json().get("models") or [])
    except Exception:  # noqa: BLE001 - Ollama spento e' una risposta valida
        return []


def _unload_now(model_name: str, base_url: str = DEFAULT_BASE_URL) -> None:
    """Scarica un modello subito (`keep_alive: 0`, RFC-011 §3.4), invece di
    lasciarlo scivolare in silenzio sulla CPU quando arriva un modello nuovo."""
    try:
        httpx.post(
            base_url.rstrip("/") + "/api/generate",
            json={"model": model_name, "keep_alive": 0},
            timeout=5,
        )
    except Exception:  # noqa: BLE001 - Ollama spento: niente da scaricare
        pass


# RAM di sistema limitata (§3.4): mai piu' di questo su CPU
CPU_SPILL_LIMIT_GB = 2.0


@dataclass(frozen=True)
class VramDecision:
    allowed: bool
    unloaded: tuple[str, ...]
    reason: str


def vram_budget_gb(server_settings: dict | None = None) -> float:
    """Tetto VRAM del router: `vram_total_gb` meno `vram_margin_gb` (ADR-096, §3.4)."""
    settings = server_settings or local_model_profile.get_server_settings()
    return float(settings.get("vram_total_gb", 8)) - float(settings.get("vram_margin_gb", 0.5))


def ensure_vram_budget(
    model_vram_gb: float,
    base_url: str = DEFAULT_BASE_URL,
    server_settings: dict | None = None,
    loaded: list[dict] | None = None,
    store: Any = None,
    actor: str = "local_team",
) -> VramDecision:
    """Controlla la VRAM libera prima di caricare un modello (requisito 3).

    Se non basta, scarica il meno recente (LRU approssimata su `expires_at`
    di `/api/ps`: chi scade prima e' stato usato meno di recente) via API
    Ollama invece di finire sulla CPU in silenzio, e registra il perche' nel
    registro firmato esistente (riuso di `store.ledger`, nessun nuovo file).
    Mai piu' di `CPU_SPILL_LIMIT_GB` di scarico parziale su CPU: oltre quel
    punto rifiuta il caricamento invece di rallentare tutto il PC.
    """
    budget = vram_budget_gb(server_settings)
    models = _ollama_ps(base_url) if loaded is None else list(loaded)
    used = sum(float(model.get("size_vram") or 0) / (1024**3) for model in models)
    if used + model_vram_gb <= budget:
        return VramDecision(True, (), "budget VRAM sufficiente, nessuno scarico necessario")

    ordered = sorted(models, key=lambda model: str(model.get("expires_at") or ""))
    unloaded: list[str] = []
    for model in ordered:
        if used + model_vram_gb <= budget:
            break
        name = str(model.get("name") or model.get("model") or "").strip()
        if not name:
            continue
        _unload_now(name, base_url)
        unloaded.append(name)
        used -= float(model.get("size_vram") or 0) / (1024**3)
        if store is not None and hasattr(store, "ledger"):
            store.ledger.write(
                action="local_team.vram_unload",
                outcome="ok",
                actor=actor,
                agent={},
                detail=name,
                why="budget VRAM insufficiente per il nuovo modello (RFC-011 §3.4)",
            )

    overflow = max(0.0, used + model_vram_gb - budget)
    if overflow > CPU_SPILL_LIMIT_GB:
        return VramDecision(
            False,
            tuple(unloaded),
            f"budget VRAM insufficiente anche dopo lo scarico: "
            f"{overflow:.2f} GB oltre i {CPU_SPILL_LIMIT_GB:g} GB di scarico "
            "parziale su CPU consentiti (RFC-011 §3.4)",
        )
    reason = (
        "nessuno scarico necessario"
        if not unloaded
        else "scaricati per far posto: " + ", ".join(unloaded)
    )
    if overflow > 0:
        reason += f" (scarico parziale su CPU: {overflow:.2f} GB, entro il limite)"
    return VramDecision(True, tuple(unloaded), reason)


# ------------------------------------------------- requisito 4: embedding vero


def configure_embedder(
    store: Any,
    dest_dir: Path | str = local_model_profile.DEFAULT_ARCHIVE_DIR,
    base_url: str = DEFAULT_BASE_URL,
) -> dict:
    """Aggancia l'embedding vero per la ricerca nella memoria (requisito 4).

    Se il proprietario ha scelto a mano un servizio (`embedding_provider` non
    vuoto, gia' letto da `embeddings.configure`), quella scelta resta:
    qui si agisce solo quando non c'e' nessuna scelta esplicita, usando il
    profilo locale con ruolo 'embedding' di priorita' piu' alta (di norma
    `qwen3-embedding:0.6b`) via Ollama `/api/embed` (`embeddings.ollama_embedder`).
    Il ripiego sul vettore deterministico se Ollama non risponde resta quello
    gia' in `embeddings.embed` (mai silenzioso: vedi `embeddings.status()`).
    """
    manual = str(store.setting("embedding_provider") or "").strip() if store is not None else ""
    if manual:
        return {"source": "manual", "provider": manual}
    choice = choose_for_role("embedding", dest_dir=dest_dir)
    if choice.source != "local_profile" or not choice.ollama_tag:
        embeddings.set_embedder(None)
        return {"source": "none", "reason": choice.reason}
    embeddings.set_embedder(
        embeddings.ollama_embedder(base_url=base_url, model=choice.ollama_tag),
        provider="ollama",
    )
    return {"source": "local_profile", "provider": "ollama", "model": choice.ollama_tag}


def install_vram_guard(store: Any = None, base_url: str = DEFAULT_BASE_URL) -> None:
    """Collega `ensure_vram_budget` al punto unico di invio a Ollama
    (`providers.BEFORE_OLLAMA_CALL`, T-042 requisito 3): prima di ogni chiamata
    si controlla la VRAM del modello richiesto. Un modello gia' caricato non si
    ricontrolla; un profilo senza `limits.vram_max_gb` non ha una misura su cui
    decidere e passa (lo dice il registro solo quando serve scaricare); se il
    budget non basta nemmeno scaricando, la chiamata fallisce con un errore
    esplicito invece di finire sulla CPU in silenzio."""
    from . import providers

    def guard(model_tag: str) -> None:
        if not model_tag:
            return
        try:
            loaded = _ollama_ps(base_url)
        except Exception:  # noqa: BLE001 - Ollama spento: lo dira' la chiamata stessa
            return
        if any((m.get("name") or m.get("model")) == model_tag for m in loaded):
            return
        profile = local_model_profile.get_profile(
            local_model_profile.profile_id_for_tag(model_tag),
            local_model_profile.DEFAULT_ARCHIVE_DIR,
        )
        vram = ((profile or {}).get("limits") or {}).get("vram_max_gb")
        if not vram:
            return
        try:
            settings = local_model_profile.get_server_settings()
        except Exception:  # noqa: BLE001 - impostazioni illeggibili: default del contratto
            settings = None
        decision = ensure_vram_budget(
            float(vram),
            base_url=base_url,
            server_settings=settings,
            loaded=loaded,
            store=store,
        )
        if not decision.allowed:
            raise providers.ProviderError(f"VRAM insufficiente per {model_tag}: {decision.reason}")

    providers.BEFORE_OLLAMA_CALL = guard
