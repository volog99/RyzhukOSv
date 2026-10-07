"""Registro dei Behavior Profiles ed ereditarieta' (RFC-005, T-008).

Distinto da `behavior_profile.py` (T-011a), che carica **solo**
`owner_default.json` in sola lettura per il Local Setter. Qui vive il registro
dei 7 profili predefiniti piu' quelli del proprietario (`data/behavior/profiles/`),
la funzione unica di risoluzione dell'ereditarieta' (RFC §3, metodo §4.34.7) e
le funzioni pure che traducono un profilo risolto in un effetto concreto sul
Governor, sul router e sul prompt dell'Executor — senza reimplementare nessuno
dei tre (nessuna nuova policy: solo la lettura del profilo che li guida).

Livelli, dal meno al piu' specifico: `global` (il profilo del proprietario,
sempre presente) -> `assistant` -> `project` -> `task` -> `emergency`. Il
livello piu' specifico vince, ma non puo' superare il limite imposto da un
livello meno specifico (RFC §3): per i campi numerici vince il minimo, per le
politiche ordinate vince la piu' restrittiva, per i booleani "prudenti" vince
il `True` di qualunque livello lo imponga.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from . import behavior_profile as owner_profile

DEFAULT_PROFILES_DIR = Path("data/behavior/profiles")

PREDEFINED_PROFILE_IDS: tuple[str, ...] = (
    "conservative",
    "builder",
    "aggressive_reuse",
    "zero_budget",
    "premium_finish",
    "bug_hunter",
    "fast_prototype",
)

LEVELS: tuple[str, ...] = ("global", "assistant", "project", "task", "emergency")
_MOST_SPECIFIC_FIRST: tuple[str, ...] = (
    "emergency",
    "task",
    "project",
    "assistant",
    "global",
)

# Campi comportamentali risolti dall'ereditarieta' (esclude identita': profile_id,
# name, scope, version — quelli restano dell'oggetto scelto, non si mescolano).
RESOLVABLE_FIELDS: tuple[str, ...] = (
    "research_depth",
    "code_reuse_aggressiveness",
    "local_first",
    "paid_api_policy",
    "confirmation_mode",
    "risk_tolerance",
    "speed_vs_quality",
    "documentation_level",
    "testing_level",
    "search_sources",
    "sandbox_required",
    "reuse_requires_owner_confirmation",
    "max_sources_per_task",
    "max_estimated_cost",
    "stop_when_uncertain",
)

# Scale ordinate (dal valore piu' "leggero" al piu' "pesante" per quella scala,
# cosi' come le elenca `schemas/behavior-profile.schema.json`).
_ENUM_ORDER: dict[str, tuple[str, ...]] = {
    "research_depth": ("none", "light", "normal", "deep", "exhaustive"),
    "code_reuse_aggressiveness": ("none", "low", "normal", "high", "maximum"),
    "paid_api_policy": ("forbidden", "ask", "budget_limited", "allowed"),
    "confirmation_mode": ("always", "risky_only", "cost_threshold", "autonomous"),
    "risk_tolerance": ("low", "normal", "high"),
    "speed_vs_quality": ("speed", "balanced", "quality", "maximum_quality"),
    "documentation_level": ("minimal", "normal", "detailed", "contract_first"),
    "testing_level": ("smoke", "normal", "strict", "exhaustive"),
    "search_sources": ("local_only", "owner_provided", "allowlist", "web_general"),
}

# "min" = il valore piu' restrittivo e' l'indice piu' basso (un tetto: il task
# non puo' superarlo). "max" = il valore piu' restrittivo e' l'indice piu' alto
# (un pavimento: il task non puo' scendere sotto, es. meno test o meno
# documentazione di quanto il livello superiore imponga).
_ENUM_DIRECTION: dict[str, str] = {
    "research_depth": "min",
    "code_reuse_aggressiveness": "min",
    "paid_api_policy": "min",
    "confirmation_mode": "min",
    "risk_tolerance": "min",
    "speed_vs_quality": "max",
    "documentation_level": "max",
    "testing_level": "max",
    "search_sources": "min",
}

_NUM_MIN_FIELDS: frozenset[str] = frozenset(
    {"max_sources_per_task", "max_estimated_cost"}
)

# Booleani dove "prudente" e' sempre True: se un livello qualunque lo impone,
# nessun livello piu' specifico puo' spegnerlo.
_BOOL_RESTRICTIVE_TRUE: frozenset[str] = frozenset(
    {
        "local_first",
        "sandbox_required",
        "reuse_requires_owner_confirmation",
        "stop_when_uncertain",
    }
)


class ProfileRegistryError(RuntimeError):
    """Il registro profili manca, e' illeggibile o non rispetta lo schema."""


def _profile_path(profile_id: str, dest_dir: Path) -> Path:
    safe = re.sub(r"[^a-z0-9_]", "_", profile_id.strip().lower())
    return dest_dir / f"{safe}.json"


def list_profiles(dest_dir: Path | str = DEFAULT_PROFILES_DIR) -> list[dict]:
    """I profili del registro, in ordine alfabetico di id. Vuoto se non seminato."""
    directory = Path(dest_dir)
    if not directory.exists():
        return []
    profiles = []
    for path in sorted(directory.glob("*.json")):
        try:
            profiles.append(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError) as error:
            raise ProfileRegistryError(
                f"profilo illeggibile in {path}: {error}"
            ) from None
    return profiles


def get_profile(
    profile_id: str, dest_dir: Path | str = DEFAULT_PROFILES_DIR
) -> dict | None:
    path = _profile_path(profile_id, Path(dest_dir))
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as error:
        raise ProfileRegistryError(f"profilo illeggibile in {path}: {error}") from None


def seed_predefined_profiles(
    source_path: Path | str, dest_dir: Path | str = DEFAULT_PROFILES_DIR
) -> list[dict]:
    """Copia i profili predefiniti dalla fonte (`profiles.json` del sito) al registro.

    Non tocca un file gia' presente: un profilo che il proprietario ha gia'
    modificato non viene sovrascritto da una nuova copia della fonte (stesso
    principio di `behavior_profile.load_owner_profile`: nessun default
    silenziosamente riscritto sopra una decisione presa).
    """
    source = Path(source_path)
    if not source.exists():
        raise ProfileRegistryError(
            f"fonte dei profili predefiniti non trovata: {source}"
        )
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as error:
        raise ProfileRegistryError(f"fonte dei profili illeggibile: {error}") from None
    if not isinstance(raw, list):
        raise ProfileRegistryError("la fonte dei profili deve essere un elenco JSON")

    directory = Path(dest_dir)
    directory.mkdir(parents=True, exist_ok=True)
    written: list[dict] = []
    for entry in raw:
        errors = owner_profile.validate_profile(entry)
        if errors:
            raise ProfileRegistryError(f"profilo {
                    entry.get(
                        'profile_id',
                        '?')} non valido: " + "; ".join(errors))
        path = _profile_path(entry["profile_id"], directory)
        if not path.exists():
            path.write_text(
                json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        written.append(json.loads(path.read_text(encoding="utf-8")))
    return written


DEFAULT_SOURCE_PATH = (
    Path(__file__).resolve().parent.parent
    / "schemas"
    / "behavior-profiles.default.json"
)


def seed_if_empty(
    source_path: Path | str = DEFAULT_SOURCE_PATH,
    dest_dir: Path | str = DEFAULT_PROFILES_DIR,
) -> list[dict]:
    """Semina i 7 profili predefiniti all'avvio, se il registro e' ancora vuoto.

    Nessuna invocazione manuale (T-008b, punto 2): un registro vuoto (prima
    installazione, o volume dati appena creato) non deve lasciare il
    proprietario senza profili predefiniti finche' qualcuno non se ne
    ricorda. Un registro gia' popolato — anche solo in parte, anche solo con
    un profilo del proprietario — non viene toccato: seminare non e' mai un
    sovrascrivere.
    """
    directory = Path(dest_dir)
    if directory.exists() and any(directory.glob("*.json")):
        return []
    return seed_predefined_profiles(source_path, directory)


def _semver_tuple(version: str) -> tuple[int, int, int]:
    parts = (version or "0.0.0").split(".")
    values = [
        int(part) if part.isdigit() else 0 for part in (parts + ["0", "0", "0"])[:3]
    ]
    return values[0], values[1], values[2]


def _bump_patch(version: str) -> str:
    major, minor, patch = _semver_tuple(version)
    return f"{major}.{minor}.{patch + 1}"


def save_profile(data: dict, dest_dir: Path | str = DEFAULT_PROFILES_DIR) -> dict:
    """Valida e salva un profilo (creazione o modifica), con SemVer sempre in avanti.

    Se il profilo esiste gia' e la versione proposta non e' piu' avanti di
    quella salvata, la versione viene incrementata da sola (patch): un
    profilo aggiornato non puo' restare, per distrazione, alla versione di
    prima (regola 1 del contratto: "ciascuno versionato SemVer").
    """
    errors = owner_profile.validate_profile(data)
    if errors:
        raise ProfileRegistryError("profilo non valido: " + "; ".join(errors))
    directory = Path(dest_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = _profile_path(data["profile_id"], directory)
    existing = get_profile(data["profile_id"], directory)
    version = str(data.get("version") or "1.0.0")
    if existing is not None:
        existing_version = str(existing.get("version") or "1.0.0")
        if _semver_tuple(version) <= _semver_tuple(existing_version):
            version = _bump_patch(existing_version)
    saved = {**data, "version": version}
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    return saved


@dataclass(frozen=True)
class Resolved:
    """Il profilo effettivo per un contesto: valori piu' l'origine di ognuno."""

    parameters: dict[str, object] = field(default_factory=dict)
    origins: dict[str, str] = field(default_factory=dict)
    levels_used: tuple[str, ...] = ()

    def get(self, field_name: str) -> object:
        return self.parameters[field_name]


def _combine(field_name: str, current: object, incoming: object) -> object:
    """Il valore piu' restrittivo fra i due, secondo la regola del campo.

    Un campo senza regola nota (identita', o dimensione non normata dalla
    RFC) resta al valore piu' specifico gia' scelto: non si inventa una
    restrizione dove la RFC non ne definisce una.
    """
    if field_name in _NUM_MIN_FIELDS:
        return min(float(current), float(incoming))  # type: ignore[arg-type]
    if field_name in _BOOL_RESTRICTIVE_TRUE:
        return bool(current) or bool(incoming)
    order = _ENUM_ORDER.get(field_name)
    if order and current in order and incoming in order:
        direction = _ENUM_DIRECTION[field_name]
        idx_current, idx_incoming = order.index(current), order.index(incoming)
        if direction == "min":
            return order[min(idx_current, idx_incoming)]
        return order[max(idx_current, idx_incoming)]
    return current


def resolve_profile(context: Mapping[str, Mapping[str, object] | None]) -> Resolved:
    """Il profilo risolto per un contesto (RFC §3, metodo §4.34.7).

    `context` associa un sottoinsieme di `LEVELS` al profilo (dizionario, gia'
    caricato dal chiamante) attivo a quel livello; `global` e' obbligatorio.
    Il livello piu' specifico che definisce un campo lo propone; ogni livello
    meno specifico che lo definisce anche lui puo' solo restringerlo, mai
    allargarlo — e in quel caso l'origine riportata diventa la sua.
    """
    global_profile = context.get("global")
    if not global_profile:
        raise ProfileRegistryError(
            "manca il profilo globale: nessun livello puo' risolversi senza un default"
        )

    parameters: dict[str, object] = {}
    origins: dict[str, str] = {}
    levels_used: list[str] = []
    for field_name in RESOLVABLE_FIELDS:
        candidate: object | None = None
        origin = ""
        for level in _MOST_SPECIFIC_FIRST:
            profile = context.get(level)
            if not profile or field_name not in profile:
                continue
            value = profile[field_name]
            if candidate is None:
                candidate, origin = value, level
                continue
            combined = _combine(field_name, candidate, value)
            if combined != candidate:
                candidate, origin = combined, level
        if candidate is None:
            raise ProfileRegistryError(
                f"il profilo globale non definisce '{field_name}': "
                "un default incompleto non puo' fare da base"
            )
        parameters[field_name] = candidate
        origins[field_name] = origin
        if origin not in levels_used:
            levels_used.append(origin)
    return Resolved(
        parameters=parameters, origins=origins, levels_used=tuple(levels_used)
    )


def active_profile_label(context: Mapping[str, Mapping[str, object] | None]) -> str:
    """Un'etichetta compatta per l'audit: livello:profile_id del piu' specifico presente."""
    for level in _MOST_SPECIFIC_FIRST:
        profile = context.get(level)
        if profile and profile.get("profile_id"):
            return f"{level}:{profile['profile_id']}"
    return "global:sconosciuto"


# ---------------------------------------------------------------- effetti


def prompt_instructions(resolved: Resolved) -> str:
    """Istruzioni in piu' per il prompt dell'Executor (requisito 3: testing/documentazione)."""
    lines: list[str] = []
    testing = resolved.get("testing_level")
    if testing == "exhaustive":
        lines.append(
            "Test esaustivi: copri anche i casi limite e le regressioni indirette."
        )
    elif testing == "strict":
        lines.append(
            "Test severi: ogni criterio di accettazione ha almeno un test che lo dimostra."
        )
    elif testing == "smoke":
        lines.append(
            "Bastano test di fumo: verifica solo che il percorso principale non si rompa."
        )
    documentation = resolved.get("documentation_level")
    if documentation == "contract_first":
        lines.append(
            "Documenta prima il contratto (schema/interfaccia), poi implementa."
        )
    elif documentation == "detailed":
        lines.append("Documentazione dettagliata: spiega anche le scelte scartate.")
    elif documentation == "minimal":
        lines.append("Documentazione minima: solo cio' che serve per capire cosa fa.")
    if resolved.get("sandbox_required"):
        lines.append(
            "Ogni esperimento resta in sandbox finche' il proprietario non conferma."
        )
    if not lines:
        return ""
    return "Regole del profilo comportamento attivo:\n- " + "\n- ".join(lines)


def cost_mode_for(resolved: Resolved) -> str:
    """L'ordine del router (RFC §3, `local_first` -> `model_routing.CostMode`).

    Ritorna il valore stringa di `model_routing.CostMode` invece dell'enum per
    non legare questo modulo, di dominio piu' generale, all'import del router
    quando non serve.
    """
    return "budget_protetto" if resolved.get("local_first") else "premium"


def tool_search_limits(resolved: Resolved) -> dict:
    """I limiti per gli strumenti di ricerca (requisito 3)."""
    return {
        # type: ignore[call-overload]
        "maxSources": int(resolved.get("max_sources_per_task")),
        "sources": resolved.get("search_sources"),
        "depth": resolved.get("research_depth"),
    }


def sandbox_required_effective(resolved: Resolved) -> bool:
    return bool(resolved.get("sandbox_required"))


def check_governor_override(
    resolved: Resolved, is_paid: bool, estimated_cost: float
) -> tuple[str, str]:
    """Il vincolo del profilo comportamento, se piu' stretto di quanto deciderebbe il Governor.

    Ritorna `("", "")` quando il profilo non aggiunge nulla oltre a quello che
    `cost_governor.estimate()` gia' calcola da solo: il Governor resta l'unico
    che sa il prezzo vero. Qui si applicano solo `paid_api_policy`,
    `max_estimated_cost` e `confirmation_mode` (requisito 3).
    """
    if not is_paid:
        return "", ""
    policy = resolved.get("paid_api_policy")
    if policy == "forbidden":
        return "deny", "profilo comportamento: paid_api_policy=forbidden"
    if policy == "budget_limited":
        # type: ignore[arg-type]
        cap = float(resolved.get("max_estimated_cost"))
        if estimated_cost > cap:
            return "deny", (
                f"profilo comportamento: stima {estimated_cost:.4f}$ oltre "
                f"max_estimated_cost ({cap:.4f}$)"
            )
    if policy == "ask":
        return "ask", "profilo comportamento: paid_api_policy=ask"
    if resolved.get("confirmation_mode") == "always":
        return "ask", "profilo comportamento: confirmation_mode=always"
    return "", ""
