"""Arbitro dell'input umano e del secure desktop (Task 4).

Due responsabilità, entrambe deterministiche e iniettabili per i test:

1. Rilevare l'attività umana (mouse/tastiera fisici): quando un essere umano
   muove il mouse o digita, l'agente si mette in pausa immediatamente e la UI
   mostra chi detiene il controllo.
2. Rilevare il secure desktop (UAC): quando il sistema chiede elevazione su un
   desktop separato, l'automazione si ferma e chiede al proprietario di agire
   di persona. Non si aggira UAC né secure desktop.
"""

from __future__ import annotations

import threading


class HumanArbiter:
    """Chi comanda adesso: l'umano o l'agente. L'umano vince sempre."""

    def __init__(self, human_detector=None, secure_detector=None):
        self._human_detector = human_detector or (lambda: False)
        self._secure_detector = secure_detector or (lambda: False)
        self._paused = threading.Event()
        self._holder = "agent"
        self._lock = threading.Lock()

    # -- sensori ---------------------------------------------------------

    def human_input_detected(self) -> bool:
        return bool(self._human_detector())

    def secure_desktop_active(self) -> bool:
        return bool(self._secure_detector())

    # -- controllo -------------------------------------------------------

    @property
    def holder(self) -> str:
        """`human` se l'umano controlla, `agent` altrimenti, `uac` in elevazione."""
        with self._lock:
            return self._holder

    def pause_for_human(self, reason: str = "input umano") -> None:
        """Mette in pausa l'agente e passa il controllo all'umano."""
        with self._lock:
            self._holder = "human"
        self._paused.set()

    def pause_for_secure_desktop(self) -> None:
        """Pausa per elevazione UAC/secure desktop: serve il proprietario."""
        with self._lock:
            self._holder = "uac"
        self._paused.set()

    def resume(self) -> None:
        """L'agente riprende solo se non c'è né umano né secure desktop attivi."""
        if self.human_input_detected():
            return
        if self.secure_desktop_active():
            return
        with self._lock:
            self._holder = "agent"
        self._paused.clear()

    def is_paused(self) -> bool:
        return self._paused.is_set()

    def should_preempt(self) -> bool:
        """Vero quando l'agente deve fermarsi ORA: umano o UAC in corso."""
        if self.human_input_detected():
            self.pause_for_human()
            return True
        if self.secure_desktop_active():
            self.pause_for_secure_desktop()
            return True
        return False
