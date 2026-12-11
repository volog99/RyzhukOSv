"""Proposte di modifica ai file (S15b): proponi, rivedi, respingi, applica, ripristina.

Interfaccia piccola per le rotte della parte B. Nessun file del checkout cambia prima
dell'approvazione: `apply` e `rollback` passano da `Gate.check` (permesso «codice», che con
«chiedi» aspetta il capo) e solo dopo chiamano `NativeEditor`, che rifa' il compare-and-swap
e rispetta i lease. Ogni azione, anche rifiutata, lascia una riga nel registro firmato
(`Store.note_action`). Gli eventi `edit.proposal` usano solo gli stati dello schema
(`open`, `accepted`, `rejected`, `applied`). Le proposte stanno in memoria.
"""

# Idea da langchain-ai/agent-inbox/src/components/agent-inbox/components/interrupted-inbox-item.tsx
# (f1616f3, MIT): accetta, modifica, rispondi, ignora -> apply, revise, reject(why), reject.

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Callable

from . import permissions
from .gate import Denied
from .native_edit import EditProposal, EditReceipt, NativeEditError, NativeEditor, secret

CAPABILITY = "codice"
STATES = ("open", "applying", "applied", "rejected", "rolled_back")


class ProposalError(NativeEditError):
    """Proposta sconosciuta o azione non valida nel suo stato."""


@dataclass(frozen=True)
class Proposal:
    id: str
    agent: dict
    edit: EditProposal
    state: str = "open"
    why: str = ""
    receipt: EditReceipt | None = None

    @property
    def path(self) -> str:
        return self.edit.path

    @property
    def diff(self) -> str:
        return self.edit.diff

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "agent_id": str(self.agent.get("id") or ""),
            "path": self.path,
            "diff": self.diff,
            "state": self.state,
            "why": self.why,
            "work_order_id": self.edit.work_order_id,
        }


class ProposalDesk:
    def __init__(
        self,
        editor: NativeEditor,
        *,
        gate,
        squad_id: str,
        publish: Callable[[dict], object] = lambda _event: None,
    ) -> None:
        if not isinstance(squad_id, str) or not squad_id.strip():
            raise ValueError("squadra richiesta")
        self.editor = editor
        self.gate = gate
        self.squad_id = squad_id
        self._publish = publish
        self._items: dict[str, Proposal] = {}
        self._lock = threading.Lock()

    # -- lettura -------------------------------------------------------------

    def get(self, proposal_id: str) -> Proposal:
        with self._lock:
            item = self._items.get(str(proposal_id or ""))
        if item is None:
            raise ProposalError("proposta sconosciuta")
        return item

    def proposals(self) -> list[Proposal]:
        with self._lock:
            return list(self._items.values())

    # -- supporto ------------------------------------------------------------

    def _note(self, agent: dict, outcome: str, detail: str, why: str = "", actor: str = "") -> None:
        self.gate.store.note_action(CAPABILITY, outcome, agent, detail, why, actor=actor)

    def _event(self, item: Proposal, state: str) -> None:
        self._publish(
            {
                "event_id": uuid.uuid4().hex,
                "kind": "edit.proposal",
                "squad_id": self.squad_id,
                "agent_id": str(item.agent.get("id") or ""),
                "channel": "common",
                "at": datetime.now(timezone.utc).isoformat(),
                "schema_version": "1.0",
                "proposal_id": item.id,
                "state": state,
                "path": item.path,
            }
        )

    def _stopped(self, agent: dict, detail: str) -> None:
        """Freno tirato o permesso spento: rifiuto scritto nel registro."""
        if self.gate.paused():
            why = "il freno e' tirato dal pannello"
        elif self.gate.allows(agent, CAPABILITY) == permissions.OFF:
            why = "il permesso e' spento nel pannello"
        else:
            return
        self._note(agent, "rifiutato", detail, why)
        raise Denied(f"«Modificare Ryzhuk OS» non e' concesso: {why}")

    def _still_allowed(self, agent: dict) -> bool:
        return not self.gate.paused() and self.gate.allows(agent, CAPABILITY) != permissions.OFF

    def _take(self, proposal_id: str, wanted: str, busy: str | None = None) -> Proposal:
        """Prende la proposta nello stato atteso; con `busy` la segna in lavorazione."""
        with self._lock:
            item = self._items.get(str(proposal_id or ""))
            if item is None:
                raise ProposalError("proposta sconosciuta")
            if item.state != wanted:
                raise ProposalError(f"azione non valida: la proposta e' «{item.state}»")
            if busy:
                self._items[item.id] = replace(item, state=busy)
            return item

    def _put(self, item: Proposal) -> Proposal:
        with self._lock:
            self._items[item.id] = item
        return item

    # -- le azioni -----------------------------------------------------------

    def _open(self, agent: dict, path: str, make: Callable[[], EditProposal]) -> Proposal:
        if not isinstance(agent, dict) or not str(agent.get("id") or "").strip():
            raise ValueError("agente richiesto")
        # spec progetti 7.4: i segreti non finiscono nel diff; il rifiuto resta nel registro.
        if secret(path) or secret(self.editor.resolve(path)):
            why = "file riservato: niente proposte su segreti e chiavi"
            self._note(agent, "rifiutato", f"proposta su {str(path)[:200]}", why)
            raise ProposalError(why)
        edit = make()
        detail = f"proposta su {edit.path}"
        self._stopped(agent, detail)
        item = self._put(Proposal(uuid.uuid4().hex, agent, edit))
        self._note(agent, "proposta", f"{detail} ({item.id})")
        self._event(item, "open")
        return item

    def propose_write(
        self,
        *,
        agent: dict,
        work_order_id: str,
        path: str,
        text: str,
        expected_sha256: str | None,
    ) -> Proposal:
        """Prepara il testo nuovo del file; il checkout non cambia."""
        return self._open(
            agent,
            path,
            lambda: self.editor.propose_write(
                work_order_id=work_order_id,
                agent_id=str(agent.get("id") or ""),
                path=path,
                text=text,
                expected_sha256=expected_sha256,
            ),
        )

    def propose_replace(
        self, *, agent: dict, work_order_id: str, path: str, search: str, replace: str
    ) -> Proposal:
        """Prepara una sostituzione; il checkout non cambia."""
        return self._open(
            agent,
            path,
            lambda: self.editor.propose_replace(
                work_order_id=work_order_id,
                agent_id=str(agent.get("id") or ""),
                path=path,
                search=search,
                replace=replace,
            ),
        )

    def revise(self, proposal_id: str, *, text: str) -> Proposal:
        """«Modifica prima di approvare»: il capo cambia il testo, la proposta resta aperta."""
        item = self._take(proposal_id, "open", busy="applying")
        try:
            edit = self.editor.propose_write(
                work_order_id=item.edit.work_order_id,
                agent_id=item.edit.agent_id,
                path=item.path,
                text=text,
                expected_sha256=item.edit.original_sha256,
            )
        except Exception:
            self._put(item)
            raise
        item = self._put(replace(item, edit=edit))
        self._note(item.agent, "rivista", f"proposta {item.id} su {item.path}", actor="capo")
        self._event(item, "open")
        return item

    def reject(self, proposal_id: str, *, why: str = "") -> Proposal:
        """Respinge (con un motivo per l'agente, se c'e'); il checkout non cambia."""
        item = self._take(proposal_id, "open")
        item = self._put(replace(item, state="rejected", why=str(why or "")[:280]))
        self._note(
            item.agent, "respinta", f"proposta {item.id} su {item.path}", item.why, actor="capo"
        )
        self._event(item, "rejected")
        return item

    def apply(self, proposal_id: str) -> Proposal:
        """Chiede il permesso al gate e solo dopo scrive il file."""
        item = self._take(proposal_id, "open", busy="applying")
        detail = f"applica proposta {item.id} su {item.path}"
        accepted = False
        try:
            self._stopped(item.agent, detail)
            self.gate.check(item.agent, CAPABILITY, detail)
            self._event(item, "accepted")
            accepted = True
            receipt = self.editor.apply(
                item.edit, authorize=lambda _p: self._still_allowed(item.agent)
            )
        except Denied:
            self._put(item)
            raise
        except Exception as error:
            self._put(item)
            self._note(item.agent, "fallito", detail, str(error)[:300])
            if accepted:
                self._event(item, "open")  # la plancia non resta su «accepted»
            raise
        item = self._put(replace(item, state="applied", receipt=receipt))
        self._note(item.agent, "applicata", detail)
        self._event(item, "applied")
        return item

    def rollback(self, proposal_id: str, *, actor: str = "") -> Proposal:
        """Ripristina il file com'era prima di `apply`.

        Deciso dal capo (`actor="capo"`) passa anche con freno tirato o permesso spento:
        resta nel registro. Chiesto dall'agente vale lo stesso permesso di `apply`.
        """
        boss = actor == "capo"
        item = self._take(proposal_id, "applied", busy="applying")
        detail = f"ripristina proposta {item.id} su {item.path}"
        receipt = item.receipt
        if receipt is None:  # pragma: no cover - «applied» ha sempre la ricevuta
            self._put(item)
            raise ProposalError("ricevuta mancante")
        try:
            if boss:
                self.editor.rollback(receipt, authorize=lambda _r: True)
            else:
                self._stopped(item.agent, detail)
                self.gate.check(item.agent, CAPABILITY, detail)
                self.editor.rollback(receipt, authorize=lambda _r: self._still_allowed(item.agent))
        except Denied:
            self._put(item)
            raise
        except Exception as error:
            self._put(item)
            self._note(item.agent, "fallito", detail, str(error)[:300], actor=actor)
            raise
        # Lo schema non ha uno stato «rolled_back»: il cambio arriva come edit.live (fonte native).
        item = self._put(replace(item, state="rolled_back"))
        self._note(item.agent, "ripristinata", detail, actor=actor)
        return item
