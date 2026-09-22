"""Agenti che partono da soli, a un'ora o ogni tanto.

Serve a una cosa sola: far succedere il lavoro quando non sei davanti allo
schermo. Il riassunto della posta alle otto, il controllo dei test ogni ora,
la nota di fine giornata alle diciotto.

Due modi, non uno di piu':

    ogni N minuti    per i controlli ripetuti
    alle HH:MM       per le cose che hanno un'ora loro, tutti i giorni

Le date esatte, i giorni della settimana, le ricorrenze complicate: non ci
sono, e non e' una dimenticanza. Un pianificatore completo e' un programma a
parte; questo deve solo far partire un agente all'ora giusta e farsi trovare
dov'era dopo un riavvio. Per questo l'orario sta nel database e non in memoria:
la prossima partenza sopravvive alla chiusura del programma.

Chi parte passa dai permessi come chiunque altro: se il freno e' tirato o il
tetto di spesa e' finito, l'agente non parte e il motivo resta scritto accanto
all'orario, cosi' non ti chiedi perche' non e' successo niente.
"""

from __future__ import annotations

import threading
import time

from . import alerts, permissions

CONTROLLO = 20.0              # secondi fra due sguardi all'orologio
MIN_MINUTI = 1                # sotto il minuto non e' un orario, e' un ciclo


def _parse_hhmm(text: str) -> tuple[int, int] | None:
    parts = str(text or "").strip().split(":")
    if len(parts) != 2:
        return None
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour, minute
    return None


def next_daily(hour: int, minute: int, now: float | None = None) -> float:
    """Il prossimo momento in cui saranno le HH:MM, oggi o domani."""
    now = time.time() if now is None else now
    parts = list(time.localtime(now))
    parts[3], parts[4], parts[5] = hour, minute, 0
    candidate = time.mktime(tuple(parts))                       # type: ignore[arg-type]
    if candidate <= now:
        candidate += 86400
    return candidate


def next_run(row: dict, now: float | None = None) -> float:
    """Quando tocca la prossima volta, secondo come e' stato impostato."""
    now = time.time() if now is None else now
    clock = _parse_hhmm(row.get("atHhmm") or "")
    if clock:
        return next_daily(clock[0], clock[1], now)
    minutes = max(int(row.get("everyMin") or 0), 0)
    if minutes < MIN_MINUTI:
        return 0.0
    return now + minutes * 60


def describe(row: dict) -> str:
    clock = _parse_hhmm(row.get("atHhmm") or "")
    if clock:
        return "ogni giorno alle %02d:%02d" % clock
    minutes = int(row.get("everyMin") or 0)
    if minutes >= 60 and minutes % 60 == 0:
        return f"ogni {minutes // 60} ore"
    return f"ogni {minutes} minuti" if minutes else "mai"


class Scheduler:
    """Guarda l'orologio e fa partire chi deve partire."""

    def __init__(self, store, hub, publish, interval: float = CONTROLLO) -> None:
        self.store = store
        self.hub = hub
        self.publish = publish
        self.interval = interval
        self.running = False
        self._thread: threading.Thread | None = None

    # -- avvio e arresto -----------------------------------------------

    def start(self) -> None:
        if self.running:
            return
        self.plan_all()
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.running = False

    def plan_all(self) -> None:
        """All'avvio: chi non ha una prossima partenza ne riceve una.

        Le partenze perse mentre il programma era spento non si recuperano —
        eseguire dieci volte di fila un compito orario dopo una notte di
        spegnimento fa danni, non recupera niente.
        """
        now = time.time()
        for row in self.store.schedules():
            if not row["enabled"]:
                continue
            if not row["nextRun"] or row["nextRun"] < now:
                self.store.update_schedule(row["id"], nextRun=next_run(row, now))

    # -- il giro -------------------------------------------------------

    def due(self, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        return [row for row in self.store.schedules()
                if row["enabled"] and row["nextRun"] and row["nextRun"] <= now]

    def fire(self, row: dict) -> str:
        """Fa partire un agente. Ritorna cosa e' successo, in chiaro."""
        agent = self.store.agent(row["agentId"])
        if not agent or not agent.get("enabled"):
            why = "agente mancante o spento"
        else:
            outcome = self.hub.say_to_agent(agent["id"], row["prompt"])
            why = outcome.get("error") or "partito"
            if not outcome.get("error"):
                self.store.note_action("orario", "fatto", agent,
                                       row["prompt"][:120], describe(row))
            else:
                alerts.notify(self.publish, "orario",
                              f"{agent['name']} non e' partito: {why}",
                              "attenzione",
                              str(permissions.setting(self.store,
                                                      "avvisi_webhook") or ""),
                              str(permissions.setting(self.store,
                                                      "avvisi_ntfy") or ""))
        now = time.time()
        self.store.update_schedule(row["id"], lastRun=now, lastWhy=why,
                                   nextRun=next_run(row, now))
        self.publish({"kind": "schedules", "schedules": self.store.schedules()})
        return why

    def once(self) -> list[str]:
        """Un solo giro d'orologio: usato dal ciclo e dai test."""
        return [self.fire(row) for row in self.due()]

    def _loop(self) -> None:
        while self.running:
            try:
                self.once()
            except Exception:                                # noqa: BLE001
                pass         # un orario sbagliato non deve fermare gli altri
            time.sleep(self.interval)
