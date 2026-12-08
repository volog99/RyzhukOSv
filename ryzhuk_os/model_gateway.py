"""Il Model Gateway: provider multipli con chiavi opzionali e nomi sempre visibili.

La regola di trasparenza della sezione 9.1 impone che ogni esecuzione mostri
provider, nome commerciale, model ID, snapshot, ruolo, costo stimato e consuntivo,
motivo della scelta e fallback effettuati. Il gateway costruisce e conserva questi
dati; non chiama la rete e non legge chiavi se non per verificarne la presenza.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from ryzhuk_os.contracts.common import ContractValidationError, require_text
from ryzhuk_os.contracts.models import ModelDescriptor, ModelLifecycle
from ryzhuk_os.resilience import CircuitRegistry


class ProviderKind(str, Enum):
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"
    OPENROUTER = "openrouter"
    LOCAL = "local"


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    kind: ProviderKind
    key_env: str
    endpoint: str
    requires_key: bool = True

    def __post_init__(self):
        require_text("name", self.name)
        require_text("endpoint", self.endpoint)
        if self.requires_key and not self.key_env.strip():
            raise ContractValidationError(
                "a provider with a key needs an environment variable"
            )


PROVIDERS = (
    ProviderSpec(
        name="OpenAI",
        kind=ProviderKind.OPENAI,
        key_env="OPENAI_API_KEY",
        endpoint="https://api.openai.com/v1",
    ),
    ProviderSpec(
        name="Anthropic",
        kind=ProviderKind.ANTHROPIC,
        key_env="ANTHROPIC_API_KEY",
        endpoint="https://api.anthropic.com/v1",
    ),
    ProviderSpec(
        name="Google",
        kind=ProviderKind.GOOGLE,
        key_env="GOOGLE_API_KEY",
        endpoint="https://generativelanguage.googleapis.com/v1beta",
    ),
    ProviderSpec(
        name="DeepSeek",
        kind=ProviderKind.OPENAI,
        key_env="DEEPSEEK_API_KEY",
        endpoint="https://api.deepseek.com/v1",
    ),
    ProviderSpec(
        name="OpenRouter",
        kind=ProviderKind.OPENROUTER,
        key_env="OPENROUTER_API_KEY",
        endpoint="https://openrouter.ai/api/v1",
    ),
    ProviderSpec(
        name="Mistral",
        kind=ProviderKind.OPENAI,
        key_env="MISTRAL_API_KEY",
        endpoint="https://api.mistral.ai/v1",
    ),
    ProviderSpec(
        name="Groq",
        kind=ProviderKind.OPENAI,
        key_env="GROQ_API_KEY",
        endpoint="https://api.groq.com/openai/v1",
    ),
    ProviderSpec(
        name="xAI",
        kind=ProviderKind.OPENAI,
        key_env="XAI_API_KEY",
        endpoint="https://api.x.ai/v1",
    ),
    ProviderSpec(
        name="Together",
        kind=ProviderKind.OPENAI,
        key_env="TOGETHER_API_KEY",
        endpoint="https://api.together.xyz/v1",
    ),
    ProviderSpec(
        name="DeepInfra",
        kind=ProviderKind.OPENAI,
        key_env="DEEPINFRA_API_KEY",
        endpoint="https://api.deepinfra.com/v1/openai",
    ),
    ProviderSpec(
        name="Fireworks",
        kind=ProviderKind.OPENAI,
        key_env="FIREWORKS_API_KEY",
        endpoint="https://api.fireworks.ai/inference/v1",
    ),
    ProviderSpec(
        name="Ollama",
        kind=ProviderKind.LOCAL,
        key_env="",
        endpoint="http://127.0.0.1:11434/v1",
        requires_key=False,
    ),
)

CAPABILITY_ALIASES = (
    "economy-fast",
    "balanced-general",
    "coding-strong",
    "vision-design",
    "research-grounded",
    "reasoning-premium",
    "independent-review",
    "security-adversarial",
    "image-production",
    "realtime-voice",
    # Aggiunte per il catalogo locale (T-011a): le dichiara il default di
    # `data/local_models.json` per `qwen3.5:9b`, ma sono alias come gli altri
    # e qualunque modello, locale o meno, puo' dichiararle.
    "italian",
    "summarization",
    "classification",
    "coding-light",
)

CATALOG_SOURCE = "spec-2026-09-22"
CATALOG_OBSERVED_AT = "2026-09-22T00:00:00Z"

COST_TIERS = ("economy", "standard", "premium", "free")


@dataclass(frozen=True)
class CatalogEntry:
    provider: str
    commercial_name: str
    model_id: str
    capabilities: tuple[str, ...]
    context_window: int
    cost_tier: str
    lifecycle: ModelLifecycle = ModelLifecycle.STABLE
    modalities: tuple[str, ...] = ("text",)
    snapshot: str = ""
    free: bool = False
    zdr: bool = False
    warning: str = ""

    def __post_init__(self):
        require_text("provider", self.provider)
        require_text("commercial_name", self.commercial_name)
        require_text("model_id", self.model_id)
        if self.cost_tier not in COST_TIERS:
            raise ContractValidationError("unknown cost tier: " + str(self.cost_tier))
        if self.context_window <= 0:
            raise ContractValidationError("context_window must be positive")
        unknown = [item for item in self.capabilities if item not in CAPABILITY_ALIASES]
        if unknown:
            raise ContractValidationError(
                "unknown capability alias: " + ", ".join(unknown)
            )
        if self.free and self.cost_tier != "free":
            raise ContractValidationError("a free model must have the free cost tier")

    def descriptor(
        self, observed_at: str = CATALOG_OBSERVED_AT, source: str = CATALOG_SOURCE
    ) -> ModelDescriptor:
        return ModelDescriptor(
            id=self.provider.lower().replace(" ", "-") + "/" + self.model_id,
            provider=self.provider,
            commercial_name=self.commercial_name,
            model_id=self.model_id,
            snapshot=self.snapshot or self.model_id,
            modalities=self.modalities,
            capabilities=self.capabilities,
            context_window=self.context_window,
            pricing={"tier": self.cost_tier, "free": self.free},
            observed_at=observed_at,
            source=source,
            lifecycle=self.lifecycle,
        )


ROSTER = (
    CatalogEntry(
        provider="OpenAI",
        commercial_name="GPT-6 Astra",
        model_id="gpt-6-astra",
        capabilities=(
            "reasoning-premium",
            "research-grounded",
            "coding-strong",
            "independent-review",
            "security-adversarial",
        ),
        context_window=400_000,
        cost_tier="premium",
    ),
    CatalogEntry(
        provider="OpenAI",
        commercial_name="GPT-5.6 Sol",
        model_id="gpt-5.6-sol",
        capabilities=("research-grounded", "balanced-general"),
        context_window=256_000,
        cost_tier="standard",
    ),
    CatalogEntry(
        provider="OpenAI",
        commercial_name="GPT-5.6 Terra",
        model_id="gpt-5.6-terra",
        capabilities=("coding-strong",),
        context_window=256_000,
        cost_tier="standard",
    ),
    CatalogEntry(
        provider="OpenAI",
        commercial_name="GPT-5.6 Luna",
        model_id="gpt-5.6-luna",
        capabilities=("economy-fast", "balanced-general"),
        context_window=128_000,
        cost_tier="economy",
    ),
    CatalogEntry(
        provider="Anthropic",
        commercial_name="Claude Fable 5.1",
        model_id="claude-fable-5-1",
        capabilities=("reasoning-premium", "balanced-general"),
        context_window=300_000,
        cost_tier="premium",
    ),
    CatalogEntry(
        provider="Anthropic",
        commercial_name="Claude Opus 5",
        model_id="claude-opus-5",
        capabilities=(
            "reasoning-premium",
            "independent-review",
            "security-adversarial",
        ),
        context_window=300_000,
        cost_tier="premium",
    ),
    CatalogEntry(
        provider="Anthropic",
        commercial_name="Claude Sonnet 5",
        model_id="claude-sonnet-5",
        capabilities=("coding-strong", "balanced-general"),
        context_window=200_000,
        cost_tier="standard",
    ),
    CatalogEntry(
        provider="Anthropic",
        commercial_name="Claude Haiku 4.5",
        model_id="claude-haiku-4-5-20251001",
        capabilities=("economy-fast",),
        context_window=200_000,
        cost_tier="economy",
    ),
    CatalogEntry(
        provider="Google",
        commercial_name="Gemini 3.8 Flash",
        model_id="gemini-3.8-flash",
        capabilities=(
            "balanced-general",
            "vision-design",
            "research-grounded",
            "independent-review",
        ),
        context_window=1_000_000,
        cost_tier="standard",
        modalities=("text", "image"),
    ),
    CatalogEntry(
        provider="Google",
        commercial_name="Gemini 3.5 Flash Lite",
        model_id="gemini-3.5-flash-lite",
        capabilities=("economy-fast",),
        context_window=1_000_000,
        cost_tier="economy",
    ),
    CatalogEntry(
        provider="Google",
        commercial_name="Gemini 3.1 Pro Preview",
        model_id="gemini-3.1-pro-preview",
        capabilities=("reasoning-premium",),
        context_window=1_000_000,
        cost_tier="premium",
        lifecycle=ModelLifecycle.PREVIEW,
    ),
    CatalogEntry(
        provider="Google",
        commercial_name="Gemini 3 Pro Image",
        model_id="gemini-3-pro-image",
        capabilities=("image-production", "vision-design"),
        context_window=32_000,
        cost_tier="standard",
        modalities=("text", "image"),
    ),
    CatalogEntry(
        provider="DeepSeek",
        commercial_name="DeepSeek V4 Pro",
        model_id="deepseek-v4-pro",
        capabilities=("coding-strong", "economy-fast", "security-adversarial"),
        context_window=128_000,
        cost_tier="standard",
    ),
    CatalogEntry(
        provider="DeepSeek",
        commercial_name="DeepSeek Flash",
        model_id="deepseek-flash",
        capabilities=("economy-fast",),
        context_window=128_000,
        cost_tier="economy",
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="OpenRouter Free Router",
        model_id="openrouter/free",
        capabilities=("economy-fast",),
        context_window=200_000,
        cost_tier="free",
        free=True,
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="Poolside Laguna S 2.1",
        model_id="poolside/laguna-s-2.1:free",
        capabilities=("coding-strong", "economy-fast"),
        context_window=262_144,
        cost_tier="free",
        free=True,
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="Cohere North Mini Code",
        model_id="cohere/north-mini-code:free",
        capabilities=("coding-strong",),
        context_window=256_000,
        cost_tier="free",
        free=True,
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="NVIDIA Nemotron 3.5 Lightning",
        model_id="nvidia/nemotron-3.5-lightning:free",
        capabilities=("economy-fast", "balanced-general"),
        context_window=1_000_000,
        cost_tier="free",
        free=True,
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="NVIDIA Nemotron 3 Ultra",
        model_id="nvidia/nemotron-3-ultra-550b-a55b:free",
        capabilities=("reasoning-premium",),
        context_window=1_000_000,
        cost_tier="free",
        free=True,
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="Qwen3.8 27B",
        model_id="qwen/qwen3.8-27b:free",
        capabilities=("balanced-general", "vision-design"),
        context_window=262_144,
        cost_tier="free",
        free=True,
        modalities=("text", "image"),
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="Gemma 4 31B",
        model_id="google/gemma-4-31b-it:free",
        capabilities=("vision-design", "economy-fast"),
        context_window=262_144,
        cost_tier="free",
        free=True,
        modalities=("text", "image"),
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="Thinking Machines Inkling",
        model_id="thinkingmachines/inkling:free",
        capabilities=("balanced-general",),
        context_window=1_000_000,
        cost_tier="free",
        free=True,
    ),
    CatalogEntry(
        provider="OpenRouter",
        commercial_name="LiquidAI LFM2.5 2.6B",
        model_id="liquid/lfm-2.5-2.6b:free",
        capabilities=("economy-fast",),
        context_window=65_536,
        cost_tier="free",
        free=True,
    ),
)


ALIAS_PREFERENCES = {
    "economy-fast": (
        "gpt-5.6-luna",
        "claude-haiku-4-5-20251001",
        "gemini-3.5-flash-lite",
        "deepseek-flash",
        "openrouter/free",
        "nvidia/nemotron-3.5-lightning:free",
        "liquid/lfm-2.5-2.6b:free",
    ),
    "balanced-general": ("gpt-5.6-sol", "claude-sonnet-5", "gemini-3.8-flash"),
    "coding-strong": (
        "poolside/laguna-s-2.1:free",
        "cohere/north-mini-code:free",
        "gpt-5.6-terra",
        "claude-sonnet-5",
        "deepseek-v4-pro",
        "gpt-6-astra",
    ),
    "vision-design": ("gemini-3.8-flash", "gemini-3-pro-image"),
    "research-grounded": ("gpt-5.6-sol", "gpt-6-astra", "gemini-3.8-flash"),
    "reasoning-premium": (
        "claude-opus-5",
        "gpt-6-astra",
        "claude-fable-5-1",
        "gemini-3.1-pro-preview",
    ),
    "independent-review": ("claude-opus-5", "gpt-6-astra", "gemini-3.8-flash"),
    "security-adversarial": ("claude-opus-5", "gpt-6-astra", "deepseek-v4-pro"),
    "image-production": ("gemini-3-pro-image",),
    "realtime-voice": (),
}

TRANSPARENCY_FIELDS = (
    "provider",
    "commercialName",
    "modelId",
    "snapshot",
    "role",
    "alias",
    "reasoningMode",
    "lifecycle",
    "estimatedCostUsd",
    "actualCostUsd",
    "choiceReason",
    "fallbacks",
)


def describe_run(
    entry: CatalogEntry,
    *,
    role: str,
    alias: str,
    choice_reason: str,
    reasoning_mode: str = "default",
    estimated_cost_usd: str = "0",
    actual_cost_usd: str = "0",
    fallbacks: Iterable[str] = (),
    snapshot: str = "",
    actual_model_id: str = "",
) -> dict:
    """La scheda di trasparenza della sezione 9.1: non bastano etichette come premium.

    Per un router come `openrouter/free` il `modelId` registra il router richiesto,
    mentre `actualModelId` conserva il modello effettivamente restituito dal
    provider (sezione 9.6): il nome concreto resta sempre visibile.
    """
    require_text("role", role)
    require_text("choice_reason", choice_reason)
    if alias not in CAPABILITY_ALIASES:
        raise ContractValidationError("unknown capability alias: " + str(alias))
    record = {
        "provider": entry.provider,
        "commercialName": entry.commercial_name,
        "modelId": entry.model_id,
        "snapshot": snapshot or entry.snapshot or entry.model_id,
        "role": role,
        "alias": alias,
        "reasoningMode": reasoning_mode,
        "lifecycle": entry.lifecycle.value,
        "estimatedCostUsd": str(estimated_cost_usd),
        "actualCostUsd": str(actual_cost_usd),
        "choiceReason": choice_reason,
        "fallbacks": list(fallbacks),
        "zdr": entry.zdr,
    }
    if actual_model_id:
        record["actualModelId"] = actual_model_id
    return record


def missing_transparency_fields(record: Mapping[str, object]) -> tuple[str, ...]:
    """I campi obbligatori assenti o vuoti in una scheda di esecuzione."""
    missing = []
    for name in TRANSPARENCY_FIELDS:
        value = record.get(name)
        if value is None:
            missing.append(name)
        elif isinstance(value, str) and not value.strip():
            missing.append(name)
    return tuple(missing)


class Gateway:
    """Il gateway dei provider: chiavi opzionali, catalogo e trasparenza.

    Nessuna chiamata di rete: il gateway dichiara quali provider sono pronti in
    base alla sola presenza delle chiavi, cosi l avvio resta possibile anche
    senza credenziali e senza connessione.
    """

    def __init__(
        self,
        providers: Sequence[ProviderSpec] = PROVIDERS,
        roster: Sequence[CatalogEntry] = ROSTER,
        environ: Mapping[str, str] | None = None,
        breakers: CircuitRegistry | None = None,
        *,
        offline_providers: Iterable[str] = (),
    ) -> None:
        self._providers = {spec.name: spec for spec in providers}
        self._roster = tuple(roster)
        self._environ = environ if environ is not None else dict(os.environ)
        self._breakers = breakers
        # Supplied only by a trusted host that has independently verified
        # isolation. A loopback URL alone says nothing about upstream calls.
        self._offline_providers = frozenset(offline_providers)

    def offline_verified(self, name: str) -> bool:
        return name in self._offline_providers

    def provider(self, name: str) -> ProviderSpec:
        try:
            return self._providers[name]
        except KeyError as error:
            raise ContractValidationError("unknown provider: " + str(name)) from error

    def providers(self) -> tuple[ProviderSpec, ...]:
        return tuple(self._providers.values())

    def is_configured(self, name: str) -> bool:
        """La chiave c e? Un provider locale non ne ha bisogno."""
        spec = self.provider(name)
        if not spec.requires_key:
            return True
        return bool(self._environ.get(spec.key_env, "").strip())

    def ready_providers(self) -> tuple[str, ...]:
        return tuple(name for name in self._providers if self.is_configured(name))

    def breaker_open(self, name: str) -> bool:
        """Un provider con circuit breaker aperto viene escluso dal routing."""
        if self._breakers is None:
            return False
        return self._breakers.is_open(name)

    def available_providers(self) -> tuple[str, ...]:
        """I provider pronti e con il circuit breaker chiuso."""
        ready = self.ready_providers()
        if self._breakers is None:
            return ready
        return tuple(name for name in ready if not self._breakers.is_open(name))

    def entries(self) -> tuple[CatalogEntry, ...]:
        return self._roster

    def entries_of(self, provider: str) -> tuple[CatalogEntry, ...]:
        return tuple(entry for entry in self._roster if entry.provider == provider)

    def health(self) -> tuple[dict, ...]:
        """Stato dei provider in sola lettura: nessuna rete, nessun segreto."""
        report = []
        for spec in self._providers.values():
            configured = self.is_configured(spec.name)
            report.append(
                {
                    "provider": spec.name,
                    "kind": spec.kind.value,
                    "requiresKey": spec.requires_key,
                    "configured": configured,
                    "ready": configured,
                    "breakerOpen": self.breaker_open(spec.name),
                    "models": len(self.entries_of(spec.name)),
                }
            )
        return tuple(report)

    def descriptors(self) -> tuple[ModelDescriptor, ...]:
        return tuple(entry.descriptor() for entry in self._roster)

    def selectable(self, preview_opt_in: bool = False) -> tuple[CatalogEntry, ...]:
        """Preview solo con opt-in; deprecati, sconosciuti e quarantena restano fuori."""
        allowed = {ModelLifecycle.STABLE}
        if preview_opt_in:
            allowed.add(ModelLifecycle.PREVIEW)
        return tuple(entry for entry in self._roster if entry.lifecycle in allowed)

    def candidates(
        self, alias: str, preview_opt_in: bool = False
    ) -> tuple[CatalogEntry, ...]:
        """I modelli che espongono l alias, nell ordine di preferenza dichiarato.

        L'ordine esplicito di ALIAS_PREFERENCES viene prima; dietro finiscono,
        nell'ordine in cui sono dichiarati nella rosa, i modelli che espongono
        l'alias ma non compaiono in quella lista. Cosi' un modello nuovo entra
        nel routing appena lo si aggiunge alla rosa, senza restare scollegato
        in attesa che qualcuno si ricordi di elencarlo due volte.
        """
        if alias not in CAPABILITY_ALIASES:
            raise ContractValidationError("unknown capability alias: " + str(alias))
        available = {entry.model_id: entry for entry in self.selectable(preview_opt_in)}
        allowed_lifecycles = {ModelLifecycle.STABLE}
        if preview_opt_in:
            allowed_lifecycles.add(ModelLifecycle.PREVIEW)
        ordered: list[CatalogEntry] = []
        seen: set[str] = set()
        for model_id in ALIAS_PREFERENCES.get(alias, ()):
            entry = available.get(model_id)
            if (
                entry is not None
                and alias in entry.capabilities
                and model_id not in seen
            ):
                ordered.append(entry)
                seen.add(model_id)
        for entry in self._roster:
            if entry.model_id in seen or alias not in entry.capabilities:
                continue
            if entry.lifecycle in allowed_lifecycles:
                ordered.append(entry)
                seen.add(entry.model_id)
        return tuple(ordered)

    def with_preview_models(self, entries: Sequence[CatalogEntry]) -> "Gateway":
        """Build one request-local catalog; inventory never grants isolation."""
        current = {entry.model_id for entry in self._roster}
        extras = []
        for entry in entries:
            if entry.model_id not in current and entry.provider == "Ollama":
                extras.append(entry)
                current.add(entry.model_id)
        return Gateway(
            providers=tuple(self._providers.values()), roster=(*self._roster, *extras),
            environ=self._environ, breakers=self._breakers,
            offline_providers=self._offline_providers,
        )

    def sync_openrouter_catalog(
        self,
        payload: Mapping[str, object],
        *,
        allowlist: Sequence[str] = (),
    ) -> "Gateway":
        """Deriva un nuovo gateway dal payload /models di OpenRouter.

        Nessuna rete viene aperta qui: il chiamante fornisce il payload già
        ottenuto dal connettore/account layer. I modelli non presenti nella
        allowlist vengono esclusi quando l'allowlist è valorizzata. Le
        capability nuove partono conservativamente da economy-fast.
        """
        rows = payload.get("data", ())
        if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
            raise ContractValidationError(
                "OpenRouter catalog payload.data must be a sequence"
            )
        allowed = set(allowlist)
        known = {entry.model_id: entry for entry in self._roster}
        synced: list[CatalogEntry] = [
            entry for entry in self._roster if entry.provider != "OpenRouter"
        ]
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            model_id = str(row.get("id", "")).strip()
            if not model_id or (allowed and model_id not in allowed):
                continue
            existing = known.get(model_id)
            context = int(
                row.get("context_length")
                or (existing.context_window if existing else 0)
            )
            if context <= 0:
                continue
            pricing = row.get("pricing") or {}
            free = False
            if isinstance(pricing, Mapping):
                try:
                    free = (
                        float(pricing.get("prompt") or 0) == 0
                        and float(pricing.get("completion") or 0) == 0
                    )
                except (TypeError, ValueError):
                    free = False
            synced.append(
                CatalogEntry(
                    provider="OpenRouter",
                    commercial_name=str(
                        row.get("name")
                        or (existing.commercial_name if existing else model_id)
                    ),
                    model_id=model_id,
                    capabilities=(
                        existing.capabilities if existing else ("economy-fast",)
                    ),
                    context_window=context,
                    cost_tier="free" if free else "standard",
                    modalities=existing.modalities if existing else ("text",),
                    snapshot=str(row.get("id") or model_id),
                    free=free,
                    zdr=existing.zdr if existing else False,
                )
            )
        return Gateway(
            providers=tuple(self._providers.values()),
            roster=tuple(synced),
            environ=self._environ,
            breakers=self._breakers,
            offline_providers=self._offline_providers,
        )

    def fallback_chain(
        self, entry: CatalogEntry, preview_opt_in: bool = False
    ) -> tuple[CatalogEntry, ...]:
        """Prima il modello scelto, poi le alternative che coprono le stesse capacita."""
        chain = [entry]
        for alias in entry.capabilities:
            for candidate in self.candidates(alias, preview_opt_in):
                if candidate.model_id != entry.model_id and candidate not in chain:
                    chain.append(candidate)
        return tuple(chain)
