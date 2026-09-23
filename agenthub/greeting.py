"""Il saluto dell'assistente: configurabile, con un default ragionevole.

Il saluto vive tra le impostazioni (`saluto`): se il proprietario non ne imposta
uno, si usa il default. Vuoto = torna al default.
"""

from __future__ import annotations

DEFAULT_GREETING = "Ciao, sono Ryzhuk. Come posso aiutarti?"
SETTING_KEY = "saluto"


def greeting(store) -> str:
    """Il saluto configurato, o il default se non impostato/vuoto."""
    text = store.setting(SETTING_KEY)
    return (text or "").strip() or DEFAULT_GREETING


def set_greeting(store, text: str) -> str:
    """Imposta il saluto; una stringa vuota ripristina il default."""
    store.set_setting(SETTING_KEY, (text or "").strip())
    return greeting(store)
