"""Il dialogo vocale: la macchina a stati di un turno.

Stati: idle → listening → thinking → speaking → (di nuovo listening/idle).
Comandi: barge-in, stop, pausa, resume, silenzioso.

Invariante: un enunciato interrotto non riparte da solo. Ogni enunciato ha un
id; se il parlato viene interrotto (barge-in) o già processato, l'id viene
segnato, così una ripetizione dello stesso enunciato non ripete il tool call.
"""

from __future__ import annotations

from enum import Enum


class VoiceState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    PAUSED = "paused"
    SILENT = "silent"


class VoiceSession:
    """Lo stato di un dialogo vocale, senza microfoni: solo transizioni e dedup."""

    def __init__(self) -> None:
        self.state = VoiceState.IDLE
        self._interrupted: set[str] = set()
        self._processed: set[str] = set()

    # -- transizioni ----------------------------------------------------

    def start_listening(self) -> VoiceState:
        if self.state is VoiceState.SILENT:
            return self.state  # in silenzioso non si ascolta
        self.state = VoiceState.LISTENING
        return self.state

    def heard(self) -> VoiceState:
        if self.state is not VoiceState.LISTENING:
            raise RuntimeError("non sto ascoltando")
        self.state = VoiceState.THINKING
        return self.state

    def start_speaking(self) -> VoiceState:
        if self.state not in (VoiceState.THINKING, VoiceState.PAUSED):
            raise RuntimeError("non posso parlare ora")
        self.state = VoiceState.SPEAKING
        return self.state

    def finished_speaking(self) -> VoiceState:
        if self.state is not VoiceState.SPEAKING:
            raise RuntimeError("non sto parlando")
        self.state = VoiceState.IDLE
        return self.state

    def barge_in(self, utterance_id: str) -> VoiceState:
        """L'utente interrompe: si smette di parlare e si segna l'enunciato."""
        self._interrupted.add(utterance_id)
        self.state = VoiceState.LISTENING
        return self.state

    def stop(self) -> VoiceState:
        self.state = VoiceState.IDLE
        return self.state

    def pause(self) -> VoiceState:
        if self.state is not VoiceState.SPEAKING:
            raise RuntimeError("posso mettere in pausa solo mentre parlo")
        self.state = VoiceState.PAUSED
        return self.state

    def resume(self) -> VoiceState:
        if self.state is not VoiceState.PAUSED:
            raise RuntimeError("posso riprendere solo da pausa")
        self.state = VoiceState.SPEAKING
        return self.state

    def mute(self) -> VoiceState:
        self.state = VoiceState.SILENT
        return self.state

    def unmute(self) -> VoiceState:
        self.state = VoiceState.IDLE
        return self.state

    # -- dedup / idempotenza ---------------------------------------------

    def was_interrupted(self, utterance_id: str) -> bool:
        return utterance_id in self._interrupted

    def mark_processed(self, utterance_id: str) -> None:
        self._processed.add(utterance_id)

    def should_act(self, utterance_id: str) -> bool:
        """L'enunciato va eseguito? No se interrotto o già processato."""
        return (
            not self.was_interrupted(utterance_id)
            and utterance_id not in self._processed
        )
