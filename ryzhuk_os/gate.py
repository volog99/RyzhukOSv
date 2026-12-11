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

    def __init__(self, agent: dict, key: str, detail: str) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.agent_id = agent.get("id", "")
        self.agent_name = agent.get("name", "")
        self.key = key
        self.detail = detail
        self.asked_at = time.time()
        self.answered: bool | None = None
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
    ) -> None:
        """Lascia passare, oppure alza Denied con il motivo. Scrive sempre.

        `subkey` permette un giro di vite piu' fine: un agente puo' avere
        `permessiDettaglio` con `chiave:sottotasto` (es. `comandi:ls`) che
        vince sullo stato della capacita' intera. `alert_detail`, se dato,
        sostituisce `detail` solo nell'avviso che esce dalla macchina
        (webhook, ntfy): plancia e registro vedono sempre `detail`. `actor`, se dato,
        e' l'attore delle righe nel registro firmato (vuoto: «agente», come prima).
        """
        state = self.allows(agent, key)
        if subkey:
            granular = (agent.get("params") or {}).get("permessiDettaglio") or {}
            wanted = granular.get(f"{key}:{subkey}")
            if wanted in (permissions.OFF, permissions.ASK, permissions.ON):
                state = wanted
        capability = permissions.BY_KEY.get(key)
        label = capability.label if capability else key

        if state == permissions.ON:
            self.store.note_action(key, "fatto", agent, detail, actor=actor)
            return

        if state == permissions.OFF:
            why = (
                capability.why
                if capability and not capability.ready
                else "il permesso e' spento nel pannello"
            )
            self.store.note_action(key, "rifiutato", agent, detail, why, actor=actor)
            raise Denied(f"«{label}» non e' concesso: {why}")

        if alert_detail is None:
            approved = self.ask(agent, key, detail)
        else:
            approved = self.ask(agent, key, detail, alert_detail=alert_detail)
        if not approved:
            self.store.note_action(
                key, "negato", agent, detail, "nessuna approvazione", actor=actor
            )
            raise Denied(f"«{label}» richiedeva un'approvazione che non e' arrivata")
        self.store.note_action(key, "approvato", agent, detail, actor=actor)

    def ask(self, agent: dict, key: str, detail: str, alert_detail: str | None = None) -> bool:
        """Chiede a una persona e aspetta. Il silenzio e' un no."""
        outside = detail if alert_detail is None else alert_detail
        request = Request(agent, key, detail)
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
        self.publish(
            {
                "kind": "approvalDone",
                "requestId": request.id,
                "approved": bool(request.answered),
            }
        )
        return bool(request.answered)

    def answer(self, request_id: str, approved: bool) -> dict:
        """La risposta del capo: vale una volta sola e resta nel registro firmato (S16b)."""
        with self._lock:
            request = self.pending.get(str(request_id or ""))
            if request is None or request.event.is_set():
                return {"error": "richiesta sconosciuta, gia' risolta o scaduta"}
            request.answered = bool(approved)
            # la risposta va nel registro prima che `check` riparta e scriva l'esito:
            # l'ordine delle righe resta risposta -> esito
            try:
                self.store.note_action(
                    request.key,
                    "approvato dal capo" if approved else "negato dal capo",
                    {"id": request.agent_id, "name": request.agent_name},
                    request.detail,
                    f"risposta alla richiesta {request.id}",
                    actor="operatore",
                )
            finally:
                request.event.set()
        return {"answered": request.id, "approved": bool(approved)}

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
