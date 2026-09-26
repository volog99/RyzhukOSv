"""Structured output: chiedere JSON e poi ritrovarlo nella risposta.

Un modello non garantisce un JSON solo perche' glielo chiedi. Qui si fa la cosa
che funziona ovunque, senza dipendere da un `response_format` che ogni servizio
implementa a modo suo: si scrive lo schema nella richiesta, e dalla risposta si
estrae il primo oggetto JSON valido, dovunque sia (corpo, blocco ```json, testo
con rumore intorno).
"""

from __future__ import annotations

import json
import re

FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def _first_object(text: str) -> str | None:
    """Il primo oggetto JSON bilanciato, contando le parentesi graffe."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : i + 1]
        start = text.find("{", start + 1)
    return None


def json_schema_instruction(schema: dict) -> str:
    """La richiesta che dice al modello di rispondere solo con quel JSON."""
    return (
        "Rispondi esclusivamente con un oggetto JSON valido conforme a questo"
        " schema:\n"
        + json.dumps(schema, ensure_ascii=False)
        + "\nNessun testo prima o dopo l'oggetto."
    )


def parse_json(text: str) -> dict | None:
    """Il primo oggetto JSON valido nella risposta, o None se non c'e'."""
    text = (text or "").strip()
    if not text:
        return None
    candidates = [text] + FENCE.findall(text)
    first = _first_object(text)
    if first:
        candidates.append(first)
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None
