"""La sincronizzazione del catalogo OpenRouter (criterio 13), senza rete.

Il catalogo OpenRouter viene sincronizzato dalla Models API; qui c'e' soltanto
la parte pura: dato un record restituito dall'API, lo trasforma in un
CatalogEntry del Model Gateway, conservando slug, nome, autore, context length,
pricing, stato e data di osservazione (sezione 9.6). L'HTTP che recupera i
record resta un adapter esterno: questo modulo non tocca la rete.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.model_gateway import CAPABILITY_ALIASES, CatalogEntry, ModelLifecycle


def _to_decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value or "0"))
    except InvalidOperation:
        return Decimal("0")


def _lifecycle(raw: object) -> ModelLifecycle:
    value = str(raw or "").strip().lower()
    if value in ("preview", "beta"):
        return ModelLifecycle.PREVIEW
    if value in ("deprecated", "eol", "sunset"):
        return ModelLifecycle.DEPRECATED
    return ModelLifecycle.STABLE


def _cost_tier(prompt: Decimal, completion: Decimal, free: bool) -> str:
    if free:
        return "free"
    total = prompt + completion
    if total < Decimal("0.5"):
        return "economy"
    if total < Decimal("3"):
        return "standard"
    return "premium"


def entry_from_models_api(
    record: dict, capabilities: tuple[str, ...] = ()
) -> CatalogEntry:
    """Trasforma un record della Models API in un CatalogEntry del gateway.

    `capabilities` arriva da una valutazione separata (contract test ed eval),
    non dall'API: un modello sconosciuto resta senza capacita' finche' non le
    dimostra.
    """
    slug = str(record.get("slug") or record.get("id") or "").strip()
    if not slug:
        raise ContractValidationError("a catalog record needs a slug")
    unknown = [item for item in capabilities if item not in CAPABILITY_ALIASES]
    if unknown:
        raise ContractValidationError("unknown capability alias: " + ", ".join(unknown))

    prompt = _to_decimal((record.get("pricing") or {}).get("prompt"))
    completion = _to_decimal((record.get("pricing") or {}).get("completion"))
    free = prompt == 0 and completion == 0
    context = int(record.get("context_length") or record.get("contextLength") or 0)
    return CatalogEntry(
        provider="OpenRouter",
        commercial_name=str(record.get("name") or slug),
        model_id=slug,
        capabilities=tuple(capabilities),
        context_window=context or 128_000,
        cost_tier=_cost_tier(prompt, completion, free),
        lifecycle=_lifecycle(record.get("status")),
        free=free,
        snapshot=str(record.get("created") or ""),
    )


def sync_catalog(
    records: list[dict], capabilities_by_slug: dict[str, tuple[str, ...]] | None = None
) -> tuple[CatalogEntry, ...]:
    """Trasforma una lista di record della Models API in voci del catalogo."""
    mapping = capabilities_by_slug or {}
    return tuple(
        entry_from_models_api(
            record, mapping.get(str(record.get("slug") or record.get("id") or ""), ())
        )
        for record in records
    )
