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

import datetime as dt
import threading
import time
import uuid
from zoneinfo import ZoneInfo

from . import alerts, cognitive_service, events, permissions, pricing
from .contracts.codec import encode_contract
from .contracts.schedule import PRIORITIES, ScheduledJobRescheduled
from .owner_inbox import InboxItem

CONTROLLO = 20.0  # secondi fra due sguardi all'orologio
MIN_MINUTI = 1  # sotto il minuto non e' un orario, e' un ciclo

# -- T-007 (RFC-004): lavori AI programmati nelle fasce economiche ---------
#
# Un secondo tipo di pianificazione dentro lo stesso Scheduler, non un secondo
# scheduler: `kind == "economy"` sui lavori che devono partire nella prima
# finestra economica compatibile con la scadenza, invece che a un orario
# fisso o ogni N minuti. Le righe esistenti (kind == "") non vedono nessuna
# di queste funzioni: `plan_all`, `fire` e `once` le controllano prima di
# entrare in un ramo economico.

RICALCOLO_ANTICIPO = 300.0  # secondi prima della partenza: si rilegge il prezzo
# stima usata finche' non si sa altro
DEFAULT_USAGE = {"tokensIn": 800, "tokensOut": 400}


def _usage() -> dict:
    return dict(DEFAULT_USAGE)


def _parse_deadline(deadline_utc: str) -> dt.datetime | None:
    if not deadline_utc:
        return None
    try:
        parsed = dt.datetime.fromisoformat(deadline_utc.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def to_local_iso(epoch: float, tz_name: str = "Europe/Rome") -> str:
    """L'orario UTC salvato, mostrato nel fuso dell'utente. Mai un'abbreviazione."""
    if not epoch:
        return ""
    when = dt.datetime.fromtimestamp(epoch, tz=dt.timezone.utc)
    zone: dt.tzinfo
    try:
        zone = ZoneInfo(tz_name or "Europe/Rome")
    except Exception:  # noqa: BLE001 - fuso sconosciuto: si mostra comunque l'UTC
        zone = dt.timezone.utc
    return when.astimezone(zone).isoformat()


def valid_priority(value: str) -> str:
    """`normal` per qualunque valore vuoto o non riconosciuto (mai un errore)."""
    value = (value or "").strip().lower()
    return value if value in PRIORITIES else "normal"


def savings_advice(saving_pct: float) -> str:
    """Le soglie di consiglio della RFC §3: 10/30/60%."""
    if saving_pct < 10:
        return "esegui_ora"
    if saving_pct < 30:
        return "proponi"
    if saving_pct < 60:
        return "consiglia"
    return "evidenzia"


def economy_decision(row: dict, now: float | None = None) -> dict:
    """Quando dovrebbe partire un lavoro `economy`, e perche'.

    Non tocca il database: calcola solo la decisione, cosi' la stessa
    funzione serve alla pianificazione, al recupero dopo un riavvio e
    all'anteprima costo/risparmio mostrata dalla plancia.
    """
    now = time.time() if now is None else now
    when = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
    provider = row.get("provider") or ""
    model = row.get("model") or ""
    usage = _usage()
    now_cost, _ = pricing.cost(usage, provider, model, when)
    economy_iso, economy_cost = pricing.next_economy_window(
        provider, model, when, usage
    )
    try:
        economy_at = dt.datetime.fromisoformat(economy_iso)
    except ValueError:
        economy_at = when
    saving = max(0.0, now_cost - economy_cost)
    saving_pct = (saving / now_cost * 100) if now_cost > 0 else 0.0
    advice = savings_advice(saving_pct)
    deadline = _parse_deadline(row.get("deadlineUtc") or "")
    priority = row.get("priority") or "normal"

    if priority == "urgent":
        return _immediate(now, now_cost, "urgenza critica: esecuzione immediata")
    if deadline is not None and economy_at > deadline:
        return _immediate(
            now, now_cost, "nessuna finestra economica prima della scadenza"
        )
    if advice == "esegui_ora":
        return _immediate(now, now_cost, f"risparmio {
                saving_pct:.0f}% sotto la soglia minima")

    return {
        "immediate": False,
        "nextRun": economy_at.timestamp(),
        "reason": f"prima finestra economica: risparmio {saving_pct:.0f}%",
        "nowCost": now_cost,
        "economyCost": economy_cost,
        "savingPct": round(saving_pct, 1),
        "advice": advice,
    }


def _immediate(now: float, now_cost: float, reason: str) -> dict:
    return {
        "immediate": True,
        "nextRun": now,
        "reason": reason,
        "nowCost": now_cost,
        "economyCost": now_cost,
        "savingPct": 0.0,
        "advice": "esegui_ora",
    }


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
    candidate = time.mktime(tuple(parts))  # type: ignore[arg-type]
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
        spegnimento fa danni, non recupera niente. Fa eccezione il tipo
        `economy` (T-007): se la finestra e' ancora aperta e la scadenza lo
        consente, parte; altrimenti viene riprogrammato con un avviso.
        """
        now = time.time()
        for row in self.store.schedules():
            if not row["enabled"]:
                continue
            if row.get("kind") == "economy":
                if not row.get("status"):
                    self.schedule_economy(row, now)
                elif row["nextRun"] and row["nextRun"] < now:
                    self._recover_economy(row, now)
                continue
            if not row["nextRun"] or row["nextRun"] < now:
                self.store.update_schedule(row["id"], nextRun=next_run(row, now))

    # -- T-007: lavori in fascia economica -------------------------------

    def _agent_name(self, row: dict) -> str:
        agent = self.store.agent(row.get("agentId") or "")
        return agent["name"] if agent else "(agente sconosciuto)"

    def _alert(self, testo: str, livello: str = "info", **extra) -> None:
        alerts.notify(
            self.publish,
            "orario_economico",
            testo,
            livello,
            str(permissions.setting(self.store, "avvisi_webhook") or ""),
            str(permissions.setting(self.store, "avvisi_ntfy") or ""),
            **extra,
        )

    def _apply_decision(self, row: dict, decision: dict, publish: bool = True) -> dict:
        status = "ready_to_run" if decision["immediate"] else "scheduled_economy_window"
        saving = max(0.0, decision["nowCost"] - decision["economyCost"])
        updated = self.store.update_schedule(
            row["id"],
            nextRun=decision["nextRun"],
            status=status,
            estimatedCostNow=decision["nowCost"],
            estimatedCostScheduled=decision["economyCost"],
            estimatedSavings=saving,
            requiresConfirmation=False,
        )
        if publish:
            self.publish({"kind": "schedules", "schedules": self.store.schedules()})
        return updated or row

    def schedule_economy(self, row: dict, now: float | None = None) -> dict:
        """Calcola e salva la prima finestra economica per un lavoro nuovo."""
        now = time.time() if now is None else now
        decision = economy_decision(row, now)
        updated = self._apply_decision(row, decision)
        self._alert(
            f"{self._agent_name(row)}: programmato — {decision['reason']}",
            "info",
            scheduleId=row["id"],
        )
        return updated

    def _recover_economy(self, row: dict, now: float) -> None:
        """Recupero al riavvio, solo per `economy` (RFC-004 §3, requisito 6)."""
        when_now = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc)
        deadline = _parse_deadline(row.get("deadlineUtc") or "")
        window = pricing.calendar_window_for(
            row.get("provider") or "", row.get("model") or "", when_now
        )
        window_open = window != "peak"
        deadline_ok = deadline is None or deadline >= when_now
        if window_open and deadline_ok:
            self.store.update_schedule(row["id"], nextRun=now, status="ready_to_run")
            self.publish({"kind": "schedules", "schedules": self.store.schedules()})
            self._alert(
                f"{self._agent_name(row)}: recuperato dopo il riavvio, finestra ancora aperta",
                "info",
                scheduleId=row["id"],
            )
            return
        decision = economy_decision(row, now)
        self._apply_decision(row, decision)
        self.store.update_schedule(
            row["id"],
            status="rescheduled" if not decision["immediate"] else "ready_to_run",
        )
        self.publish({"kind": "schedules", "schedules": self.store.schedules()})
        self._alert(
            f"{self._agent_name(row)}: finestra persa durante lo spegnimento, riprogrammato",
            "attenzione",
            scheduleId=row["id"],
        )

    def _recompute_due_soon(self, now: float) -> None:
        """Ricalcolo 5 minuti prima della partenza (RFC-004 §3, requisito 4)."""
        for row in self.store.schedules():
            if row.get("kind") != "economy" or not row["enabled"]:
                continue
            if row.get("status") != "scheduled_economy_window":
                continue
            if not row["nextRun"] or row["nextRun"] - now > RICALCOLO_ANTICIPO:
                continue
            self._recompute_one(row, now)

    def _recompute_one(self, row: dict, now: float) -> None:
        when = dt.datetime.fromtimestamp(row["nextRun"], tz=dt.timezone.utc)
        new_cost, _ = pricing.cost(
            _usage(), row.get("provider") or "", row.get("model") or "", when
        )
        ceiling = float(row.get("maxEstimatedCost") or 0)
        if ceiling <= 0 or new_cost <= ceiling:
            self.store.update_schedule(
                row["id"], status="ready_to_run", estimatedCostScheduled=new_cost
            )
            return
        self._alert(
            f"{self._agent_name(row)}: prezzo cambiato, {new_cost:.4f}$ oltre il tetto"
            f" di {ceiling:.4f}$",
            "attenzione",
            scheduleId=row["id"],
        )
        deadline = _parse_deadline(row.get("deadlineUtc") or "")
        decision = economy_decision(row, now)
        better_window = (
            not decision["immediate"]
            and decision["nextRun"] > row["nextRun"]
            and (
                deadline is None
                or dt.datetime.fromtimestamp(decision["nextRun"], tz=dt.timezone.utc)
                <= deadline
            )
        )
        previous_next_run = row["nextRun"]
        if better_window:
            self._apply_decision(row, decision, publish=False)
            self.store.update_schedule(row["id"], status="rescheduled")
            events.dispatch(
                self.store,
                "lavoro_pianificato_riprogrammato",
                encode_contract(
                    ScheduledJobRescheduled(
                        id=row["id"],
                        previous_next_run_utc=to_local_iso(previous_next_run, "UTC"),
                        new_next_run_utc=to_local_iso(decision["nextRun"], "UTC"),
                        reason="prezzo cambiato oltre il tetto: riprogrammato",
                    )
                ),
            )
            self.publish({"kind": "schedules", "schedules": self.store.schedules()})
            self._alert(
                f"{self._agent_name(row)}: riprogrammato nella prossima finestra economica",
                "attenzione",
                scheduleId=row["id"],
            )
            return
        # nessuna finestra migliore prima della scadenza: mai una partenza
        # automatica oltre soglia, serve una persona (Owner Inbox).
        self.store.update_schedule(
            row["id"],
            status="waiting_confirmation",
            requiresConfirmation=True,
            nextRun=0,
            estimatedCostScheduled=new_cost,
        )
        self.publish({"kind": "schedules", "schedules": self.store.schedules()})
        cognitive_service.SERVICE.enqueue(
            InboxItem(
                id=uuid.uuid4().hex[:12],
                kind="cost",
                resource_ref=f"schedule:{row['id']}",
                detail=(
                    f"{self._agent_name(row)}: costo ricalcolato {new_cost:.4f}$"
                    f" oltre il tetto {ceiling:.4f}$"
                ),
            )
        )
        self._alert(
            f"{self._agent_name(row)}: conferma richiesta, costo oltre il tetto",
            "attenzione",
            scheduleId=row["id"],
        )

    # -- il giro -------------------------------------------------------

    def due(self, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        return [
            row
            for row in self.store.schedules()
            if row["enabled"]
            and row["nextRun"]
            and row["nextRun"] <= now
            and row.get("status") != "waiting_confirmation"
        ]

    def fire(self, row: dict) -> str:
        """Fa partire un agente. Ritorna cosa e' successo, in chiaro."""
        economy = row.get("kind") == "economy"
        agent = self.store.agent(row["agentId"])
        if not agent or not agent.get("enabled"):
            why = "agente mancante o spento"
        else:
            if economy:
                self.store.update_schedule(row["id"], status="running")
                self._alert(
                    f"{agent['name']}: in partenza", "info", scheduleId=row["id"]
                )
            outcome = self.hub.say_to_agent(agent["id"], row["prompt"])
            why = outcome.get("error") or "partito"
            if not outcome.get("error"):
                self.store.note_action(
                    "orario", "fatto", agent, row["prompt"][:120], describe(row)
                )
                if economy:
                    self._note_economy_completion(row, agent)
            else:
                if economy:
                    self.store.update_schedule(row["id"], status="failed")
                    self._alert(
                        f"{agent['name']}: lavoro economico fallito — {why}",
                        "grave",
                        scheduleId=row["id"],
                    )
                else:
                    alerts.notify(
                        self.publish,
                        "orario",
                        f"{
                            agent['name']} non e' partito: {why}",
                        "attenzione",
                        str(permissions.setting(self.store, "avvisi_webhook") or ""),
                        str(permissions.setting(self.store, "avvisi_ntfy") or ""),
                    )
        now = time.time()
        if economy:
            self.store.update_schedule(row["id"], lastRun=now, lastWhy=why, nextRun=0)
        else:
            self.store.update_schedule(
                row["id"], lastRun=now, lastWhy=why, nextRun=next_run(row, now)
            )
        self.publish({"kind": "schedules", "schedules": self.store.schedules()})
        return why

    def _note_economy_completion(self, row: dict, agent: dict) -> None:
        """Il risparmio reale ottenuto, confrontando il prezzo al momento della
        richiesta con quello pagato davvero nella finestra."""
        self.store.update_schedule(row["id"], status="completed")
        saving = float(row.get("estimatedSavings") or 0)
        if saving > 0:
            self._alert(
                f"{agent['name']}: completato con un risparmio reale di {saving:.4f}$",
                "info",
                scheduleId=row["id"],
                saving=round(saving, 6),
            )
        else:
            self._alert(f"{agent['name']}: completato", "info", scheduleId=row["id"])

    def once(self) -> list[str]:
        """Un solo giro d'orologio: usato dal ciclo e dai test."""
        now = time.time()
        self._recompute_due_soon(now)
        return [self.fire(row) for row in self.due(now)]

    def _loop(self) -> None:
        while self.running:
            try:
                self.once()
            except Exception:  # noqa: BLE001
                pass  # un orario sbagliato non deve fermare gli altri
            time.sleep(self.interval)
