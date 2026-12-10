"""Canali esterni: il bot Telegram che riporta la plancia sul telefono.

Un bot che fa da portavoce: chi scrive al bot parla con l'agente scelto, e la
risposta torna come messaggio. Niente di piu', niente di meno: un filo in piu'
verso la stessa plancia, per quando non si e' davanti al computer.

Il bot vive in un thread tutto suo e fa long-polling su getUpdates: nessuna
porta aperta in ingresso, nessun webhook da configurare. Se il token o l'agente
non sono impostati, il thread aspetta e riprova: si puo' configurarli dalla
pagina senza riavviare niente.
"""

from __future__ import annotations

import threading
import time

import httpx

from . import egress

API = "https://api.telegram.org"
POLL_SECONDS = 3.0  # pausa fra un giro e l'altro
MAX_TEXT = 4000  # Telegram accetta messaggi fino a 4096 caratteri
REPLY_TIMEOUT = 180.0  # quanto si aspetta una risposta prima di arrendersi


class Telegram:
    """Un giro di getUpdates dietro l'altro, in un thread tutto suo."""

    def __init__(self, store, hub) -> None:
        self.store = store
        self.hub = hub
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._offset = 0

    def token(self) -> str:
        return (self.store.setting("telegram_token") or "").strip()

    def target_agent(self) -> str:
        return (self.store.setting("telegram_agent") or "").strip()

    def configured(self) -> bool:
        return bool(self.token() and self.target_agent())

    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> bool:
        """Avvia il thread. Se non c'e' configurazione, aspetta e riprova."""
        if self.running():
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def _call(self, method: str, params: dict) -> dict:
        url = f"{API}/bot{self.token()}/{method}"
        try:
            # criterio 28: esce il testo filtrato; il token nell'indirizzo e' del bot
            params = egress.map_strings(
                params, lambda t: egress.outbound(t, "telegram"), skip=("chat_id",)
            )
        except egress.EgressError:
            return {}  # niente invio senza filtro; il giro successivo riprova
        if isinstance(params.get("text"), str):
            # si taglia dopo il filtro: un segreto tagliato a meta' non lo riconoscerebbe
            params["text"] = params["text"][:MAX_TEXT]
        try:
            response = httpx.post(url, json=params, timeout=25)
            if response.status_code == 200:
                return response.json()
        except httpx.HTTPError:
            pass
        return {}

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self.configured():
                self._stop.wait(POLL_SECONDS)
                continue
            updates = self._call("getUpdates", {"offset": self._offset, "timeout": 20})
            for update in updates.get("result", []):
                self._offset = update["update_id"] + 1
                self._handle(update)
            self._stop.wait(POLL_SECONDS)

    def _handle(self, update: dict) -> None:
        message = update.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        text = (message.get("text") or "").strip()
        if not chat_id or not text:
            return
        answer = self._reply(text)
        if answer:
            self._call("sendMessage", {"chat_id": chat_id, "text": answer})

    def _resolve(self) -> dict | None:
        wanted = self.target_agent()
        agent = self.store.agent(wanted)
        if agent:
            return agent
        for candidate in self.store.agents():
            if candidate["name"].lower() == wanted.lower():
                return candidate
        return None

    def _reply(self, text: str) -> str:
        agent = self._resolve()
        if not agent:
            return (
                "Non so a quale agente girare: imposta «telegram_agent» con"
                " l'id o il nome di un agente nella pagina."
            )
        thread = "agent:" + agent["id"]
        seen = {m["id"] for m in self.store.messages(thread)}
        result = self.hub.say_to_agent(agent["id"], text)
        if result.get("error"):
            return str(result["error"])
        deadline = time.time() + REPLY_TIMEOUT
        while time.time() < deadline:
            time.sleep(0.6)
            for message in self.store.messages(thread):
                if message["role"] == "agent" and message["id"] not in seen:
                    return message["text"]
        return "Nessuna risposta (tempo scaduto)."
