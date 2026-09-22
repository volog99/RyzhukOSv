"""Speech-to-text: la voce diventa testo, con il riconoscimento di Windows.

Come la lettura (tts.py), niente servizi esterni e niente chiavi: su Windows si
usa SAPI5. Il riconoscimento ha bisogno di un microfono e di una lingua
installata; su altre piattaforme (o senza pywin32) il pulsante «dettatura»
semplicemente non compare.
"""

from __future__ import annotations

import sys
import time


def available() -> bool:
    """Il riconoscimento c'e' e si puo' usare qui."""
    if not sys.platform.startswith("win"):
        return False
    try:
        import win32com.client  # noqa: F401
        return True
    except ImportError:
        return False


def listen(timeout: float = 8.0) -> dict:
    """Ascolta una frase e la restituisce. Blocca fino al timeout."""
    if not available():
        return {"error": "riconoscimento non disponibile: serve Windows con pywin32"}
    try:
        text = _listen_sapi(float(timeout) or 8.0)
    except Exception as error:                 # noqa: BLE001 - la voce non ferma il lavoro
        return {"error": str(error)}
    return {"text": text or ""}


def _listen_sapi(timeout: float) -> str:
    import pythoncom
    import win32com.client

    class _Handler:
        def __init__(self) -> None:
            self.text = ""

        def OnRecognition(self, _stream, _position, _type, result) -> None:
            try:
                self.text = result.PhraseInfo.GetText()
            except Exception:                  # noqa: BLE001
                pass

    pythoncom.CoInitialize()
    try:
        recognizer = win32com.client.Dispatch("SAPI.SpInProcRecognizer")
        context = recognizer.CreateRecoContext()
        handler = _Handler()
        win32com.client.WithEvents(context, handler)
        grammar = context.CreateGrammar()
        grammar.DictationSetState(1)
        deadline = time.time() + timeout
        while time.time() < deadline and not handler.text:
            pythoncom.PumpWaitingMessages()
        return handler.text
    finally:
        pythoncom.CoUninitialize()
