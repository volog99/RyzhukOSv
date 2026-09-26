"""Il runtime vocale: il ciclo continuo ascolta → ragiona → parla.

Il runtime tiene insieme la macchina a stati (`voice.VoiceSession`), lo STT, il
TTS e l'assistente (funzione che risponde a un testo). `step()` fa un giro
completo ed e' sincrono, cosi' si puo' testare senza fili; `start()`/`_loop()`
fanno girare il ciclo in un filo daemon.

Invariante: un enunciato interrotto o gia' processato non riparte (dedup via
`utteranceId`), cosi' il barge-in non duplica il tool call.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from ryzhuk_os.voice import VoiceSession, VoiceState


class VoiceRuntime:
    def __init__(
        self,
        listen: Callable[[], dict],
        speak: Callable[[str], None],
        respond: Callable[[str], str],
        greeting: str = "",
    ) -> None:
        self.session = VoiceSession()
        self._listen = listen  # () -> {"text", "utteranceId"} | {"error"}
        self._speak = speak  # (str) -> None
        self._respond = respond  # (str) -> str
        self.greeting = greeting
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def state(self) -> VoiceState:
        return self.session.state

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.session.stop()
        self._stop.set()

    def pause(self) -> None:
        self.session.pause()

    def resume(self) -> None:
        self.session.resume()

    def mute(self) -> None:
        self.session.mute()

    def unmute(self) -> None:
        self.session.unmute()

    def barge_in(self, utterance_id: str) -> None:
        self.session.barge_in(utterance_id)

    def step(self) -> str | None:
        """Un giro: ascolta, risponde, parla. Ritorna la risposta o None."""
        if self.session.state is VoiceState.SILENT:
            return None
        self.session.start_listening()
        result = self._listen()
        if not isinstance(result, dict) or result.get("error"):
            return None
        text = (result.get("text") or "").strip()
        if not text:
            return None
        utterance_id = str(result.get("utteranceId") or text)
        self.session.heard()
        if not self.session.should_act(utterance_id):
            return None  # interrotto o già processato: nessun tool call ripetuto
        reply = self._respond(text)
        self.session.mark_processed(utterance_id)
        self.session.start_speaking()
        self._speak(reply)
        self.session.finished_speaking()
        return reply

    def _loop(self) -> None:
        if self.greeting:
            self._speak(self.greeting)
        while not self._stop.is_set():
            self.step()
            if self.session.state is VoiceState.SILENT:
                time.sleep(0.05)
