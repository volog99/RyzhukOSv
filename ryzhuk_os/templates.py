"""Variabili dinamiche nei prompt: {{NOME}} diventa il valore del momento.

Un prompt non si scrive una volta per sempre: la data, il nome di chi domanda e
il nome dell'agente cambiano a ogni turno. Questi segnaposto si risolvono qui,
appena prima che il testo parta; quello che non si conosce resta com'e', cosi'
un errore di battitura non diventa mai un prompt rotto.

I segnaposto pronti subito: {{CURRENT_DATE}}, {{CURRENT_TIME}}, {{NOW}},
{{USER_NAME}}, {{AGENT_NAME}}, {{PROJECT_DIR}}, {{WORKSPACE}}. Chi chiama puo'
aggiungerne altri passandoli nel contesto.
"""

from __future__ import annotations

import os
import re
import time

VARIABLE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")


def _now() -> str:
    return time.strftime("%d/%m/%Y %H:%M")


DEFAULTS: dict[str, object] = {
    "CURRENT_DATE": lambda: time.strftime("%d/%m/%Y"),
    "CURRENT_TIME": lambda: time.strftime("%H:%M"),
    "NOW": _now,
    "USER_NAME": "Operatore",
    "AGENT_NAME": "",
    "PROJECT_DIR": lambda: os.getcwd(),
    "WORKSPACE": lambda: os.getcwd(),
}


def render(text: str, context: dict | None = None) -> str:
    """Sostituisce {{NOME}} col valore; lascia intatti i segnaposto ignoti."""
    values: dict[str, object] = dict(DEFAULTS)
    values.update(context or {})

    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in values:
            return match.group(0)
        value = values[key]
        return str(value() if callable(value) else value)

    return VARIABLE.sub(replace, text or "")
