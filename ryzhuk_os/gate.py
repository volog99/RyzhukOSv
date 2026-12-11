"""Il posto dove ogni azione si ferma un attimo prima di succedere.

Tre domande, sempre nello stesso ordine: c'e' il freno tirato? il conto e'
finito? questo agente ha il permesso? Solo dopo l'azione parte.

Il terzo stato — «chiede» — e' quello che rende il pannello utile davvero: un
potere si puo' concedere per questa volta senza concederlo per sempre. Un
agente che chiede resta fermo ad aspettare una risposta, per un tempo che
decidi tu; se nessuno risponde, l'azione non avviene. Il silenzio non vale come
un si'.

Un rifiuto non e' un errore: torna all'agente come informazione, con scritto
perche', e lui prosegue per un'altra strada. E' la differenza fra un sistema
che si blocca e uno che si adatta.
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Callable

from . import alerts, permissions

__authoritative_service__ = "approval"


class Denied(Exception):
    """Un'azione che non si fa, con il motivo che l'agente deve leggere."""


class Request:
    """Una richiesta di permesso in attesa di una persona."""

    def __init__(
        self, agent: dict, key: str, detail: str, record: str | None = None, tag: str = ""
    ) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.agent_id = agent.get("id", "")
        self.agent_name = agent.get("name", "")
        self.key = key
        self.detail = detail
        # cio' che va nel registro firmato, se diverso da cio' che vede il capo (S16b)
        self.record = detail if record is None else record
        self.tag = str(tag or "")
        self.asked_at = time.time()
        self.answered: bool | None = None
        self.claimed = False  # una risposta (o il ritiro) l'ha gia' presa
        self.closed = False  # `ask` ha letto la decisione: non cambia piu'
        self.event = threading.Event()

    def as_dict(self) -> dict:
        capability = permissions.BY_KEY.get(self.key)
        return {
            "id": self.id,
            "agentId": self.agent_id,
            "agentName": self.agent_name,
            "key": self.key,
            "label": capability.label if capability else self.key,
            "detail": self.detail,
            "askedAt": self.asked_at,
        }


class Gate:
    """I permessi applicati, non solo dichiarati."""

    # quanto `ask`, scaduto il tempo, aspetta una risposta gia' in scrittura nel registro
    ANSWER_GRACE = 30.0

    def __init__(self, store, publish) -> None:
        self.store = store
        self.publish = publish
        self.pending: dict[str, Request] = {}
        self._lock = threading.Lock()
        self.budget = alerts.Budget()
        # Pausa per agente della plancia (S14b): id -> fermo?; None = nessuna.
        self.agent_paused: Callable[[str], bool] | None = None

    def alert_url(self) -> str:
        return str(permissions.setting(self.store, "avvisi_webhook") or "")

    def alert_ntfy(self) -> str:
        return str(permissions.setting(self.store, "avvisi_ntfy") or "")

    # -- stato generale ------------------------------------------------

    def paused(self) -> bool:
        return bool(permissions.setting(self.store, "pausa"))

    def over_budget(self) -> tuple[bool, str]:
        """Il tetto di spesa del giorno, se ne hai messo uno.

        L'avviso arriva prima del muro, non dopo: sapere che si e' all'ottanta
        per cento serve, sapere che tutto e' fermo serve molto meno.
        """
        limit = float(permissions.setting(self.store, "tetto_giorno") or 0)
        if limit <= 0:
            return False, ""
        spent = self.store.spent_today()
        self.budget.check(self.publish, spent, limit, self.alert_url(), self.alert_ntfy())
        if spent < limit:
            return False, ""
        return True, (f"tetto di spesa raggiunto: {spent:.2f}$ su {limit:.2f}$ previsti per oggi")

    def brake(self, agent: dict) -> str:
        """Freno generale o pausa dell'agente: il motivo, o "" se si puo' partire.

        Si legge anche subito prima di avviare un processo (S16a, `enclosure.halted`):
        tra `may_start` e l'avvio il capo puo' aver tirato il freno.
        """
        if self.paused():
            return "tutto fermo: il freno e' tirato dal pannello"
        agent_id = str((agent or {}).get("id") or "")
        if self.agent_paused is not None and self.agent_paused(agent_id):
            return "questo agente e' in pausa: lo riprendi dal pannello della squadra"
        return ""

    def may_start(self, agent: dict) -> tuple[bool, str]:
        """Le tre domande, nell'ordine in cui vanno fatte."""
        stopped = self.brake(agent)
        if stopped:
            return False, stopped
        over, why = self.over_budget()
        if over:
            return False, why
        if permissions.state(self.store, agent, "rispondere") == permissions.OFF:
            return False, "a questo agente e' stato tolto il permesso di rispondere"
        return True, ""

    # -- permessi ------------------------------------------------------

    def allows(self, agent: dict, key: str) -> str:
        return permissions.state(self.store, agent, key)

    def check(
        self,
        agent: dict,
        key: str,
        detail: str = "",
        subkey: str = "",
        alert_detail: str | None = None,
        actor: str = "",
        record_detail: str | None = None,
        tag: str = "",
    ) -> None:
        """Lascia passare, oppure alza Denied con il motivo. Scrive sempre.

        `subkey` permette un giro di vite piu' fine: un agente puo' avere
        `permessiDettaglio` con `chiave:sottotasto` (es. `comandi:ls`) che
        vince sullo stato della capacita' intera. `alert_detail`, se dato,
        sostituisce `detail` solo nell'avviso che esce dalla macchina
        (webhook, ntfy): la plancia vede sempre `detail`. `record_detail`, se dato,
        sostituisce `detail` nel registro firmato (S16b: il capo vede il comando intero,
        il registro quello senza chiavi). `actor`, se dato, e' l'attore delle righe nel
        registro (vuoto: «agente», come prima). `tag` lega la richiesta a una corsa, per
        ritirarla con `withdraw` quando la corsa finisce.
        """
        record = detail if record_detail is None else record_detail
        state = self.allows(agent, key)
        if subkey:
            granular = (agent.get("params") or {}).get("permessiDettaglio") or {}
            wanted = granular.get(f"{key}:{subkey}")
            if wanted in (permissions.OFF, permissions.ASK, permissions.ON):
                state = wanted
        capability = permissions.BY_KEY.get(key)
        label = capability.label if capability else key

        if state == permissions.ON:
            self.store.note_action(key, "fatto", agent, record, actor=actor)
            return

        if state == permissions.OFF:
            why = (
                capability.why
                if capability and not capability.ready
                else "il permesso e' spento nel pannello"
            )
            self.store.note_action(key, "rifiutato", agent, record, why, actor=actor)
            raise Denied(f"«{label}» non e' concesso: {why}")

        extra: dict = {}
        if alert_detail is not None:
            extra["alert_detail"] = alert_detail
        if record_detail is not None:
            extra["record_detail"] = record_detail
        if tag:
            extra["tag"] = tag
        approved = self.ask(agent, key, detail, **extra)
        if not approved:
            self.store.note_action(
                key, "negato", agent, record, "nessuna approvazione", actor=actor
            )
            raise Denied(f"«{label}» richiedeva un'approvazione che non e' arrivata")
        self.store.note_action(key, "approvato", agent, record, actor=actor)

    def ask(
        self,
        agent: dict,
        key: str,
        detail: str,
        alert_detail: str | None = None,
        record_detail: str | None = None,
        tag: str = "",
    ) -> bool:
        """Chiede a una persona e aspetta. Il silenzio e' un no."""
        outside = detail if alert_detail is None else alert_detail
        request = Request(agent, key, detail, record_detail, tag)
        with self._lock:
            self.pending[request.id] = request
        self.publish({"kind": "approvalNeeded", "request": request.as_dict()})
        alerts.notify(
            self.publish,
            "permesso",
            f"{request.agent_name} chiede: {request.as_dict()['label']} — {outside[:120]}",
            "attenzione",
            self.alert_url(),
            self.alert_ntfy(),
            requestId=request.id,
        )
        seconds = float(permissions.setting(self.store, "attesa_approvazione") or 120)
        request.event.wait(timeout=max(5.0, seconds))
        with self._lock:
            self.pending.pop(request.id, None)
            # scaduto il tempo, nessuna risposta puo' piu' arrivare; una gia' presa si aspetta
            answering = request.claimed and not request.event.is_set()
            request.claimed = True
        if answering:
            request.event.wait(timeout=self.ANSWER_GRACE)
        with self._lock:
            # da qui la decisione e' presa: una risposta che arriva dopo non la cambia
            request.closed = True
            approved = bool(request.answered)
        self.publish({"kind": "approvalDone", "requestId": request.id, "approved": approved})
        return approved

    def answer(self, request_id: str, approved: bool) -> dict:
        """La risposta del capo: vale una volta sola e resta nel registro firmato (S16b).

        Prima il registro, poi lo sblocco di `check`: l'ordine delle righe resta
        risposta -> esito, e una risposta che non si riesce a scrivere vale un no.
        La scrittura e' fuori dal lock (SQLite puo' essere lento); la richiesta e' gia'
        presa, quindi una seconda risposta o un ritiro non la toccano.
        """
        with self._lock:
            request = self.pending.get(str(request_id or ""))
            if request is None or request.claimed or request.event.is_set():
                return {"error": "richiesta sconosciuta, gia' risolta o scaduta"}
            request.claimed = True
        try:
            self.store.note_action(
                request.key,
                "approvato dal capo" if approved else "negato dal capo",
                {"id": request.agent_id, "name": request.agent_name},
                request.record,
                f"risposta alla richiesta {request.id}",
                actor="operatore",
            )
        except Exception:  # noqa: BLE001 - senza la riga nel registro l'azione non parte
            with self._lock:
                request.answered = False
            request.event.set()
            return {"error": "la risposta non si e' potuta scrivere nel registro: azione negata"}
        with self._lock:
            # `ask` puo' aver gia' chiuso con un no mentre si scriveva: vale quello
            late = request.closed
            if not late:
                request.answered = bool(approved)
        request.event.set()
        if late:
            return {"error": "la richiesta era gia' scaduta mentre si scriveva: azione negata"}
        return {"answered": request.id, "approved": bool(approved)}

    def withdraw(self, tag: str) -> int:
        """Ritira le richieste ancora in attesa di una corsa finita: ognuna vale un no."""
        tag = str(tag or "")
        if not tag:
            return 0
        with self._lock:
            found = [r for r in self.pending.values() if r.tag == tag and not r.claimed]
            for request in found:
                request.claimed = True
                request.answered = False
                self.pending.pop(request.id, None)
        for request in found:
            request.event.set()
        return len(found)

    def waiting(self) -> list[dict]:
        with self._lock:
            return [r.as_dict() for r in self.pending.values()]

    # -- comodita' per chi costruisce il prompt -------------------------

    def enabled(self, agent: dict, key: str) -> bool:
        """Vero quando il potere e' concesso senza chiedere ogni volta.

        Serve a decidere cosa mettere nel prompt: uno strumento che richiede
        un'approvazione va comunque descritto, uno spento no.
        """
        return self.allows(agent, key) in (permissions.ON, permissions.ASK)
