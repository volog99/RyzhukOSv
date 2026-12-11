# Adattato da claude-agent-sdk-python/src/claude_agent_sdk/_internal/message_parser.py
# (MIT, commit 57b4e4bec917aa2f040e0c4d904b121759abe55e): solo la lettura delle righe
# `assistant`, `user`, `system`, `result`, `stream_event` e `rate_limit_event`, senza le classi.
"""Le righe stream-json di Claude Code, lette una alla volta (S16b).

Differenze dall'originale:
- un tipo sconosciuto non si salta in silenzio (`message_parser.py:400`): si segnala una volta,
  sul canale `trace`, e resta in `unknown`;
- una riga malformata (campo mancante, contenuto non lista) non ferma la lettura: si segnala;
- la spesa si conta mentre la CLI lavora, non solo alla riga `result`: l'uso di ogni messaggio
  `assistant` (contato una volta per id) da' una stima, e vale la piu' alta fra stima e costo
  dichiarato. E' quella che ferma la CLI quando la riserva finisce.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Sequence
from typing import Any

from . import cost_governor, external_agent_env, pricing

Emit = Callable[..., None]

_KNOWN = {"assistant", "user", "system", "result", "stream_event", "rate_limit_event"}
_HINT_KEYS = ("description", "file_path", "command", "pattern", "url")


def _number(value: object) -> int:
    return int(value) if isinstance(value, (int, float)) and value > 0 else 0


class StreamReader:
    """Lo stato di una corsa: testo per la chat, uso, costo, sessione, tipi sconosciuti."""

    def __init__(self, provider: str = "anthropic", secrets: Sequence[str] = ()) -> None:
        self.provider = provider
        # i valori da coprire prima di ogni taglio (traccia, errore): un segreto tagliato a
        # meta' non lo riconosce piu' nessuno dopo
        self._secrets = external_agent_env.known_secrets(secrets)
        self.model = ""
        self.session_id = ""
        self.declared_cost = 0.0
        self.result_error = ""
        self.finished = False
        self.unknown: list[str] = []
        self._by_message: dict[str, dict] = {}
        self._final_usage: dict | None = None
        # la sentinella legge la spesa mentre il filo principale aggiunge messaggi
        self._lock = threading.RLock()

    # -- uso e costo -----------------------------------------------------

    def usage(self) -> dict:
        """L'uso nella forma di `providers` (tokensIn comprende la cache letta e scritta)."""
        with self._lock:
            final = self._final_usage
            rows = [final] if final is not None else list(self._by_message.values())
        fresh = cache_read = cache_write = out = 0
        for row in rows:
            fresh += _number(row.get("input_tokens"))
            cache_read += _number(row.get("cache_read_input_tokens"))
            cache_write += _number(row.get("cache_creation_input_tokens"))
            out += _number(row.get("output_tokens"))
        usage: dict[str, Any] = {
            "tokensIn": fresh + cache_read + cache_write,
            "tokensOut": out,
            "cacheRead": cache_read,
            "cacheWrite": cache_write,
        }
        if self.session_id:
            usage["sessionId"] = self.session_id
        return usage

    def spent_usd(self) -> float:
        """La spesa fin qui: la piu' alta fra dichiarata e stimata (prezzo ignoto: pessimistica)."""
        usage = self.usage()
        estimate, source = pricing.cost(usage, self.provider, self.model)
        if source == "sconosciuto" and (usage["tokensIn"] or usage["tokensOut"]):
            estimate = cost_governor.pessimistic_cost_usd(usage)
        return max(self.declared_cost, float(estimate or 0))

    # -- righe -----------------------------------------------------------

    def feed_line(self, line: str, emit: Emit) -> None:
        """Una riga dell'uscita: JSON di Claude Code, oppure testo semplice che passa com'e'."""
        text = (line or "").strip()
        if not text:
            return
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            emit(text + "\n")
            return
        if not isinstance(data, dict):
            emit(text + "\n")
            return
        self.feed(data, emit)

    def feed(self, data: dict, emit: Emit) -> None:
        kind = str(data.get("type") or "")
        if data.get("session_id") and not self.session_id:
            self.session_id = str(data["session_id"])
        try:
            if kind == "assistant":
                self._assistant(data, emit)
            elif kind == "result":
                self._result(data)
            elif kind not in _KNOWN:
                self._unknown(kind or "(senza tipo)", emit)
        except (KeyError, TypeError, AttributeError, ValueError):
            emit(f"[riga {kind or 'senza tipo'} non leggibile: saltata]\n", "trace")

    def _cut(self, text: str, size: int) -> str:
        """Prima si coprono i segreti noti, poi si taglia."""
        return external_agent_env.mask_known(text, self._secrets)[:size]

    def _unknown(self, kind: str, emit: Emit) -> None:
        if kind in self.unknown:
            return
        self.unknown.append(kind)
        emit(
            f"[riga di tipo sconosciuto «{self._cut(kind, 40)}»: la CLI e' piu' nuova del "
            "driver]\n",
            "trace",
        )

    def _assistant(self, data: dict, emit: Emit) -> None:
        message = data["message"]
        content = message["content"]
        if not isinstance(content, list):
            raise TypeError("contenuto non lista")
        if message.get("model"):
            self.model = str(message["model"])
        usage = message.get("usage")
        if isinstance(usage, dict):
            with self._lock:
                key = str(message.get("id") or f"senza-id-{len(self._by_message)}")
                self._by_message[key] = dict(usage)
        for block in content:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text":
                emit(str(block.get("text") or ""))
            elif kind in ("tool_use", "server_tool_use"):
                raw = block.get("input")
                args: dict = raw if isinstance(raw, dict) else {}
                hint = next((args[k] for k in _HINT_KEYS if args.get(k)), "")
                name = self._cut(str(block.get("name")), 80)
                emit(f"[{name}] {self._cut(str(hint), 120)}\n", "trace")

    def _result(self, data: dict) -> None:
        self.finished = True
        cost = data.get("total_cost_usd")
        if isinstance(cost, (int, float)) and cost > 0:
            self.declared_cost = max(self.declared_cost, float(cost))
        if isinstance(data.get("usage"), dict):
            with self._lock:
                self._final_usage = dict(data["usage"])
        if data.get("is_error"):
            self.result_error = self._cut(
                str(data.get("result") or data.get("subtype") or "errore"), 400
            )
