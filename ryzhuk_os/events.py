"""Webhook in uscita: gli eventi raggiungono i tuoi sistemi.

Gli avvisi (alerts.py) partono verso webhook, ntfy, Pushover e posta. Questo
modulo e' un'altra cosa: un bus di eventi — messaggio scritto, missione
conclusa, riserva attivata — a cui chi vuole aggancia un indirizzo e riceve
una POST. Non sostituisce gli avvisi: li completa, per chi deve *reagire* a
cio' che succede invece di limitarsi a leggerlo.

Ogni gancio ha un evento, un indirizzo e un segreto facoltativo: se il segreto
c'e', la POST porta l'intestazione `X-Hub-Signature` (HMAC-SHA256 del corpo),
cosi' chi la riceve sa che viene davvero da Ryzhuk OS. I ganci vivono nella
tabella `event_hooks`, come ogni altra cosa nel database.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading

from . import egress, safe_http


def dispatch(store, event: str, payload: dict | None = None) -> None:
    """Manda l'evento a ogni gancio configurato, ognuno su un filo a parte.

    Il corpo e' `{"event": ..., "payload": ...}` e viene firmato una volta per
    tutte: un gancio che non risponde non ferma il lavoro.
    """
    hooks = [h for h in store.event_hooks() if h["event"] == event]
    if not hooks:
        return
    body = {"event": event, "payload": payload or {}}
    raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
    for hook in hooks:
        threading.Thread(target=_send, args=(hook, raw), daemon=True).start()


def _outbound_body(raw: bytes, clean) -> bytes:
    """Il corpo del gancio con il contenuto filtrato da `clean` (criterio 28):
    JSON resta JSON, un corpo non JSON si filtra come testo."""
    text = (raw or b"").decode("utf-8", errors="replace")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return clean(text).encode("utf-8")
    return json.dumps(egress.map_strings(data, clean), ensure_ascii=False).encode("utf-8")


def _send(hook: dict, raw: bytes) -> None:
    headers = {"Content-Type": "application/json"}
    secret = (hook.get("secret") or "").strip()
    try:
        # filtro prima della firma: il destinatario verifica proprio cio' che riceve
        raw = _outbound_body(raw, lambda t: egress.outbound(t, "gancio")) if raw else b""
        if secret:
            digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
            headers["X-Hub-Signature"] = "sha256=" + digest
        safe_http.post(hook["url"], content=raw, headers=headers, timeout=8)
    except Exception:  # noqa: BLE001
        pass  # un gancio che non risponde non ferma il lavoro


def signature(secret: str, raw: bytes) -> str:
    """La firma HMAC-SHA256 del corpo, per chi vuole verificarla da solo."""
    return "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
