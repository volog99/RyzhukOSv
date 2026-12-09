"""Embeddings senza rete ne' chiavi: vettori deterministici.

Un vettore per un testo, ricavato dagli n-grammi di caratteri sparsi con
l'hashing trick. Non capisce il significato come un modello vero, ma basta a
trovare pezzi che parlano delle stesse cose anche con parole diverse
(«database» e «database» condividono gli n-grammi), e funziona ovunque Python
funzioni — il punto di questo progetto.

Se un giorno vorrai un modello vero (litellm, Ollama, un servizio tuo),
aggancialo con `set_embedder`: la ricerca continuera' a funzionare uguale,
solo con vettori migliori.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

import httpx

from . import cost_governor, pricing

DIM = 256

_embedder = None  # callable(text) -> list[float] | None, se vuoi un modello

# Stato del ripiego (T-042, requisito 4): mai silenzioso. `ok=False` significa
# che l'ultima chiamata al modello vero e' fallita ed e' stato usato il
# vettore deterministico al suo posto. Visibile via `GET
# /api/embeddings/status`.
_status: dict[str, Any] = {"provider": "deterministic", "ok": True, "reason": ""}


def set_embedder(fn, provider: str = "") -> None:
    """Aggancia un modello di embedding vero. None torna a quello locale.

    `provider` e' solo un'etichetta per lo stato (es. 'ollama', 'openai');
    se non data e `fn` non e' None resta 'custom'.
    """
    global _embedder
    _embedder = fn
    _status["provider"] = provider or ("custom" if fn is not None else "deterministic")
    _status["ok"] = True
    _status["reason"] = ""


def status() -> dict:
    """Lo stato del ripiego (requisito 4): 'ok' False = l'ultima chiamata al
    modello vero e' fallita, si sta usando il vettore deterministico."""
    return dict(_status)


def _hashed(text: str, dim: int = DIM) -> list[float]:
    """Il vettore deterministico: n-grammi di caratteri, con il hashing trick."""
    plain = re.sub(r"[^a-z0-9]", "", (text or "").lower())
    vec = [0.0] * dim
    for size in (3, 4):
        for i in range(len(plain) - size + 1):
            gram = plain[i : i + size]
            digest = int(hashlib.md5(gram.encode("utf-8")).hexdigest()[:16], 16)
            vec[digest % dim] += 1.0 if (digest >> 8) & 1 else -1.0
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        return [x / norm for x in vec]
    return vec


def embed(text: str, dim: int = DIM) -> list[float] | None:
    """Il vettore per un testo, o None se non c'e' nulla da vettorizzare."""
    if not (text or "").strip():
        return None
    if _embedder is not None:
        try:
            vector = _embedder(text)
            if vector:
                _status["ok"] = True
                _status["reason"] = ""
                return vector
        except Exception as error:  # noqa: BLE001 - si ripiega sul locale, mai in silenzio
            _status["ok"] = False
            _status["reason"] = (
                f"{_status['provider']} non risponde ({error}): ripiego sul vettore deterministico"
            )
    return _hashed(text, dim)


def cosine(a: list[float], b: list[float]) -> float:
    """Somiglianza fra due vettori, da 0 (niente in comune) a 1 (uguali)."""
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    if dot <= 0:
        return 0.0
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


# -- modelli veri ---------------------------------------------------------


OPENAI_BASE = "https://api.openai.com/v1"


class PriceUnknown(RuntimeError):
    """Un modello a pagamento senza prezzo in listino: non si chiama."""


def embedding_request(model: str, base_url: str, text: str):
    """La domanda per la porta dei costi, o `PriceUnknown` se il prezzo non si sa.

    Gli embedding partono per ogni pezzo indicizzato: a prezzo sconosciuto
    ogni chiamata varrebbe la stima pessimistica e il tetto del mese finirebbe
    in spesa fantasma. Un modello a pagamento senza listino quindi non parte
    e si ripiega sul vettore deterministico, con il motivo nello stato.
    """
    base = (base_url or OPENAI_BASE).rstrip("/")
    provider = "openai" if base == OPENAI_BASE else "custom"
    if not cost_governor.is_free(provider, model, base) and pricing.rates(provider, model) is None:
        raise PriceUnknown(
            f"il modello di embedding {model} non ha un prezzo in listino: "
            "aggiungilo al calendario prezzi per usarlo"
        )
    return cost_governor.GovernorRequest(
        provider=provider,
        model=model,
        estimated_tokens_in=max(1, len(text) // 3),
        estimated_tokens_out=0,
        base_url=base,
    )


def openai_embedder(
    api_key: str,
    model: str = "text-embedding-3-small",
    base_url: str = OPENAI_BASE,
    *,
    store,
):
    """Un modello di embedding OpenAI-compatibile, chiamato via HTTP.

    Vale per OpenAI e per qualunque servizio che parla la stessa forma di
    `/embeddings` (DeepInfra, Fireworks, Together, un vLLM tuo). Ogni chiamata
    passa dalla porta dei costi (S02): riserva prima, saldo dopo con i token
    dichiarati dal servizio.
    """
    url = base_url.rstrip("/") + "/embeddings"

    def embed(text: str) -> list[float] | None:
        if not (text or "").strip():
            return None
        request = embedding_request(model, base_url, text)
        with cost_governor.Metered(store, request, purpose="embedding") as meter:
            response = httpx.post(
                url,
                headers={"Authorization": "Bearer " + api_key},
                json={"model": model, "input": text},
                timeout=20,
            )
            response.raise_for_status()
            body = response.json()
            usage = body.get("usage") or {}
            meter.usage = {"tokensIn": int(usage.get("prompt_tokens") or 0)}
        data = body.get("data") or []
        return list(data[0]["embedding"]) if data else None

    return embed


def ollama_embedder(base_url: str = "http://127.0.0.1:11434", model: str = "nomic-embed-text"):
    """Un modello di embedding locale, via Ollama (`/api/embed`)."""
    url = base_url.rstrip("/") + "/api/embed"

    def embed(text: str) -> list[float] | None:
        if not (text or "").strip():
            return None
        response = httpx.post(url, json={"model": model, "input": text}, timeout=20)
        response.raise_for_status()
        vectors = response.json().get("embeddings") or []
        return list(vectors[0]) if vectors else None

    return embed


def configure(store) -> None:
    """Aggancia un modello di embedding vero, se l'operatore l'ha scelto.

    Legge le manopole dal database (senza passare da `permissions`, per non
    tirare in ballo dipendenze): `embedding_provider` vuoto = si resta sul
    vettore deterministico di sempre.
    """
    provider = str(store.setting("embedding_provider") or "").strip()
    model = str(store.setting("embedding_model") or "").strip()
    key = str(store.setting("embedding_key") or "").strip()
    base = str(store.setting("embedding_base") or "").strip()
    if provider == "openai" and key:
        set_embedder(
            openai_embedder(
                key,
                model or "text-embedding-3-small",
                base or OPENAI_BASE,
                store=store,
            ),
            provider="openai",
        )
    elif provider == "ollama":
        set_embedder(
            ollama_embedder(base or "http://127.0.0.1:11434", model or "nomic-embed-text"),
            provider="ollama",
        )
    else:
        set_embedder(None)
