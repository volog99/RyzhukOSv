"""La finestra desktop di AgentHub, senza browser.

La plancia vive in un server HTTP; qui la si mette in una finestra nativa
con QtWebEngine, come un'applicazione qualsiasi. E' un di piu': il server e
il browser restano la strada di sempre, questa e' solo una scorciatoia per
chi la vuole.

La shell non include il server: se il server non risponde all'indirizzo
dato, prova ad avviarlo da sola (importando `agenthub.server`) e aspetta
che sia su, poi carica la pagina. PySide6 si importa solo quando serve,
cosi' chi non lo installa non paga niente.
"""

from __future__ import annotations

import subprocess
import sys
import time
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8801"
STARTUP_TIMEOUT = 20.0   # secondi di attesa per il server prima di arrendersi
WINDOW_TITLE = "AgentHub"
WINDOW_SIZE = (1280, 840)


def is_up(url: str, timeout: float = 1.0) -> bool:
    """Il server risponde all'indirizzo? Un GET qualunque basta."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status < 500
    except Exception:            # noqa: BLE001 - non su e' una risposta valida
        return False


def _wait_until_up(url: str, timeout: float = STARTUP_TIMEOUT) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if is_up(url):
            return True
        time.sleep(0.25)
    return False


def ensure_server(url: str) -> bool:
    """Il server e' su? Se no, prova ad avviarlo in un processo separato."""
    if is_up(url):
        return True
    try:
        subprocess.Popen([sys.executable, "-m", "agenthub.server"])
    except OSError:
        return False
    return _wait_until_up(url)


def _missing() -> str:
    return ("manca PySide6: installa con `pip install 'agenthub[qt]'`"
            " e poi riavvia.")


def run(url: str = DEFAULT_URL, spawn: bool = True) -> int:
    """Apre la finestra desktop. Ritorna il codice di uscita."""
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWidgets import QApplication, QMainWindow
    except ImportError:
        print(_missing(), file=sys.stderr)
        return 2
    if spawn and not ensure_server(url):
        print(f"il server non risponde su {url} e non si e' avviato.", file=sys.stderr)
        return 3

    app = QApplication(sys.argv)
    window = QMainWindow()
    window.setWindowTitle(WINDOW_TITLE)
    window.resize(*WINDOW_SIZE)
    view = QWebEngineView()
    view.load(QUrl(url))
    window.setCentralWidget(view)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
