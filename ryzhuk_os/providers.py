"""How a message actually reaches an agent, whatever the agent is.

Three API shapes are built in and two paths are optional:

    api/anthropic      Claude, native Messages API with streaming
    api/openai-compat  DeepSeek, OpenRouter, and anything speaking the same shape
    api/ollama         the models on this machine, free
    api/litellm        Gemini, Mistral, Groq, xAI and more, via the litellm package
    terminal           any command line: the prompt goes in on stdin
    browser            a logged-in web session, and only if Playwright is present

Every one of them answers the same way: it calls on_chunk(text) as the reply
arrives and returns what it knows about the cost. A provider never invents a
number - a field the API did not send stays absent, so the page can say "not
declared" instead of showing a confident zero.

A message's content is either a plain string or a list of blocks
{"text": str, "cache": bool}. The blocks exist for one reason: a service that
caches a prompt can only reuse it while the bytes before the breakpoint are
identical, so the caller builds the conversation append-only and marks the
last stable block. Providers that cannot cache simply glue the blocks back
into one string, which is byte-identical to what they received before.

The optional browser path imports Playwright lazily and says exactly what to
install when it is missing.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable

import httpx

from . import egress, enclosure, external_agent_env, local_model_profile, pricing, sandbox
from .tools import split_command

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_BASE = {
    "deepseek": "https://api.deepseek.com",
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "ollama": "http://127.0.0.1:11434",
    "deepinfra": "https://api.deepinfra.com/v1/openai",
    "fireworks": "https://api.fireworks.ai/inference/v1",
}

# I modelli che un servizio offre di solito. Serve a chi deve scegliere senza
# poterlo chiedere al servizio: la pagina li propone, il capo di una missione li
# sceglie. Ollama fa eccezione, perche' i suoi modelli sono quelli che hai
# scaricato e glieli si chiede davvero.
CATALOG = {
    "anthropic": ["claude-opus-5", "claude-sonnet-5", "claude-haiku-4-5-20251001"],
    "deepseek": ["deepseek-v4-pro", "deepseek-flash"],
    "openrouter": [
        # I gratuiti (:free) sono il rimpiazzo di DeepSeek quando si vuole
        # spendere zero. L'elenco e' osservato, non inventato: cambia, quindi
        # e' datato. I modelli a pagamento restano come seconda scelta.
        # osservato 2026-09-23: 24 gratuiti su 460 modelli totali.
        "poolside/laguna-s-2.1:free",
        "cohere/north-mini-code:free",
        "nvidia/nemotron-3.5-lightning:free",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "qwen/qwen3.8-27b:free",
        "google/gemma-4-31b-it:free",
        "thinkingmachines/inkling:free",
        "liquid/lfm-2.5-2.6b:free",
        "z-ai/glm-5.2:free",
        "openrouter/free",
        "anthropic/claude-sonnet-5",
    ],
    "openai": ["gpt-4o", "gpt-4o-mini"],
    "ollama": [],
    "custom": [],
    "gemini": ["gemini-2.0-flash", "gemini-1.5-pro"],
    "mistral": ["mistral-large-latest", "mistral-small-latest"],
    "groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    "xai": ["grok-2-latest"],
    "deepinfra": ["meta-llama/Meta-Llama-3.1-8B-Instruct", "Qwen/Qwen2.5-72B-Instruct"],
    "fireworks": [
        "accounts/fireworks/models/llama-v3p1-70b-instruct",
        "accounts/fireworks/models/qwen2p5-72b-instruct",
    ],
}

# Una riga per ogni modello, per chi deve sceglierlo senza poterlo provare:
# la fascia di qualita' e a cosa serve. Il listino (pricing.py) da' i numeri,
# questa e' la lettura qualitativa, aggiornata a mano insieme al CATALOG.
MODEL_GUIDE = {
    "anthropic": {
        "claude-opus-5": "top di gamma: ragionamento profondo, giudizio e sintesi",
        "claude-sonnet-5": "equilibrato: coding e lavoro quotidiano di qualita'",
        "claude-haiku-4-5-20251001": "veloce ed economico: lavoro ripetitivo, estrazione",
    },
    "deepseek": {
        "deepseek-v4-pro": "forte su codice e ragionamento, costa poco",
        "deepseek-flash": "economico e rapido: bozze, pulizia, compiti semplici",
    },
    "openrouter": {
        # Gratuiti: costo zero, ma con limiti giornalieri di richieste. Buoni
        # per bozze, classificazione, estrazione e come rete di sicurezza
        # quando una chiave a pagamento non risponde.
        "poolside/laguna-s-2.1:free": "gratuito, specializzato sul codice: e' il rimpiazzo diretto di deepseek",
        "cohere/north-mini-code:free": "gratuito, codice: alternativa quando laguna e' saturo",
        "nvidia/nemotron-3.5-lightning:free": "gratuito e veloce, contesto di un milione: alto volume",
        "nvidia/nemotron-3-ultra-550b-a55b:free": "gratuito, 550B e contesto di un milione: ragionamento lungo",
        "qwen/qwen3.8-27b:free": "gratuito, multimodale e con contesto ampio",
        "google/gemma-4-31b-it:free": "gratuito e multimodale (testo, immagini, video): visione",
        "thinkingmachines/inkling:free": "gratuito, contesto di un milione: lavoro generale",
        "liquid/lfm-2.5-2.6b:free": "gratuito e minuscolo: compiti banali, risposte corte",
        "z-ai/glm-5.2:free": "gratuito, ma non accetta i tool: solo conversazione",
        "openrouter/free": "il router gratuito di OpenRouter: sceglie lui il modello, a rischio di variabilita'",
        "anthropic/claude-sonnet-5": "a pagamento via OpenRouter: equilibrato, per quando serve qualita'",
    },
    "openai": {
        "gpt-4o": "equilibrato, multimodale",
        "gpt-4o-mini": "economico e veloce",
    },
    "gemini": {
        "gemini-2.0-flash": "veloce ed economico",
        "gemini-1.5-pro": "forte sul ragionamento",
    },
    "mistral": {
        "mistral-large-latest": "equilibrato",
        "mistral-small-latest": "economico e veloce",
    },
    "groq": {
        "llama-3.3-70b-versatile": "velocissimo, per lavoro ad alto volume",
        "llama-3.1-8b-instant": "istantaneo e minimale",
    },
    "xai": {
        "grok-2-latest": "equilibrato",
    },
    "deepinfra": {
        "meta-llama/Meta-Llama-3.1-8B-Instruct": "economico, per lavoro ad alto volume",
        "Qwen/Qwen2.5-72B-Instruct": "forte su codice e ragionamento, a costo basso",
    },
    "fireworks": {
        "accounts/fireworks/models/llama-v3p1-70b-instruct": "equilibrato, veloce",
        "accounts/fireworks/models/qwen2p5-72b-instruct": "capace sul codice",
    },
}

# I servizi che non parlano la forma OpenAI e passano da litellm.
LITELLM_PROVIDERS = {
    "gemini",
    "mistral",
    "groq",
    "xai",
    "azure",
    "bedrock",
    "vertex",
    "together",
    "cohere",
    "replicate",
}

# Le etichette da mostrare nella pagina per ogni servizio, anche per quelli che
# non hanno una riga propria nel CATALOG perche' passano da litellm.
PROVIDER_LABELS = {
    "anthropic": "Anthropic (Claude)",
    "deepseek": "DeepSeek",
    "openrouter": "OpenRouter",
    "openai": "OpenAI",
    "ollama": "Ollama locale",
    "custom": "Altro compatibile OpenAI",
    "gemini": "Google Gemini",
    "mistral": "Mistral",
    "groq": "Groq",
    "xai": "xAI (Grok)",
    "azure": "Azure OpenAI",
    "bedrock": "AWS Bedrock",
    "vertex": "Google Vertex AI",
    "together": "Together AI",
    "cohere": "Cohere",
    "replicate": "Replicate",
    "deepinfra": "DeepInfra",
    "fireworks": "Fireworks AI",
}


def provider_options() -> list[dict]:
    """L'elenco dei servizi come lo vuole la pagina: id, etichetta, modelli
    predefiniti, se serve una chiave e l'endpoint predefinito.

    E' l'unica lista: la pagina non ne tiene una seconda che invecchia da sola.
    Comprende anche i servizi che passano da litellm e non stanno nel CATALOG.
    """
    ids = list(dict.fromkeys([*CATALOG, *LITELLM_PROVIDERS]))
    return [
        {
            "id": provider,
            "label": PROVIDER_LABELS.get(provider, provider),
            "models": list(CATALOG.get(provider) or []),
            "needsKey": provider != "ollama",
            "baseUrl": DEFAULT_BASE.get(provider, ""),
            "viaLitellm": provider in LITELLM_PROVIDERS,
        }
        for provider in ids
    ]


TIMEOUT = 300.0
TERMINAL_TIMEOUT = 600.0  # un comando che non finisce non tiene un thread per sempre
CACHE_MIN_CHARS = 4000  # sotto questa taglia la cache non scatta: inutile chiederla


def blocks_of(content) -> list[dict]:
    """A message's content as a list of blocks, whatever shape it arrived in.

    A block carries text, or an image: {"image": {"mime": ..., "data": <base64>,
    "name": ...}}. Everything downstream keeps that shape, so an attachment
    travels with the message it belongs to instead of being pasted into it.
    """
    if content is None:  # un messaggio assistant con sole tool_calls (Chat Completions)
        return []
    if isinstance(content, str):
        return [{"text": content}]
    return [b for b in content if (b.get("text") or "") or b.get("image")]


def text_of(content) -> str:
    """The same content as one string, for every destination without a cache."""
    if content is None:  # un messaggio assistant con sole tool_calls (Chat Completions)
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if block.get("text"):
            parts.append(block["text"])
        elif block.get("image"):
            parts.append(f"[immagine allegata: {block['image'].get('name') or 'senza nome'}]")
    return "".join(parts)


def has_images(messages: list[dict]) -> bool:
    return any(
        block.get("image") for message in messages for block in blocks_of(message.get("content"))
    )


def _worth_caching(system: str, messages: list[dict]) -> bool:
    """Caching a short prompt costs more than it saves, so it is not asked for."""
    size = len(system or "") + sum(len(text_of(m.get("content"))) for m in messages)
    return size >= CACHE_MIN_CHARS


class ProviderError(RuntimeError):
    """Something the operator has to read: a key, a model, a service.

    `retryable` distingue un errore che conviene riprovare — servizio in pausa,
    traffico, timeout di rete — da uno definitivo, come una chiave sbagliata o
    un modello che non esiste. Riprovare il primo costa poco e spesso basta;
    riprovare il secondo non farebbe che ripetere lo stesso no.
    """

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


# Gli stati HTTP che conviene riprovare dopo un attimo, invece di arrendersi.
TRANSIENT_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


def transient_status(status: int) -> bool:
    """Un errore che conviene riprovare: traffico, servizio in pausa, timeout."""
    return status in TRANSIENT_STATUS


class _Stream:
    """Un flusso di righe (str) con un `with` che chiude la connessione."""

    def __init__(self, lines, closer=None):
        self._lines = lines
        self._closer = closer

    def __iter__(self):
        return iter(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self._closer is not None:
            self._closer()
        return False


def _open(url: str, payload: dict, headers: dict):
    """Apre un POST in streaming e restituisce le righe della risposta (str)."""
    body = json.dumps(payload).encode("utf-8")
    combined = {"Content-Type": "application/json", **headers}
    client = httpx.Client(timeout=TIMEOUT)
    try:
        response = client.send(
            httpx.Request("POST", url, content=body, headers=combined), stream=True
        )
    except httpx.HTTPError as error:
        client.close()
        raise ProviderError(f"{url} non raggiungibile: {error}", retryable=True) from None
    if response.status_code >= 400:
        detail = "".join(response.iter_text())[:400]
        response.close()
        client.close()
        raise ProviderError(
            f"HTTP {response.status_code} da {url}: {detail}",
            retryable=transient_status(response.status_code),
        )
    return _Stream(response.iter_lines(), client.close)


def _sse_lines(stream):
    for line in stream:
        line = line.strip()
        if line.startswith("data:"):
            yield line[5:].strip()


# ------------------------------------------------------------------ api


def _anthropic(
    agent: dict, secret: str, system: str, messages: list[dict], on_chunk, cancelled
) -> dict:
    if not secret:
        raise ProviderError("nessuna chiave collegata a questo agente")
    cache = _worth_caching(system, messages) and (agent.get("params") or {}).get("cache", True)
    payload = {
        "model": agent.get("model") or "claude-sonnet-5",
        "max_tokens": int((agent.get("params") or {}).get("maxTokens", 4096)),
        "stream": True,
        "messages": _anthropic_messages(messages, cache),
    }
    if system:
        # Il prompt di sistema e' la parte piu' stabile di ogni chiamata (ruolo,
        # regole, strumenti): quando e' abbastanza lungo riceve un proprio punto
        # di cache, prima di quello sulla conversazione (Anthropic ne ammette
        # 4).
        if cache and len(system) >= CACHE_MIN_CHARS:
            payload["system"] = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        else:
            payload["system"] = system
    temperature = (agent.get("params") or {}).get("temperature")
    if temperature is not None:
        payload["temperature"] = float(temperature)
    base = agent.get("baseUrl") or ""
    url = (base.rstrip("/") + "/v1/messages") if base else ANTHROPIC_URL
    usage: dict = {}
    with _open(
        url, payload, {"x-api-key": secret, "anthropic-version": ANTHROPIC_VERSION}
    ) as stream:
        for data in _sse_lines(stream):
            if cancelled():
                break
            if not data or data == "[DONE]":
                continue
            try:
                row = json.loads(data)
            except json.JSONDecodeError:
                continue
            kind = row.get("type")
            if kind == "content_block_delta":
                on_chunk((row.get("delta") or {}).get("text") or "")
            elif kind == "message_start":
                usage.update((row.get("message") or {}).get("usage") or {})
            elif kind == "message_delta":
                usage.update(row.get("usage") or {})
            elif kind == "error":
                raise ProviderError(str((row.get("error") or {}).get("message") or row))
    return {
        "tokensIn": (
            usage.get("input_tokens", 0)
            + usage.get("cache_creation_input_tokens", 0)
            + usage.get("cache_read_input_tokens", 0)
        ),
        "tokensOut": usage.get("output_tokens", 0),
        "cacheRead": usage.get("cache_read_input_tokens", 0),
        "cacheWrite": usage.get("cache_creation_input_tokens", 0),
    }


def _anthropic_messages(messages: list[dict], cache: bool) -> list[dict]:
    """The conversation in Anthropic's shape, with one cache breakpoint.

    The breakpoint goes on the last block the caller marked as stable, never
    on the tail that changes every turn: a breakpoint placed on something that
    moves is a cache that is written and never read. Marking it on each turn is
    what lets the next turn read it, because the conversation only grows at the
    end.
    """
    out: list[dict] = []
    marked = False
    for message in reversed(messages):
        blocks: list[dict] = []
        for block in reversed(blocks_of(message.get("content"))):
            if block.get("image"):
                blocks.insert(
                    0,
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": block["image"].get("mime") or "image/png",
                            "data": block["image"].get("data") or "",
                        },
                    },
                )
                continue
            shaped = {"type": "text", "text": block["text"]}
            if cache and not marked and block.get("cache"):
                shaped["cache_control"] = {"type": "ephemeral"}
                marked = True
            blocks.insert(0, shaped)
        out.insert(0, {"role": message.get("role") or "user", "content": blocks})
    return out


def _openai_content(message: dict):
    """Testo semplice quando basta, lista di parti quando c'e' un'immagine.

    Mandare sempre la lista funzionerebbe con OpenAI, ma non con tutti i
    servizi compatibili: chi non ha immagini continua a ricevere la stringa,
    che e' la forma che accettano tutti.
    """
    blocks = blocks_of(message.get("content"))
    if not any(b.get("image") for b in blocks):
        return text_of(message.get("content"))
    parts = []
    for block in blocks:
        if block.get("image"):
            mime = block["image"].get("mime") or "image/png"
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{block['image'].get('data') or ''}"},
                }
            )
        elif block.get("text"):
            parts.append({"type": "text", "text": block["text"]})
    return parts


def _accumulate_openai_tool_call_deltas(acc: dict[int, dict], deltas: list[dict]) -> None:
    """Un `tool_calls` di uno choice-delta OpenAI: ogni pezzo arriva a frammenti
    (`index` li lega fra loro), `arguments` si accumula carattere per
    carattere, `id`/`name`/`type` arrivano di solito una sola volta ma si
    scrivono solo quando non vuoti - mai sovrascritti con una stringa vuota."""
    for delta in deltas:
        index = delta.get("index") or 0
        entry = acc.setdefault(
            index,
            {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
        )
        if delta.get("id"):
            entry["id"] = delta["id"]
        if delta.get("type"):
            entry["type"] = delta["type"]
        function = delta.get("function") or {}
        if function.get("name"):
            entry["function"]["name"] += function["name"]
        if function.get("arguments"):
            entry["function"]["arguments"] += function["arguments"]


def _finalize_tool_calls(acc: dict[int, dict]) -> list[dict]:
    """Le chiamate accumulate, in ordine, con un `id` garantito (fallback
    locale se il provider non ne ha mandato uno) - mai una lista con id vuoti,
    che T-019b (IChatClient .NET) non saprebbe abbinare alla risposta."""
    calls = [acc[index] for index in sorted(acc)]
    for call in calls:
        if not call["id"]:
            call["id"] = "call_" + uuid.uuid4().hex[:24]
    return calls


def _openai_tool_calls(message: dict) -> list[dict]:
    """Le `tool_calls` di un messaggio assistant nella forma Chat Completions,
    con `arguments` sempre stringa JSON (come la vuole OpenAI/DeepSeek)."""
    calls = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        arguments = function.get("arguments")
        if arguments is None:
            arguments = "{}"
        elif not isinstance(arguments, str):
            arguments = json.dumps(arguments, ensure_ascii=False)
        calls.append(
            {
                "id": str(call.get("id") or ""),
                "type": "function",
                "function": {
                    "name": function.get("name") or "",
                    "arguments": arguments,
                },
            }
        )
    return calls


_SAFE_TOOL_NAME = re.compile(r"[^A-Za-z0-9_-]")


def _safe_tool_name_maps(
    tools: list[dict] | None,
) -> tuple[dict[str, str], dict[str, str]]:
    """{originale: sicuro} e il suo inverso, solo per i nomi che ne hanno
    bisogno; un nome sicuro che collide con un altro riceve un suffisso."""
    to_safe: dict[str, str] = {}
    taken = {
        (t.get("function") or {}).get("name") or ""
        for t in tools or []
        if not _SAFE_TOOL_NAME.search((t.get("function") or {}).get("name") or "")
    }
    for tool in tools or []:
        name = (tool.get("function") or {}).get("name") or ""
        if not name or not _SAFE_TOOL_NAME.search(name) or name in to_safe:
            continue
        safe = _SAFE_TOOL_NAME.sub("_", name)
        candidate, n = safe, 2
        while candidate in taken:
            candidate, n = f"{safe}_{n}", n + 1
        taken.add(candidate)
        to_safe[name] = candidate
    return to_safe, {v: k for k, v in to_safe.items()}


def _rename_tools(tools: list[dict] | None, to_safe: dict[str, str]) -> list[dict] | None:
    if not tools:
        return tools
    renamed = []
    for tool in tools:
        function = dict(tool.get("function") or {})
        if function.get("name") in to_safe:
            function["name"] = to_safe[function["name"]]
        renamed.append({**tool, "function": function})
    return renamed


def _rename_message_tool_calls(message: dict, to_safe: dict[str, str]) -> dict:
    out = dict(message)
    if out.get("tool_calls"):
        calls = []
        for call in out["tool_calls"]:
            function = dict(call.get("function") or {})
            if function.get("name") in to_safe:
                function["name"] = to_safe[function["name"]]
            calls.append({**call, "function": function})
        out["tool_calls"] = calls
    if out.get("role") == "tool" and out.get("name") in to_safe:
        out["name"] = to_safe[out["name"]]
    return out


def _restore_tool_call_names(calls: list[dict], to_original: dict[str, str]) -> list[dict]:
    if not to_original:
        return calls
    restored = []
    for call in calls:
        function = dict(call.get("function") or {})
        if function.get("name") in to_original:
            function["name"] = to_original[function["name"]]
        restored.append({**call, "function": function})
    return restored


def _openai_message(message: dict) -> dict:
    """Un messaggio verso un provider compatibile OpenAI, SENZA perdere il ciclo
    degli strumenti (collaudo reale del 28/09): le `tool_calls` dell'assistente
    e il `tool_call_id` della risposta dello strumento restano, altrimenti il
    provider rifiuta il messaggio `tool` o il modello non sa cosa ha gia' fatto."""
    role = message.get("role") or "user"
    out: dict = {"role": role, "content": _openai_content(message)}
    if role == "assistant" and message.get("tool_calls"):
        out["tool_calls"] = _openai_tool_calls(message)
    if role == "tool":
        out["tool_call_id"] = str(message.get("tool_call_id") or "")
        if message.get("name"):
            out["name"] = message["name"]
    return out


def _ollama_messages(messages: list[dict]) -> list[dict]:
    """I messaggi Chat Completions nella forma di Ollama `/api/chat`: le
    `tool_calls` dell'assistente con `arguments` come oggetto (Ollama non
    accetta la stringa) e la risposta dello strumento con `tool_name`, risolto
    dal `tool_call_id` della chiamata corrispondente (Ollama non usa gli id)."""
    names_by_call_id: dict[str, str] = {}
    out = []
    for message in messages:
        role = message.get("role") or "user"
        row: dict = {"role": role, "content": text_of(message.get("content"))}
        if role == "assistant" and message.get("tool_calls"):
            calls = []
            for call in _openai_tool_calls(message):
                name = call["function"]["name"]
                if call["id"]:
                    names_by_call_id[call["id"]] = name
                try:
                    arguments = json.loads(call["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    arguments = {}
                if not isinstance(arguments, dict):
                    arguments = {}
                calls.append({"function": {"name": name, "arguments": arguments}})
            row["tool_calls"] = calls
        if role == "tool":
            name = message.get("name") or names_by_call_id.get(
                str(message.get("tool_call_id") or ""), ""
            )
            if name:
                row["tool_name"] = name
        out.append(row)
    return out


def _openai_compat(
    agent: dict,
    secret: str,
    system: str,
    messages: list[dict],
    on_chunk,
    cancelled,
    tools: list[dict] | None = None,
) -> dict:
    provider = agent.get("provider") or "openai"
    base = agent.get("baseUrl") or DEFAULT_BASE.get(provider) or DEFAULT_BASE["openai"]
    url = base.rstrip("/") + "/chat/completions"
    full = ([{"role": "system", "content": system}] if system else []) + [
        _openai_message(m) for m in messages
    ]
    # Collaudo reale del 29/09: DeepSeek rifiuta i nomi di strumento fuori da
    # ^[a-zA-Z0-9_-]+$ ("fs.write"). Nomi resi sicuri solo sul filo verso il
    # provider (strumenti dichiarati e storia delle tool_calls), poi riportati
    # agli originali nella risposta: il contratto dell'Assistant non cambia.
    to_safe, to_original = _safe_tool_name_maps(tools)
    if to_safe:
        tools = _rename_tools(tools, to_safe)
        full = [_rename_message_tool_calls(m, to_safe) for m in full]
    payload = {
        "model": agent.get("model") or "",
        "messages": full,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if tools:
        # Punto unico d'invio degli strumenti per i provider compatibili
        # OpenAI (T-019a, RFC-008 §3): la forma e' gia' quella di
        # `tools`/Chat Completions; solo i nomi fuori da ^[A-Za-z0-9_-]+$ sono
        # resi sicuri sopra (`_safe_tool_name_maps`) e ripristinati nella
        # risposta.
        payload["tools"] = tools
    temperature = (agent.get("params") or {}).get("temperature")
    if temperature is not None:
        payload["temperature"] = float(temperature)
    headers = {"Authorization": "Bearer " + secret} if secret else {}
    if provider == "openrouter":
        # OpenRouter asks callers to identify themselves; it also shows the name
        # in the account's activity page, which is useful when several agents
        # share one key.
        headers["X-Title"] = "Ryzhuk OS"
    usage = {}
    tool_calls_acc: dict[int, dict] = {}
    with _open(url, payload, headers) as stream:
        for data in _sse_lines(stream):
            if cancelled():
                break
            if not data or data == "[DONE]":
                continue
            try:
                row = json.loads(data)
            except json.JSONDecodeError:
                continue
            if row.get("usage"):
                usage = row["usage"]
            for choice in row.get("choices") or []:
                delta = choice.get("delta") or {}
                on_chunk(delta.get("content") or "")
                reasoning = delta.get("reasoning_content") or ""
                if reasoning:
                    on_chunk(reasoning, "trace")
                if delta.get("tool_calls"):
                    _accumulate_openai_tool_call_deltas(tool_calls_acc, delta["tool_calls"])
    details = usage.get("prompt_tokens_details") or {}
    result = {
        "tokensIn": usage.get("prompt_tokens", 0),
        "tokensOut": usage.get("completion_tokens", 0),
        # DeepSeek mette in cache da solo e dichiara quanto ha riusato;
        # OpenRouter usa il nome della convenzione OpenAI. Nessuno dei due
        # chiede di essere istruito: basta leggere il consuntivo.
        "cacheRead": (usage.get("prompt_cache_hit_tokens") or details.get("cached_tokens") or 0),
    }
    if isinstance(usage.get("cost"), (int, float)):  # OpenRouter dichiara il costo
        result["costUsd"] = float(usage["cost"])
    if tool_calls_acc:
        result["toolCalls"] = _restore_tool_call_names(
            _finalize_tool_calls(tool_calls_acc), to_original
        )
    return result


def _normalize_ollama_tool_calls(raw: list[dict]) -> list[dict]:
    """Le `tool_calls` di Ollama nella forma OpenAI Chat Completions (T-019a):
    Ollama le manda gia' intere in un solo pezzo (mai a frammenti come
    OpenAI), ma `arguments` arriva come oggetto JSON, non come stringa - qui
    si uniforma cosi' un `IChatClient` .NET (T-019b) legge sempre la stessa
    forma, quale che sia il provider dietro le quinte. Nessun id da Ollama:
    se ne genera uno locale, mai vuoto."""
    calls = []
    for call in raw:
        function = call.get("function") or {}
        arguments = function.get("arguments")
        if isinstance(arguments, str):
            arguments_text = arguments
        elif arguments is None:
            arguments_text = "{}"
        else:
            arguments_text = json.dumps(arguments, ensure_ascii=False)
        calls.append(
            {
                "id": str(call.get("id") or "").strip() or "call_" + uuid.uuid4().hex[:24],
                "type": "function",
                "function": {
                    "name": function.get("name") or "",
                    "arguments": arguments_text,
                },
            }
        )
    return calls


# Controllo della VRAM prima di ogni chiamata a Ollama (T-042 requisito 3,
# ADR-096): impostato all'avvio dal server (`local_team.install_vram_guard`),
# riceve il tag del modello e solleva ProviderError se caricarlo sforerebbe il
# budget anche dopo aver scaricato i modelli meno recenti. None = nessun
# controllo (test, uso della libreria senza server).
BEFORE_OLLAMA_CALL: Callable[[str], None] | None = None


def _ollama(
    agent: dict,
    secret: str,
    system: str,
    messages: list[dict],
    on_chunk,
    cancelled,
    tools: list[dict] | None = None,
) -> dict:
    base = agent.get("baseUrl") or DEFAULT_BASE["ollama"]
    url = base.rstrip("/") + "/api/chat"
    full = ([{"role": "system", "content": system}] if system else []) + _ollama_messages(messages)
    model = agent.get("model") or ""
    if BEFORE_OLLAMA_CALL is not None:
        BEFORE_OLLAMA_CALL(model)
    # Unico punto di invio dei parametri a Ollama (T-040, RFC-011 §3.1
    # requisito 7): il profilo del modello (archivio `local_model_profile`)
    # risolto insieme a `roleRules`/`behaviorProfile` (se passati
    # dal chiamante) e `params.temperature` (compatibilita': resta il modo
    # in cui un singolo scambio puo' scavalcare la temperatura del profilo,
    # come livello Behavior Profile del task, requisito 6). `num_ctx` e'
    # sempre esplicito, dal profilo o dal default del contratto.
    task_behavior = dict(agent.get("behaviorProfile") or {})
    explicit_temperature = (agent.get("params") or {}).get("temperature")
    if explicit_temperature is not None:
        task_behavior["temperature"] = float(explicit_temperature)
    fields = local_model_profile.ollama_payload_fields(
        model,
        dest_dir=local_model_profile.DEFAULT_ARCHIVE_DIR,
        role_rules=agent.get("roleRules") or None,
        task_behavior=task_behavior or None,
    )
    payload = {
        "model": model,
        "messages": full,
        "stream": True,
        "options": fields["options"],
    }
    if tools:
        # Punto unico d'invio degli strumenti per Ollama (T-019a, RFC-008 §3):
        # stessa forma `tools` che arriva alla rotta, passata cosi' com'e'.
        payload["tools"] = tools
    for key in ("keep_alive", "format", "think"):
        if key in fields:
            payload[key] = fields[key]
    usage = {}
    tool_calls: list[dict] = []
    with _open(url, payload, {}) as stream:
        for line in stream:
            if cancelled():
                break
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("error"):
                raise ProviderError(str(row["error"]))
            message = row.get("message") or {}
            on_chunk(message.get("content") or "")
            if message.get("tool_calls"):
                # Ollama manda le tool_calls intere in un solo messaggio (mai a
                # frammenti): si accumulano comunque, nel raro caso arrivassero
                # su piu' di un pezzo dello stream.
                tool_calls.extend(_normalize_ollama_tool_calls(message["tool_calls"]))
            if row.get("done"):
                usage = row
    result = {
        "tokensIn": usage.get("prompt_eval_count", 0),
        "tokensOut": usage.get("eval_count", 0),
    }
    if tool_calls:
        result["toolCalls"] = tool_calls
    return result


def _litellm(
    agent: dict, secret: str, system: str, messages: list[dict], on_chunk, cancelled
) -> dict:
    """Un servizio che parla solo litellm: Gemini, Mistral, Groq, xAI e simili.

    litellm conosce gli indirizzi e le forme di decine di servizi, quindi qui
    non c'e' un caso per ciascuno: si passa modello e chiave e si legge lo
    stream. Il pacchetto si carica solo quando serve, come Playwright.
    """
    try:
        import litellm
    except ImportError:
        raise ProviderError(
            "questo servizio passa da litellm, che non e' installato: "
            "`pip install litellm` (oppure `pip install -e '.[llm]'`)"
        ) from None
    provider = agent.get("provider") or ""
    model = agent.get("model") or ""
    name = model if "/" in model else f"{provider}/{model}"
    full = ([{"role": "system", "content": system}] if system else []) + [
        {"role": m.get("role") or "user", "content": text_of(m.get("content"))} for m in messages
    ]
    kwargs = {"model": name, "messages": full, "stream": True}
    if secret:
        kwargs["api_key"] = secret
    if (agent.get("baseUrl") or "").strip():
        kwargs["api_base"] = agent["baseUrl"].strip()
    temperature = (agent.get("params") or {}).get("temperature")
    if temperature is not None:
        kwargs["temperature"] = float(temperature)
    try:
        stream = litellm.completion(**kwargs)
    except Exception as error:  # litellm alza eccezioni molto varie
        status = getattr(error, "status_code", None)
        raise ProviderError(
            f"litellm ({name}): {error}",
            retryable=isinstance(status, int) and transient_status(status),
        ) from None
    usage = {}
    for chunk in stream:
        if cancelled():
            break
        try:
            delta = chunk.choices[0].delta
        except (AttributeError, IndexError):
            continue
        content = getattr(delta, "content", None)
        if content:
            on_chunk(content)
        if getattr(chunk, "usage", None):
            usage = dict(chunk.usage)
    return {
        "tokensIn": usage.get("prompt_tokens", 0),
        "tokensOut": usage.get("completion_tokens", 0),
    }


# ------------------------------------------------------------- terminal


def _kill_tree(process) -> None:
    """Uccide il processo e, su Windows, anche i suoi figli.

    Su Windows il comando gira dentro `cmd /c`, che lancia il vero processo
    come figlio: uccidere solo `cmd` lascerebbe il figlio vivo, con la pipe
    ancora aperta, e il timeout non scattarebbe mai davvero.
    """
    if not sys.platform.startswith("win"):
        try:
            process.kill()
        except OSError:
            pass
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        try:
            process.kill()
        except OSError:
            pass


def _terminal(
    agent: dict,
    secret: str,
    system: str,
    messages: list[dict],
    on_chunk,
    cancelled,
    register,
) -> dict:
    """Any CLI. The prompt goes in on stdin, the reply comes out on stdout.

    A command line has quoting rules that a prompt full of quotes and newlines
    breaks; a pipe has none. `{prompt}` in the arguments is still honoured for
    the tools that insist on an argument.
    """
    params = agent.get("params") or {}
    command = params.get("command") or ""
    if not command:
        raise ProviderError("questo agente non ha un comando: impostalo in `params.command`")
    prompt = _flatten(system, messages)
    if isinstance(command, str):
        # Windows keeps its own quoting rules (and the command later goes
        # through cmd /c); everywhere else POSIX rules are the right ones.
        parts = split_command(command)
    else:
        parts = list(command)
    prompt_in_args = any("{prompt}" in p for p in parts)
    # S16a: Claude Code, Codex, Gemini CLI e Copilot CLI ricevono il prompt solo su stdin
    # e un ambiente minimo, senza chiavi; `{prompt}` resta per gli altri comandi del capo.
    external = external_agent_env.external_cli(parts)
    if external is not None and prompt_in_args:
        raise ProviderError(
            "le CLI degli agenti esterni ricevono il prompt solo su stdin: "
            "togli {prompt} dagli argomenti"
        )
    parts = [p.replace("{prompt}", prompt) for p in parts]
    if external is not None:
        parts = _external_parts(agent, parts, prompt, secret)
    # PG0a: the enclosure picks the working folder (never inside the plancia),
    # runs model-chosen commands in Docker or through the `fuori_recinto` gate
    # (showing the real argv, `cmd /c` included), and adds the Claude Code deny
    # rules. The argv it returns is the one that runs (a string only for a
    # .bat/.cmd passed to cmd.exe with its own quoting).
    try:
        final, cwd, _confined = enclosure.prepare(agent, parts, prompt_in_args)
    except enclosure.Refused as refused:
        raise ProviderError(str(refused)) from None
    if external is not None:
        env = external_agent_env.minimal_environment(cwd)
    else:
        env = enclosure.host_env()
    # S16a: il freno si rilegge subito prima dell'avvio, non solo prima del lavoro.
    stopped = enclosure.halted(agent)
    if stopped:
        raise ProviderError(stopped)
    limit = float(params.get("timeoutSeconds") or TERMINAL_TIMEOUT)
    stream_json = bool(params.get("streamJson"))
    usage = {}
    expired = threading.Event()
    # The deadline cannot be checked between lines: a command that prints
    # nothing would never be looked at again. A watchdog kills it instead, and
    # the read loop ends because the pipe closes.
    # The context manager is what closes stdin, stdout and stderr: without it
    # every reply leaks three file descriptors.
    with subprocess.Popen(
        final,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
        env=env,
    ) as process:
        register(process)
        assert process.stdin is not None
        assert process.stdout is not None
        assert process.stderr is not None

        def expire() -> None:
            expired.set()
            _kill_tree(process)

        watchdog = threading.Timer(limit, expire)
        watchdog.daemon = True
        watchdog.start()
        try:
            try:
                if params.get("promptOnStdin", True):
                    process.stdin.write(prompt)
                process.stdin.close()
            except OSError as error:
                _kill_tree(process)
                raise ProviderError("prompt non consegnato: " + str(error)) from None

            for line in process.stdout:
                if cancelled():
                    break
                if not stream_json:
                    on_chunk(line)
                    continue
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    on_chunk(line + "\n")
                    continue
                usage.update(_absorb_stream_json(row, on_chunk))

            if cancelled():
                _kill_tree(process)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _kill_tree(process)
            code = process.returncode
            stderr_text = "" if code == 0 else (process.stderr.read() or "").strip()
        finally:
            watchdog.cancel()

    if expired.is_set():
        raise ProviderError(f"il comando non ha finito entro {int(limit)}s: fermato")
    if code not in (0, None) and not cancelled():
        reason = stderr_text[:400] or f"il comando e' uscito con {code}"
        if external is not None:
            reason += EXTERNAL_KEYS_HINT
        raise ProviderError(reason)
    return usage


# S16a: un agente `terminal` che lancia Claude Code, Codex, Gemini o Copilot parte senza le
# chiavi dell'ambiente; le passa il driver degli agenti esterni (S16b) in modo chiave API.
EXTERNAL_KEYS_HINT = (
    " (la CLI parte senza le chiavi dell'ambiente, come *_API_KEY o ANTHROPIC_BASE_URL: "
    "accedi con l'abbonamento della CLI oppure usa un agente esterno in modo chiave API)"
)


def _external_parts(agent: dict, parts: list[str], prompt: str, secret: str) -> list[str]:
    """Argomenti ed eseguibile di una CLI esterna, controllati prima del recinto.

    Il recinto chiede l'ok mostrando il comando (registro, evento, webhook): una chiave
    negli argomenti si ferma qui, prima. La CLI parte solo dal suo eseguibile nel PATH,
    mai dietro `npx`, `node`, `cmd` o una shell, che possono prendere il pacchetto da
    `node_modules/.bin` del progetto, e mai dalla cartella di lavoro.
    """
    problem = external_agent_env.argv_problem(parts, prompt, (secret,))
    if problem:
        raise ProviderError(problem)
    runner = external_agent_env.launcher(parts)
    if runner:
        raise ProviderError(
            f"la CLI dell'agente esterno parte dal suo eseguibile installato nel PATH, non "
            f"dal lanciatore «{runner}»: un lanciatore puo' prendere il pacchetto da "
            "node_modules del progetto"
        )
    params = agent.get("params") or {}
    model = enclosure.model_chosen(agent)
    if model and sandbox.available():
        return parts  # nel contenitore l'eseguibile e' quello dell'immagine
    try:
        home = enclosure.choose_cwd(agent, params.get("cwd"), project=not model)
        return [external_agent_env.executable(parts[0], home), *parts[1:]]
    except enclosure.Refused as refused:
        raise ProviderError(str(refused)) from None


def _absorb_stream_json(row: dict, on_chunk) -> dict:
    """The stream-json shape that Claude Code emits, kept out of the main path."""
    kind = row.get("type")
    if kind == "assistant":
        for block in (row.get("message") or {}).get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                on_chunk(block.get("text") or "")
            elif block.get("type") == "tool_use":
                args = block.get("input") or {}
                hint = (
                    args.get("description")
                    or args.get("file_path")
                    or args.get("command")
                    or args.get("pattern")
                    or ""
                )
                on_chunk(
                    "[" + str(block.get("name")) + "] " + str(hint)[:120] + "\n",
                    "trace",
                )
        return {}
    if kind == "result":
        usage = row.get("usage") or {}
        out = {
            "tokensIn": usage.get("input_tokens", 0),
            "tokensOut": usage.get("output_tokens", 0),
            "cacheRead": usage.get("cache_read_input_tokens", 0),
        }
        if isinstance(row.get("total_cost_usd"), (int, float)):
            out["costUsd"] = float(row["total_cost_usd"])
        if row.get("session_id"):
            out["sessionId"] = row["session_id"]
        return out
    return {}


# -------------------------------------------------------------- browser


def _browser(
    agent: dict, secret: str, system: str, messages: list[dict], on_chunk, cancelled
) -> dict:
    """A logged-in web session, driven with Playwright.

    This is the fragile path and it says so: a site redesign breaks the
    selectors, and several services forbid automated use in their terms. It is
    here because an account without an API key has no other road.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ProviderError(
            "agente browser non disponibile: manca Playwright. Installa con"
            " `pip install playwright` e poi `playwright install chromium`."
        ) from None

    params = agent.get("params") or {}
    url = params.get("url") or ""
    input_selector = params.get("inputSelector") or ""
    reply_selector = params.get("replySelector") or ""
    profile = params.get("profileDir") or ""
    if not (url and input_selector and reply_selector and profile):
        raise ProviderError(
            "servono `url`, `inputSelector`, `replySelector` e `profileDir` nei"
            " parametri: profileDir e' la cartella del profilo del browser dove"
            " sei gia' connesso al servizio"
        )

    prompt = _flatten(system, messages)
    with sync_playwright() as play:
        context = play.chromium.launch_persistent_context(
            profile, headless=bool(params.get("headless", False))
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(url, wait_until="domcontentloaded")
        page.fill(input_selector, prompt)
        page.keyboard.press("Enter")
        previous = ""
        for _ in range(int(params.get("waitTicks", 120))):
            if cancelled():
                break
            page.wait_for_timeout(1000)
            blocks = page.query_selector_all(reply_selector)
            if not blocks:
                continue
            current = blocks[-1].inner_text()
            if current != previous:
                on_chunk(current[len(previous) :])
                previous = current
            elif previous:
                break
        context.close()
    # Nessun conteggio: la pagina non dichiara i token, e inventarli sarebbe
    # peggio che lasciarli a zero dichiarato assente.
    return {"tokensIn": 0, "tokensOut": 0, "declared": False}


# ----------------------------------------------------------------- glue


def _flatten(system: str, messages: list[dict]) -> str:
    """The conversation as one block, for destinations that take plain text."""
    parts = [system] if system else []
    for message in messages:
        role = message.get("role")
        who = "Tu" if role == "user" else "Assistente"
        parts.append(who + ": " + text_of(message.get("content") or ""))
    return "\n\n".join(parts).strip()


# I provider con chiamata nativa agli strumenti nel punto unico di invio
# (T-019a, RFC-008 §3 requisito 2): Ollama e i provider compatibili OpenAI
# verificati (DeepSeek, OpenRouter, OpenAI stesso, DeepInfra, Fireworks -
# tutti la stessa forma Chat Completions di `_openai_compat`). `custom` resta
# fuori apposta: un endpoint arbitrario non dichiarato non e' verificato, e
# ammetterlo qui sarebbe il ripiego silenzioso che il requisito vieta. Ogni
# altro provider rifiuta `tools` in modo esplicito.
TOOLS_CAPABLE_PROVIDERS = {
    "ollama",
    "deepseek",
    "openrouter",
    "openai",
    "deepinfra",
    "fireworks",
}


def _outbound_call(call, clean: Callable[[str], str]):
    """Una `tool_call` con gli argomenti filtrati: id, tipo e nome restano."""
    if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
        return call
    function = dict(call["function"])
    if "arguments" in function:
        function["arguments"] = egress.map_strings(function["arguments"], clean)
    return {**call, "function": function}


def _outbound_messages(messages: list[dict] | None, clean: Callable[[str], str]) -> list[dict]:
    """Una copia dei messaggi col contenuto filtrato (PG0b-2b): ruoli, id delle
    chiamate, nomi degli strumenti e immagini restano com'erano."""
    out = []
    for message in messages or []:
        if not isinstance(message, dict):
            out.append(message)
            continue
        row = dict(message)
        if row.get("content") is not None:
            row["content"] = egress.map_strings(row["content"], clean, skip=("image",))
        if row.get("tool_calls"):
            row["tool_calls"] = [_outbound_call(c, clean) for c in row["tool_calls"]]
        out.append(row)
    return out


def run(
    agent: dict,
    secret: str,
    system: str,
    messages: list[dict],
    on_chunk,
    cancelled=lambda: False,
    register=lambda _p: None,
    tools: list[dict] | None = None,
) -> dict:
    """Sends one exchange to one agent. Raises ProviderError with a readable why."""
    kind = agent.get("kind") or "api"
    dest = f"provider {agent.get('provider') or kind}"
    try:
        # Criterio 28: esce il contenuto filtrato; la chiave del provider no (gli e' dovuta).
        system = egress.outbound(system, dest)
        messages = _outbound_messages(messages, lambda text: egress.outbound(text, dest))
    except egress.EgressError as error:
        raise ProviderError(str(error)) from None
    if tools and kind != "api":
        raise ProviderError(f"strumenti non supportati: l'agente '{kind}' non e' un provider API")
    if kind == "terminal":
        return _terminal(agent, secret, system, messages, on_chunk, cancelled, register)
    if kind == "browser":
        return _browser(agent, secret, system, messages, on_chunk, cancelled)
    provider = agent.get("provider") or ""
    if tools and provider not in TOOLS_CAPABLE_PROVIDERS:
        raise ProviderError(
            f"strumenti non supportati dal provider '{provider or 'sconosciuto'}': "
            "chiamata nativa disponibile solo per Ollama e i provider compatibili OpenAI"
        )
    if provider == "anthropic":
        return _anthropic(agent, secret, system, messages, on_chunk, cancelled)
    if provider == "ollama":
        return _ollama(agent, secret, system, messages, on_chunk, cancelled, tools=tools)
    if provider in LITELLM_PROVIDERS:
        return _litellm(agent, secret, system, messages, on_chunk, cancelled)
    return _openai_compat(agent, secret, system, messages, on_chunk, cancelled, tools=tools)


def installed_models(base: str = "") -> list[str]:
    """The models Ollama actually has on this machine. Empty when it is off."""
    return [str(m.get("name")) for m in installed_models_detailed(base) if m.get("name")]


def installed_models_detailed(base: str = "") -> list[dict]:
    """I modelli Ollama installati con le informazioni grezze di `/api/tags`
    (nome e dimensione in byte), per chi deve costruirci un catalogo (T-011a).
    Vuota se Ollama e' spento o irraggiungibile: non e' un errore, e' un fatto.
    """
    url = (base or DEFAULT_BASE["ollama"]).rstrip("/") + "/api/tags"
    try:
        data = httpx.get(url, timeout=3).json()
        return [m for m in data.get("models") or [] if m.get("name")]
    except Exception:  # noqa: BLE001 - spento e' una risposta valida
        return []


def ollama_quick_test(
    profile_id: str,
    prompt: str = "",
    dest_dir=local_model_profile.DEFAULT_ARCHIVE_DIR,
    base: str = "",
) -> dict:
    """«Prova rapida» (T-041, RFC-011 §6): un prompt breve al modello del
    profilo, con i parametri risolti dal profilo stesso (stesso punto unico
    di invio di `_ollama`, `ollama_payload_fields`). Ritorna risposta, tempo
    e token letti/generati (`prompt_eval_count`/`eval_count`). Se Ollama non
    risponde, alza `ProviderError` (la rotta la traduce in 503): mai un
    crash, mai un 200 con una risposta inventata.
    """
    profile = local_model_profile.get_profile(profile_id, dest_dir)
    if profile is None:
        raise ProviderError(f"profilo sconosciuto: {profile_id}")
    model = profile.get("ollama_tag") or ""
    if not model:
        raise ProviderError(f"il profilo '{profile_id}' non ha un ollama_tag")
    prompt_text = prompt.strip() or "Rispondi con una sola breve frase: sei operativo?"
    try:
        prompt_text = egress.outbound(prompt_text, "ollama")
    except egress.EgressError as error:
        raise ProviderError(str(error)) from None
    fields = local_model_profile.ollama_payload_fields(model, dest_dir=dest_dir)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt_text}],
        "stream": True,
        "options": fields["options"],
    }
    for key in ("keep_alive", "format", "think"):
        if key in fields:
            payload[key] = fields[key]
    url = (base or DEFAULT_BASE["ollama"]).rstrip("/") + "/api/chat"
    start = time.monotonic()
    parts: list[str] = []
    usage: dict = {}
    with _open(url, payload, {}) as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("error"):
                raise ProviderError(str(row["error"]))
            parts.append((row.get("message") or {}).get("content") or "")
            if row.get("done"):
                usage = row
    return {
        "model": model,
        "response": "".join(parts),
        "elapsedMs": round((time.monotonic() - start) * 1000),
        "tokensIn": usage.get("prompt_eval_count", 0),
        "tokensOut": usage.get("eval_count", 0),
    }


def models_menu(store) -> list[str]:
    """Le righe del menu modelli, per chi deve sceglierli (il capo, il router).

    Una riga per ogni provider con chiave, con accanto a ogni modello il
    prezzo, la fascia e il rating Elo. E' la stessa fonte per il capo e per
    il router: il menu non si duplica e non invecchia in due posti diversi.
    """
    lines: list[str] = []
    by_provider: dict[str, list[dict]] = {}
    for row in store.credentials():
        by_provider.setdefault(row["provider"], []).append(row)
    elo: dict[tuple[str, str], dict] = {}
    for row in store.ratings("model"):
        if row.get("matches"):
            elo[(row["provider"], row["model"])] = row
    for provider, keys in by_provider.items():
        catalogue = CATALOG.get(provider) or []
        guide = MODEL_GUIDE.get(provider) or {}
        models = []
        for model in catalogue:
            parts = [model]
            rate = pricing.rates(provider, model)
            if rate:
                parts.append(f"in ${rate['in']:.2f}/M · out ${rate['out']:.2f}/M")
            note = guide.get(model)
            if note:
                parts.append(note)
            rated = elo.get((provider, model))
            if rated:
                parts.append(f"elo {rated['rating']:.0f} su {rated['matches']} incontri")
            models.append("[" + " | ".join(parts) + "]")
        lines.append(
            f"- {provider}: chiavi "
            + ", ".join(f"id {k['id']} ({k['label']}, termina in {k['hint']})" for k in keys)
            + (
                " · modelli: " + ", ".join(models)
                if models
                else " · modello a tua scelta, la chiave non lo impone"
            )
        )
    local = installed_models()
    if local:
        lines.append("- ollama (in locale, nessuna chiave): modelli installati " + ", ".join(local))
    return lines


def credential_for(store, provider: str) -> str:
    """L'id della chiave del vault per `provider` - lo stesso modo in cui la
    ottiene ogni agente esistente (`store.credentials()`, filtrate per
    provider, la prima trovata: nessuna euristica di preferenza, coerente con
    `router.resolve_model`). Stringa vuota se nessuna chiave e' collegata, o
    se il provider non ne richiede una (`ollama`)."""
    if provider == "ollama":
        return ""
    for row in store.credentials():
        if row["provider"] == provider:
            return row["id"]
    return ""


def probe(agent: dict, secret: str) -> tuple[bool, str]:
    """Can this agent be used right now? Answers with the reason when not."""
    kind = agent.get("kind") or "api"
    if kind == "terminal":
        command = (agent.get("params") or {}).get("command")
        return (bool(command), "" if command else "manca `command` nei parametri")
    if kind == "browser":
        try:
            import playwright  # noqa: F401
        except ImportError:
            return False, "Playwright non installato (pip install playwright)"
        params = agent.get("params") or {}
        missing = [
            k for k in ("url", "inputSelector", "replySelector", "profileDir") if not params.get(k)
        ]
        return (
            not missing,
            "parametri mancanti: " + ", ".join(missing) if missing else "",
        )
    provider = agent.get("provider") or ""
    if provider == "ollama":
        return True, ""
    if provider in LITELLM_PROVIDERS:
        try:
            import litellm  # noqa: F401
        except ImportError:
            return False, "litellm non installato (pip install litellm)"
    if not secret:
        return False, "nessuna chiave collegata"
    if not agent.get("model"):
        return False, "nessun modello indicato"
    return True, ""
