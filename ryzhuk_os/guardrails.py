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

import json
import re
from collections.abc import Mapping

# Le credenziali riconoscibili dalla forma: un prefisso le annuncia. Valgono
# sempre, anche nel filtro d'uscita (`egress.outbound`).
_CREDENTIALS = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/\-]{12,}=*"), "Bearer RIMOSSO"),
    (re.compile(r"X-Hub-Token:\s*\S+"), "X-Hub-Token: RIMOSSO"),
)
# I dati personali e gli esadecimali lunghi: redazione facoltativa
# (`redazione_pii`), perche' colpisce anche hash, SHA di git, date e numeri.
_PERSONAL = (
    (re.compile(r"\b[0-9a-f]{32,64}\b"), "TOKEN-RIMOSSO"),
    (
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        "indirizzo@rimosso",
    ),
    (re.compile(r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b"), "CARTA-RIMOSSA"),
    (re.compile(r"\b(?:IT|it)\d{2}[A-Za-z]\d{20,30}\b"), "IBAN-RIMOSSO"),
    (re.compile(r"(?<!\d)\+?\d[\d\s\-()]{7,}\d(?!\d)"), "NUMERO-RIMOSSO"),
)
# I dati che non devono uscire di casa, con il loro sostituto.
_REDACTIONS = _CREDENTIALS + _PERSONAL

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


def redact_credentials(text: str | None) -> str:
    """Maschera solo le credenziali riconoscibili (`Bearer ...`, `X-Hub-Token: ...`).

    Hash, SHA di git, date, numeri ed email restano: e' la parte di `redact`
    che vale sempre, anche quando la redazione dei dati personali e' spenta.
    """
    out = text or ""
    for pattern, replacement in _CREDENTIALS:
        out = pattern.sub(replacement, out)
    return out


# Un hash (sha256, SHA di git, id): 32-64 cifre esadecimali tutte minuscole o
# tutte maiuscole, con almeno una lettera. Le sole cifre restano un numero.
_HASH = re.compile(r"\b(?=[0-9a-fA-F]*[a-fA-F])(?:[0-9a-f]{32,64}|[0-9A-F]{32,64})\b")
# Un esadecimale subito dopo un nome di credenziale (`api_key = "..."`,
# `AUTH_TOKEN:`, `"apiKey": "..."`, `?token=`) e' un token, non un hash.
_CREDENTIAL_NAME = re.compile(
    r"(?i)(?:key|token|secret|passw(?:or)?d|pwd|auth)[\w.\-]*[\"']?\s*[:=]\s*[\"']?\Z"
)
_LOOKBACK = 80
_EMAIL = _PERSONAL[1]
# I dati personali senza la riga degli esadecimali e senza l'email (gia' fatta).
_PERSONAL_NO_HEX = _PERSONAL[2:]


def redact_personal(text: str | None) -> str:
    """Maschera i dati personali ma lascia interi gli hash.

    Per il filtro d'uscita (`egress.outbound` con `redazione_pii`): lo sha256 di
    `leggi_file` deve tornare intero a `scrivi_file`. Prima l'email (cosi' un
    hash nell'indirizzo sparisce con lui), poi carte, IBAN e numeri solo fuori
    dagli hash: una fila di cifre dentro uno sha256 non diventa un numero.
    Un esadecimale dopo un nome di credenziale con `:` o `=` (`api_key=`,
    `"apiKey": "`, `?token=`) e' un token e diventa `TOKEN-RIMOSSO`.
    Limite: cifre incollate senza separatore dentro un esadecimale di 32-64
    caratteri escono, perche' non si distinguono da un hash.
    Le credenziali dalla forma non sono qui: `redact_credentials`.
    """
    out = _EMAIL[0].sub(_EMAIL[1], text or "")
    parts = []
    start = 0
    for match in _HASH.finditer(out):
        parts.append(_redact_segment(out[start : match.start()]))
        before = out[max(0, match.start() - _LOOKBACK) : match.start()]
        if _CREDENTIAL_NAME.search(before):
            parts.append("TOKEN-RIMOSSO")
        else:
            parts.append(match.group(0))
        start = match.end()
    parts.append(_redact_segment(out[start:]))
    return "".join(parts)


def _redact_segment(text: str) -> str:
    for pattern, replacement in _PERSONAL_NO_HEX:
        text = pattern.sub(replacement, text)
    return text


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


def leaked_secrets(payload: object, secrets: Mapping[str, str]) -> tuple[str, ...]:
    """I nomi dei segreti il cui valore compare nel payload serializzato.

    Serve a dimostrare che una scheda, un log o un export non contengono chiavi:
    si confrontano i valori veri, non si spera che nessuno li abbia messi.
    """
    text = json.dumps(payload, ensure_ascii=False, default=str)
    leaked = []
    for name, value in secrets.items():
        if not isinstance(value, str) or len(value.strip()) < 8:
            continue
        if value in text:
            leaked.append(name)
    return tuple(leaked)
