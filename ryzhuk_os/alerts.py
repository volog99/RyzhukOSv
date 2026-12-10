"""Gli avvisi: le poche cose che meritano di interrompere chi guarda altrove.

Un hub che lavora da solo per venti minuti e' utile solo se ti chiama quando
succede qualcosa. Ma un programma che avvisa di tutto non avvisa di niente:
qui dentro ci finiscono quattro fatti e basta — una missione finita, un
permesso da dare, la spesa che si avvicina al tetto, un servizio caduto sulla
riserva.

Due strade, entrambe facoltative:

    pagina      un riquadro che compare in alto a destra, via flusso eventi
    webhook     una POST a un indirizzo tuo, se ne hai messo uno nel pannello

Il webhook non blocca mai il lavoro: parte su un filo a parte e, se non
risponde, l'avviso resta comunque scritto nella pagina. Un avviso perso non
deve fermare una missione.
"""

from __future__ import annotations

import threading
import time

import httpx

from . import egress

LIVELLI = ("info", "attenzione", "grave")
STORICO = 50  # quanti avvisi si tengono da rileggere

_recenti: list[dict] = []
_lock = threading.Lock()


def recent(limit: int = STORICO) -> list[dict]:
    with _lock:
        return list(_recenti)[-limit:][::-1]


def clear() -> None:
    with _lock:
        _recenti.clear()


def _webhook(url: str, payload: dict) -> None:
    def send() -> None:
        try:
            body = egress.map_strings(payload, lambda t: egress.outbound(t, "webhook"))
            httpx.post(url, json=body, timeout=8)
        except Exception:  # noqa: BLE001
            pass  # un avviso non consegnato non e' un errore del lavoro

    threading.Thread(target=send, daemon=True).start()


def _ntfy(topic: str, payload: dict) -> None:
    def send() -> None:
        try:
            body = egress.map_strings(payload, lambda t: egress.outbound(t, "ntfy"))
            httpx.post(f"https://ntfy.sh/{topic}", json=body, timeout=8)
        except Exception:  # noqa: BLE001
            pass  # un avviso non consegnato non e' un errore del lavoro

    threading.Thread(target=send, daemon=True).start()


def _pushover(target: str, payload: dict) -> None:
    """Una notifica push su Pushover, se `target` e' «utente:token»."""
    if ":" not in (target or ""):
        return
    user, token = target.split(":", 1)

    def send() -> None:
        try:
            # token e utente sono le credenziali di Pushover: escono com'erano
            title = "Ryzhuk OS: " + str(payload.get("tipo") or "avviso")
            text = str(payload.get("testo") or "")
            httpx.post(
                "https://api.pushover.net/1/messages.json",
                data={
                    "token": token,
                    "user": user,
                    "title": egress.outbound(title, "pushover"),
                    "message": egress.outbound(text, "pushover"),
                },
                timeout=8,
            )
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=send, daemon=True).start()


def _email(cfg: dict, payload: dict) -> None:
    """Un'email via SMTP, su un filo a parte come il webhook."""
    if not cfg or not cfg.get("to"):
        return

    def send() -> None:
        try:
            import smtplib
            from email.message import EmailMessage

            # oggetto e testo escono filtrati; la password SMTP e' del server di posta
            subject = "Ryzhuk OS: " + str(payload.get("tipo") or "avviso")
            msg = EmailMessage()
            msg["Subject"] = egress.outbound(subject, "email")
            msg["From"] = cfg.get("from") or "ryzhuk_os@localhost"
            msg["To"] = cfg["to"]
            msg.set_content(egress.outbound(str(payload.get("testo") or ""), "email"))
            with smtplib.SMTP(
                cfg.get("host") or "", int(cfg.get("port") or 587), timeout=8
            ) as server:
                server.starttls()
                if cfg.get("user"):
                    server.login(cfg["user"], cfg.get("password") or "")
                server.send_message(msg)
        except Exception:  # noqa: BLE001
            pass  # un'email persa non ferma il lavoro

    threading.Thread(target=send, daemon=True).start()


def notify(
    publish,
    kind: str,
    text: str,
    level: str = "info",
    url: str = "",
    ntfy: str = "",
    pushover: str = "",
    smtp: dict | None = None,
    **extra,
) -> dict:
    """Manda un avviso alla pagina e, se configurati, a webhook, ntfy, Pushover
    e posta. Ogni canale parte su un filo a parte e non blocca mai il lavoro."""
    alert = {
        "kind": "avviso",
        "tipo": kind,
        "testo": text,
        "livello": level if level in LIVELLI else "info",
        "at": time.time(),
        **extra,
    }
    with _lock:
        _recenti.append(alert)
        del _recenti[:-STORICO]
    try:
        publish(alert)
    except Exception:  # noqa: BLE001
        pass
    if url:
        _webhook(url, alert)
    if ntfy:
        _ntfy(ntfy, alert)
    if pushover:
        _pushover(pushover, alert)
    if smtp:
        _email(smtp, alert)
    return alert


class Budget:
    """Avvisa una volta sola per soglia, e ricomincia quando cambia il giorno."""

    def __init__(self) -> None:
        self.day = ""
        self.hit: set[int] = set()

    def check(
        self,
        publish,
        spent: float,
        ceiling: float,
        url: str = "",
        ntfy: str = "",
        pushover: str = "",
        smtp: dict | None = None,
        steps: tuple[int, ...] = (80, 100),
    ) -> dict | None:
        today = time.strftime("%Y-%m-%d")
        if today != self.day:
            self.day, self.hit = today, set()
        if not ceiling or ceiling <= 0:
            return None
        share = int(spent / ceiling * 100)
        reached = [step for step in steps if share >= step and step not in self.hit]
        if not reached:
            return None
        step = max(reached)
        self.hit.update(reached)
        level = "grave" if step >= 100 else "attenzione"
        testo = f"spesa di oggi ${spent:.2f} su un tetto di ${ceiling:.2f} ({share}%)"
        if step >= 100:
            testo += " — nessun agente parte piu' fino a domani"
        return notify(
            publish,
            "spesa",
            testo,
            level,
            url,
            ntfy,
            pushover,
            smtp,
            spent=round(spent, 4),
            ceiling=ceiling,
        )


class LatencyGuard:
    """Avvisa quando una risposta e' lenta, una volta sola ogni pochi minuti.

    Una chiamata lenta puo' essere un caso, o il primo segno che un servizio
    sta rallentando. Non serve un avviso per ogni risposta: uno ogni `quiet`
    secondi basta a farsi notare senza diventare rumore.
    """

    def __init__(self, quiet: float = 300.0) -> None:
        self.quiet = quiet
        self.last = 0.0

    def check(
        self,
        publish,
        ms: int,
        threshold: float,
        url: str = "",
        ntfy: str = "",
        pushover: str = "",
        smtp: dict | None = None,
        **extra,
    ) -> dict | None:
        if not threshold or threshold <= 0 or ms < threshold:
            return None
        now = time.time()
        if now - self.last < self.quiet:
            return None
        self.last = now
        return notify(
            publish,
            "latenza",
            f"risposta lenta: {ms} ms (soglia {threshold:.0f} ms)",
            "attenzione",
            url,
            ntfy,
            pushover,
            smtp,
            ms=ms,
            threshold=threshold,
            **extra,
        )


class ErrorRateGuard:
    """Avvisa quando il tasso di errori del modello supera una soglia.

    Un errore puo' essere un caso; qui si guarda il tasso aggregato (errori /
    chiamate) e si avvisa una volta ogni `quiet` secondi, come per la latenza.
    """

    def __init__(self, quiet: float = 600.0) -> None:
        self.quiet = quiet
        self.last = 0.0

    def check(
        self,
        publish,
        rate: float,
        threshold: float,
        url: str = "",
        ntfy: str = "",
        pushover: str = "",
        smtp: dict | None = None,
        **extra,
    ) -> dict | None:
        if not threshold or threshold <= 0 or (rate * 100) < threshold:
            return None
        now = time.time()
        if now - self.last < self.quiet:
            return None
        self.last = now
        return notify(
            publish,
            "errori",
            f"tasso di errori {rate * 100:.1f}% (soglia {threshold:.0f}%)",
            "attenzione",
            url,
            ntfy,
            pushover,
            smtp,
            rate=round(rate, 4),
            threshold=threshold,
            **extra,
        )
