"""La sincronizzazione reale del catalogo OpenRouter (criterio 13), rete opzionale.

Quando `OPENROUTER_API_KEY` e' presente, interroga la Models API di OpenRouter e
trasforma i record in CatalogEntry tramite `catalog_sync`. Senza chiave non tocca
la rete e restituisce un catalogo vuoto: l'avvio resta possibile offline. Nessun
segreto vive nel codice: la chiave arriva soltanto dall'ambiente o dal parametro
esplicito.
"""

from __future__ import annotations

import os
from typing import Any, Callable

import httpx

from ryzhuk_os.catalog_sync import entry_from_models_api
from ryzhuk_os.model_gateway import CatalogEntry

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
KEY_ENV = "OPENROUTER_API_KEY"


class MissingApiKey(RuntimeError):
    """La chiave OpenRouter non e' presente: nessuna chiamata di rete."""


def is_configured(environ: Any = None) -> bool:
    env = dict(os.environ) if environ is None else dict(environ)
    return bool(env.get(KEY_ENV, "").strip())


def fetch_models(
    api_key: str = "",
    base_url: str = OPENROUTER_MODELS_URL,
    timeout: float = 10.0,
) -> dict:
    """Recupera la lista dei modelli dalla Models API; richiede la chiave."""
    key = (api_key or "").strip() or os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise MissingApiKey(KEY_ENV + " is not set")
    response = httpx.get(
        base_url,
        headers={"Authorization": "Bearer " + key},
        timeout=timeout,
    )
    response.raise_for_status()
    return response.json()


def sync_from_openrouter(
    api_key: str = "",
    fetch: Callable[..., dict] | None = None,
    capabilities_by_slug: dict[str, tuple[str, ...]] | None = None,
    base_url: str = OPENROUTER_MODELS_URL,
) -> tuple[CatalogEntry, ...]:
    """Sincronizza il catalogo se la chiave c'e', altrimenti restituisce un catalogo vuoto."""
    key = (api_key or "").strip() or os.environ.get(KEY_ENV, "").strip()
    if not key:
        return ()
    fetcher = fetch if fetch is not None else fetch_models
    payload = fetcher(key, base_url)
    records = payload.get("data") or []
    mapping = capabilities_by_slug or {}
    return tuple(
        entry_from_models_api(
            record,
            mapping.get(str(record.get("slug") or record.get("id") or ""), ()),
        )
        for record in records
    )
