"""How a message actually reaches an agent, whatever the agent is.

Four kinds are built in and one is optional:

    api/anthropic      Claude, native Messages API with streaming
    api/openai-compat  DeepSeek, OpenRouter, and anything speaking the same shape
    api/ollama         the models on this machine, free
    terminal           any command line: the prompt goes in on stdin
    browser            a logged-in web session, and only if Playwright is present

Every one of them answers the same way: it calls on_chunk(text) as the reply
arrives and returns what it knows about the cost. A provider never invents a
number - a field the API did not send stays absent, so the page can say "not
declared" instead of showing a confident zero.

Standard library only. The optional browser path imports Playwright lazily and
says exactly what to install when it is missing.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
import urllib.error
import urllib.request

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_BASE = {
    "deepseek": "https://api.deepseek.com",
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "ollama": "http://localhost:11434",
}

TIMEOUT = 300.0


class ProviderError(RuntimeError):
    """Something the operator has to read: a key, a model, a service."""


def _open(url: str, payload: dict, headers: dict):
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        return urllib.request.urlopen(request, timeout=TIMEOUT)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:400]
        raise ProviderError(f"HTTP {error.code} da {url}: {detail}") from None
    except urllib.error.URLError as error:
        raise ProviderError(f"{url} non raggiungibile: {error.reason}") from None


def _sse_lines(stream):
    for raw in stream:
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("data:"):
            yield line[5:].strip()


# ------------------------------------------------------------------ api

def _anthropic(agent: dict, secret: str, system: str, messages: list[dict],
               on_chunk, cancelled) -> dict:
    if not secret:
        raise ProviderError("nessuna chiave collegata a questo agente")
    payload = {
        "model": agent.get("model") or "claude-sonnet-5",
        "max_tokens": int((agent.get("params") or {}).get("maxTokens", 4096)),
        "stream": True,
        "messages": messages,
    }
    if system:
        payload["system"] = system
    temperature = (agent.get("params") or {}).get("temperature")
    if temperature is not None:
        payload["temperature"] = float(temperature)
    base = agent.get("baseUrl") or ""
    url = (base.rstrip("/") + "/v1/messages") if base else ANTHROPIC_URL
    usage = {}
    with _open(url, payload, {"x-api-key": secret,
                              "anthropic-version": ANTHROPIC_VERSION}) as stream:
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
        "tokensIn": usage.get("input_tokens", 0),
        "tokensOut": usage.get("output_tokens", 0),
        "cacheRead": usage.get("cache_read_input_tokens", 0),
    }


def _openai_compat(agent: dict, secret: str, system: str, messages: list[dict],
                   on_chunk, cancelled) -> dict:
    provider = agent.get("provider") or "openai"
    base = agent.get("baseUrl") or DEFAULT_BASE.get(provider) or DEFAULT_BASE["openai"]
    url = base.rstrip("/") + "/chat/completions"
    full = ([{"role": "system", "content": system}] if system else []) + messages
    payload = {
        "model": agent.get("model") or "",
        "messages": full,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    temperature = (agent.get("params") or {}).get("temperature")
    if temperature is not None:
        payload["temperature"] = float(temperature)
    headers = {"Authorization": "Bearer " + secret} if secret else {}
    if provider == "openrouter":
        # OpenRouter asks callers to identify themselves; it also shows the name
        # in the account's activity page, which is useful when several agents
        # share one key.
        headers["X-Title"] = "AgentHub"
    usage = {}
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
    result = {
        "tokensIn": usage.get("prompt_tokens", 0),
        "tokensOut": usage.get("completion_tokens", 0),
    }
    if isinstance(usage.get("cost"), (int, float)):     # OpenRouter dichiara il costo
        result["costUsd"] = float(usage["cost"])
    return result


def _ollama(agent: dict, secret: str, system: str, messages: list[dict],
            on_chunk, cancelled) -> dict:
    base = agent.get("baseUrl") or DEFAULT_BASE["ollama"]
    url = base.rstrip("/") + "/api/chat"
    full = ([{"role": "system", "content": system}] if system else []) + messages
    payload = {
        "model": agent.get("model") or "",
        "messages": full,
        "stream": True,
        "options": {"temperature": float((agent.get("params") or {}).get("temperature", 0.2))},
    }
    usage = {}
    with _open(url, payload, {}) as stream:
        for raw in stream:
            if cancelled():
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("error"):
                raise ProviderError(str(row["error"]))
            on_chunk((row.get("message") or {}).get("content") or "")
            if row.get("done"):
                usage = row
    return {
        "tokensIn": usage.get("prompt_eval_count", 0),
        "tokensOut": usage.get("eval_count", 0),
    }


# ------------------------------------------------------------- terminal

def _terminal(agent: dict, secret: str, system: str, messages: list[dict],
              on_chunk, cancelled, register) -> dict:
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
    parts = shlex.split(command, posix=False) if isinstance(command, str) else list(command)
    parts = [p.replace("{prompt}", prompt) for p in parts]
    if sys.platform.startswith("win"):
        # CreateProcess cannot run a .cmd or .bat on its own; cmd /c can.
        parts = ["cmd", "/c"] + parts
    process = subprocess.Popen(
        parts, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", cwd=params.get("cwd") or None)
    register(process)
    try:
        if params.get("promptOnStdin", True):
            process.stdin.write(prompt)
        process.stdin.close()
    except OSError as error:
        raise ProviderError("prompt non consegnato: " + str(error)) from None

    stream_json = bool(params.get("streamJson"))
    usage = {}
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
    process.wait()
    if process.returncode != 0 and not cancelled():
        error = (process.stderr.read() or "").strip()
        raise ProviderError(error[:400] or f"il comando e' uscito con {process.returncode}")
    return usage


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
                hint = (args.get("description") or args.get("file_path")
                        or args.get("command") or args.get("pattern") or "")
                on_chunk("[" + str(block.get("name")) + "] " + str(hint)[:120] + "\n", "trace")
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

def _browser(agent: dict, secret: str, system: str, messages: list[dict],
             on_chunk, cancelled) -> dict:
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
            " sei gia' connesso al servizio")

    prompt = _flatten(system, messages)
    with sync_playwright() as play:
        context = play.chromium.launch_persistent_context(
            profile, headless=bool(params.get("headless", False)))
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
                on_chunk(current[len(previous):])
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
    parts = ([system] if system else [])
    for message in messages:
        role = message.get("role")
        who = "Tu" if role == "user" else "Assistente"
        parts.append(who + ": " + (message.get("content") or ""))
    return "\n\n".join(parts).strip()


def run(agent: dict, secret: str, system: str, messages: list[dict],
        on_chunk, cancelled=lambda: False, register=lambda _p: None) -> dict:
    """Sends one exchange to one agent. Raises ProviderError with a readable why."""
    kind = agent.get("kind") or "api"
    if kind == "terminal":
        return _terminal(agent, secret, system, messages, on_chunk, cancelled, register)
    if kind == "browser":
        return _browser(agent, secret, system, messages, on_chunk, cancelled)
    provider = agent.get("provider") or ""
    if provider == "anthropic":
        return _anthropic(agent, secret, system, messages, on_chunk, cancelled)
    if provider == "ollama":
        return _ollama(agent, secret, system, messages, on_chunk, cancelled)
    return _openai_compat(agent, secret, system, messages, on_chunk, cancelled)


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
        missing = [k for k in ("url", "inputSelector", "replySelector", "profileDir")
                   if not params.get(k)]
        return (not missing, "parametri mancanti: " + ", ".join(missing) if missing else "")
    provider = agent.get("provider") or ""
    if provider == "ollama":
        return True, ""
    if not secret:
        return False, "nessuna chiave collegata"
    if not agent.get("model"):
        return False, "nessun modello indicato"
    return True, ""
