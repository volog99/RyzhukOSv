"""Guardrail d'uscita: moderazione e redazione dei dati personali.

Un agente che scrive puo' lasciar scappare un'email, un numero di carta o una
frase che non doveva uscire. Qui ci sono i due filtri che stanno prima della
porta: `redact` maschera i dati personali riconoscibili, `blocked` segnala i
contenuti vietati. Sono regole noiose, deterministiche, che valgono a
prescindere dalle intenzioni del modello: non capiscono il testo, ma non si
stancano e non fanno eccezioni.

I pattern di redazione sono gli stessi che l'esportazione usa da sempre
(`dataset.clean`): non si inventa una seconda lista che invecchia da sola.
"""

from __future__ import annotations

import re

# I dati che non devono uscire di casa, con il loro sostituto.
_REDACTIONS = (
    (re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{12,}\b"), "Bearer RIMOSSO"),
    (re.compile(r"\b[0-9a-f]{32,64}\b"), "TOKEN-RIMOSSO"),
    (re.compile(r"X-Hub-Token:\s*\S+"), "X-Hub-Token: RIMOSSO"),
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
     "indirizzo@rimosso"),
    (re.compile(r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b"), "CARTA-RIMOSSA"),
    (re.compile(r"\b(?:IT|it)\d{2}[A-Za-z]\d{20,30}\b"), "IBAN-RIMOSSO"),
    (re.compile(r"(?<!\d)\+?\d[\d\s\-()]{7,}\d(?!\d)"), "NUMERO-RIMOSSO"),
)

# I contenuti che si bloccano prima dell'invio, con un motivo leggibile.
_BLOCKLIST = (
    (re.compile(r"(?i)\bpassword\s*[:=]\s*\S+"), "una password in chiaro"),
    (re.compile(r"(?i)\bsegret[oa]?\s*[:=]\s*\S+"), "un segreto in chiaro"),
    (re.compile(r"(?i)\bapi[ _-]?key\s*[:=]\s*\S+"), "una chiave in chiaro"),
)


def redact(text: str) -> str:
    """Maschera i dati personali riconoscibili in un testo."""
    out = text or ""
    for pattern, replacement in _REDACTIONS:
        out = pattern.sub(replacement, out)
    return out


def blocked(text: str, extra: tuple[str, ...] = ()) -> list[str]:
    """Le regole violate, con un motivo leggibile. Vuota = tutto a posto.

    `extra` sono le espressioni regolari dell'operatore, per chi vuole un
    recinto piu' stretto di quello che c'e' di suo.
    """
    found = []
    for pattern, why in _BLOCKLIST:
        if pattern.search(text or ""):
            found.append(why)
    for raw in extra:
        if raw:
            try:
                if re.search(raw, text or ""):
                    found.append("un contenuto vietato dalle tue regole")
            except re.error:
                continue
    return found


def scrub(text: str, extra: tuple[str, ...] = ()) -> tuple[str, list[str]]:
    """Redazione e moderazione insieme: il testo pulito e le regole violate."""
    return redact(text), blocked(text, extra)
