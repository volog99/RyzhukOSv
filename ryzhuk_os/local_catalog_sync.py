"""Sincronizzazione del catalogo locale Ollama (T-011a), senza rete diretta.

Trasforma i modelli installati in Ollama (letti da `/api/tags`, gia' fatto da
`providers.installed_models_detailed`) in voci del Model Gateway: provider
"Ollama" (`ProviderKind.LOCAL` in `model_gateway.py`), fascia gratuita e ZDR,
perche' i dati non escono dal PC. Le capacita' dichiarate vengono da
`data/local_models.json` (creato con un default per `qwen3.5:9b` al primo
avvio); un modello assente dal file eredita `balanced-general`. Nessuna
chiamata HTTP qui: chi orchestra passa gia' la lista letta da Ollama, cosi'
Ollama spento produce solo una lista vuota, mai un errore bloccante.
"""

from __future__ import annotations

import json
from pathlib import Path

from ryzhuk_os.model_gateway import CAPABILITY_ALIASES, CatalogEntry

DEFAULT_CONFIG_PATH = Path("data/local_models.json")
FALLBACK_CAPABILITIES: tuple[str, ...] = ("balanced-general",)
DEFAULT_LOCAL_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "qwen3.5:9b": (
        "balanced-general",
        "italian",
        "summarization",
        "classification",
        "coding-light",
    ),
}
LOCAL_CONTEXT_WINDOW = 32_000
VRAM_WARNING = "parzialmente su CPU, lento"


def load_capabilities(
    path: Path | str = DEFAULT_CONFIG_PATH,
) -> dict[str, tuple[str, ...]]:
    """Le capacita' dichiarate per modello, creando il file di default se manca."""
    file_path = Path(path)
    if not file_path.exists():
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(
            json.dumps(
                {name: list(caps) for name, caps in DEFAULT_LOCAL_CAPABILITIES.items()},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return dict(DEFAULT_LOCAL_CAPABILITIES)
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return dict(DEFAULT_LOCAL_CAPABILITIES)
    out: dict[str, tuple[str, ...]] = {}
    for name, caps in (raw or {}).items():
        known = tuple(c for c in (caps or []) if c in CAPABILITY_ALIASES)
        out[str(name)] = known or FALLBACK_CAPABILITIES
    return out


def local_catalog_entries(
    installed: list[dict],
    capabilities: dict[str, tuple[str, ...]] | None = None,
    vram_gb: float | None = None,
) -> tuple[CatalogEntry, ...]:
    """I modelli Ollama installati come voci del catalogo, gratuite e ZDR.

    `installed` e' la lista grezza di `/api/tags` (chiavi "name" e "size" in
    byte, come la restituisce Ollama). Se `vram_gb` e' noto e la dimensione
    stimata del modello lo supera, la voce porta un avviso invece di essere
    esclusa: la decisione se usarlo comunque resta al router (criterio 4/6).
    """
    caps_map = capabilities if capabilities is not None else load_capabilities()
    entries: list[CatalogEntry] = []
    for model in installed:
        name = str((model or {}).get("name") or "").strip()
        if not name:
            continue
        caps = caps_map.get(name) or FALLBACK_CAPABILITIES
        size_bytes = (model or {}).get("size")
        warning = ""
        if (
            vram_gb is not None
            and isinstance(size_bytes, (int, float))
            and size_bytes > 0
            and (size_bytes / (1024**3)) > vram_gb
        ):
            warning = VRAM_WARNING
        entries.append(
            CatalogEntry(
                provider="Ollama",
                commercial_name=name,
                model_id=name,
                capabilities=tuple(caps),
                context_window=LOCAL_CONTEXT_WINDOW,
                cost_tier="free",
                free=True,
                zdr=True,
                warning=warning,
            )
        )
    return tuple(entries)
