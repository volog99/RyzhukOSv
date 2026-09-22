"""Text-to-speech: legge i messaggi ad alta voce, con la voce di Windows.

Niente servizi esterni e niente chiavi: su Windows si usa SAPI5 tramite
pywin32, che e' la voce di sistema. La lettura parte in sottofondo e non
blocca la pagina; su altre piattaforme (o senza pywin32) il pulsante «parla»
semplicemente non compare.
"""

from __future__ import annotations

import sys
import threading

MAX_CHARS = 2000        # oltre, un messaggio non e' piu' una lettura: e' una conferenza


def available() -> bool:
    """La voce di sistema c'e' e si puo' usare qui."""
    if not sys.platform.startswith("win"):
        return False
    try:
        import win32com.client  # noqa: F401
        return True
    except ImportError:
        return False


def speak(text: str) -> dict:
    """Legge il testo ad alta voce. Torna subito: la voce va in sottofondo."""
    text = (text or "").strip()
    if not text:
        return {"error": "niente da leggere"}
    if not available():
        return {"error": "voce non disponibile: serve Windows con pywin32"}
    threading.Thread(target=_speak_sync, args=(text[:MAX_CHARS],),
                     daemon=True).start()
    return {"ok": True}


def _speak_sync(text: str) -> None:
    # COM vuole essere inizializzato nel filo che lo usa; qui e' quello nuovo.
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        voice.Speak(text)
    except Exception:                            # noqa: BLE001 - la voce non ferma il lavoro
        pass
    finally:
        pythoncom.CoUninitialize()
