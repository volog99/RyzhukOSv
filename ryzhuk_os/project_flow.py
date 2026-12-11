"""Un progetto dall'inizio alla fine (spec plancia e squadra, 6bis; tappa S19).

`ProjectFlow` tiene insieme il motore dei flussi (`WorkflowEngine`, che fa rispettare
porte e fasi su ogni transizione della radice) e la coda del capo (`OwnerInbox`, che lega
ogni ok all'impronta del documento). Il progetto e' un work order radice; gli incarichi
sono work order figli con `parent_id` e `project_id` uguali all'id della radice.

Interfaccia piccola: `create`, `advance`, `propose`, `approve`, `fail`, `add_task`,
`state`, `order`, `timeline`. Ogni errore verso chi chiama e' un `PolicyError` con un
messaggio in italiano.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from ryzhuk_os.approval_digest import ApprovalBinding
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.project import (
    PHASE_ORDER,
    ApprovalGate,
    ProjectPhase,
    ProjectPhaseState,
)
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
)
from ryzhuk_os.contracts.workflow import WorkflowTransition
from ryzhuk_os.durable import (
    PolicyError,
    ValidationError,
    WorkflowEngine,
    can_transition,
    normalize_status,
)
from ryzhuk_os.owner_inbox import InboxItem, OwnerInbox

__all__ = ["ProjectFlow"]

# Prova richiesta alla consegna, se chi crea il progetto non ne indica altre.
DEFAULT_EVIDENCE = ("test@1",)
# Uscite di un fallimento, in ordine di preferenza (spec 6bis: `failed` o `rolled_back`).
FAILURE_EXITS = ("failed", "rolled_back")
_MAX_ID = 80
# Una spec vera sta ben sotto; oltre si rifiuta, mai tagliata: l'impronta copre tutto il testo.
MAX_TEXT = 200_000
# Obiettivi e ruoli stanno nel work order: testi corti.
_MAX_SHORT = 2000
# Chiave del checkpoint che porta il documento proposto (testo, porta, impronta).
DOCUMENT_KEY = "project_document"
# Come la rotta di `server.py`: `[A-Za-z0-9_-]+`, solo ASCII.
_ID_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")


def _id(nome: str, valore: Any) -> str:
    testo = str(valore or "").strip()
    if not testo:
        raise PolicyError(f"{nome}: serve un identificativo non vuoto")
    if len(testo) > _MAX_ID or not set(testo) <= _ID_CHARS:
        raise PolicyError(
            f"{nome}: solo lettere senza accenti, cifre, '-' e '_' (al massimo {_MAX_ID})"
        )
    return testo


def _text(nome: str, valore: Any, limit: int = _MAX_SHORT) -> str:
    testo = str(valore or "").strip()
    if not testo:
        raise PolicyError(f"{nome}: serve un testo non vuoto")
    if len(testo) > limit:
        raise PolicyError(f"{nome}: testo troppo lungo (al massimo {limit} caratteri)")
    try:
        testo.encode("utf-8")
    except UnicodeEncodeError:
        raise PolicyError(f"{nome}: il testo contiene caratteri non validi") from None
    return testo


class ProjectFlow:
    def __init__(self, engine: WorkflowEngine, inbox: OwnerInbox, *, actor: str = "capo") -> None:
        self.engine = engine
        self.inbox = inbox
        self.actor = actor

    # ------------------------------------------------------------- lettura

    def order(self, project_id: str) -> WorkOrder | None:
        return self.engine.restore(str(project_id or ""))

    def state(self, project_id: str) -> ProjectPhaseState | None:
        return self.engine.project_state(str(project_id or ""))

    def _root(self, project_id: str) -> tuple[WorkOrder, ProjectPhaseState]:
        state = self.state(project_id)
        order = self.order(project_id)
        if state is None or order is None or state.project_id != order.id:
            raise PolicyError("progetto sconosciuto: " + str(project_id or "")[:_MAX_ID])
        return order, state

    # ----------------------------------------------------------- scrittura

    def create(
        self,
        project_id: str,
        objective: str,
        *,
        required_evidence: tuple[str, ...] = DEFAULT_EVIDENCE,
    ) -> WorkOrder:
        """Un progetto nuovo in `draft`, fase `request`."""
        pid = _id("progetto", project_id)
        goal = _text("obiettivo", objective)
        if self.engine.store.latest_checkpoint(pid) is not None:
            raise PolicyError("esiste gia' un lavoro con questo id: " + pid)
        order = WorkOrder(
            id=pid,
            project_id=pid,
            requesting_office=Office.DIRECTION,
            owning_office=Office.DIRECTION,
            responsible_role="Project Governor",
            objective=goal,
            acceptance_criteria=(goal,),
            required_evidence=tuple(required_evidence) or DEFAULT_EVIDENCE,
            risk_level=RiskLevel.LOW,
            data_classification=DataClassification.INTERNAL,
            correlation_id=pid,
        )
        return self.engine.save_project_checkpoint(
            order, project_id=pid, state=ProjectPhaseState(project_id=pid)
        )

    def advance(
        self,
        project_id: str,
        target: str,
        *,
        evidence: tuple[str, ...] = (),
        reviews: tuple[str, ...] = (),
        reason: str = "",
    ) -> WorkOrder:
        """Un passo della radice; il motore controlla porte, fasi e policy."""
        order, _state = self._root(project_id)
        try:
            status = normalize_status(str(target or "").strip())
        except ValidationError:
            raise PolicyError("stato di arrivo sconosciuto: " + str(target or "")[:40]) from None
        motivo = str(reason or "").strip()
        if motivo:
            motivo = _text("motivo", motivo)
        transition = WorkflowTransition(
            id=uuid.uuid4().hex,
            work_order_id=order.id,
            actor=self.actor,
            target_status=status,
            evidence=tuple(_text("prova", item) for item in evidence),
            reason=motivo,
        )
        return self.engine.apply(order, transition, aggiungi_reviews=tuple(reviews))

    def propose(self, project_id: str, gate: str, document: str) -> InboxItem:
        """Il documento di una porta: impronta nel checkpoint e voce nella coda del capo."""
        order, state = self._root(project_id)
        porta = self._gate(gate)
        text = _text("documento", document, MAX_TEXT)
        digest = ApprovalBinding(order.id, porta.value, text).digest()
        try:
            new_state = state.with_document(porta, digest)
        except ContractValidationError as error:
            raise PolicyError(str(error)) from None
        superseded = state.documents.get(porta.value, "")
        self.engine.save_project_checkpoint(
            order,
            project_id=order.id,
            state=new_state,
            extra={DOCUMENT_KEY: {"gate": porta.value, "hash": digest, "text": text}},
        )
        if superseded and superseded != digest:
            old = self.inbox.get(self._item_id(order.id, porta, superseded))
            if old is not None and old.state == "pending":
                self._inbox_act(old.id, "deny")
        return self.inbox.enqueue(
            InboxItem(
                id=self._item_id(order.id, porta, digest),
                kind="approval",
                resource_ref=f"project:{order.id}:{porta.value}",
                resource_hash=digest,
                detail=f"ok del capo: {porta.value} del progetto {order.id}",
            )
        )

    def approve(self, project_id: str, item_id: str) -> ProjectPhaseState:
        """L'ok del capo sulla voce che ha visto, solo se l'impronta e' ancora quella attuale."""
        order, state = self._root(project_id)
        item = self.inbox.get(str(item_id or ""))
        if item is None or not item.resource_ref.startswith(f"project:{order.id}:"):
            raise PolicyError("voce sconosciuta per questo progetto")
        porta = self._gate(item.resource_ref.rsplit(":", 1)[-1])
        current = state.documents.get(porta.value, "")
        if item.resource_hash != current:
            raise PolicyError("ok su una versione vecchia del documento: rifiutato")
        if item.state != "pending":
            raise PolicyError("questa voce e' gia' stata decisa")
        try:
            new_state = state.with_approval(porta, current)
        except ContractValidationError as error:
            raise PolicyError(str(error)) from None
        detail = json.dumps(
            {"progetto": order.id, "porta": porta.value, "impronta": current},
            ensure_ascii=False,
        )
        self.engine.save_project_checkpoint(
            order,
            project_id=order.id,
            state=new_state,
            ledger_action="progetto.ok",
            detail=detail,
            why="ok del capo legato all'impronta del documento",
        )
        self._inbox_act(item.id, "approve", current)
        return new_state

    def fail(self, project_id: str, reason: str) -> WorkOrder:
        """Un fallimento chiude con `failed` o `rolled_back`, mai in silenzio."""
        motivo = _text("motivo", reason)
        order, _state = self._root(project_id)
        current = normalize_status(order.status)
        for exit_status in FAILURE_EXITS:
            if can_transition(current, exit_status):
                return self.advance(order.id, exit_status, reason=motivo)
        raise PolicyError(
            "da " + current + " il progetto non puo' fallire: decide il capo "
            "(rifiuto o annullamento)"
        )

    def add_task(self, project_id: str, task_id: str, objective: str, role: str) -> WorkOrder:
        """Un incarico figlio, solo dopo l'ok della spec (fase `plan` o successive)."""
        order, state = self._root(project_id)
        if PHASE_ORDER.index(state.phase) < PHASE_ORDER.index(ProjectPhase.PLAN):
            raise PolicyError("gli incarichi si creano dopo l'ok della spec")
        tid = _id("incarico", task_id)
        if self.engine.store.latest_checkpoint(tid) is not None:
            raise PolicyError("esiste gia' un lavoro con questo id: " + tid)
        goal = _text("obiettivo", objective)
        child = WorkOrder(
            id=tid,
            project_id=order.id,
            parent_id=order.id,
            requesting_office=Office.DIRECTION,
            owning_office=Office.DIRECTION,
            responsible_role=_text("ruolo", role)[:_MAX_ID],
            objective=goal,
            acceptance_criteria=(goal,),
            required_evidence=order.required_evidence,
            risk_level=order.risk_level,
            data_classification=order.data_classification,
            correlation_id=order.correlation_id,
        )
        return self.engine.save_project_checkpoint(
            child, project_id=order.id, phase=ProjectPhase.EXECUTE.value
        )

    # ---------------------------------------------------------------- vista

    def timeline(self, project_id: str) -> dict[str, Any] | None:
        """La linea del tempo per la plancia: fasi, porte e passi della radice."""
        try:
            order, state = self._root(project_id)
        except PolicyError:
            return None
        status = normalize_status(order.status)
        index = PHASE_ORDER.index(state.phase)
        finished = status == "closed"
        phases = [
            {
                "phase": phase.value,
                "state": "done" if i < index or finished else ("current" if i == index else "todo"),
            }
            for i, phase in enumerate(PHASE_ORDER)
        ]
        documents = self._documents(order.id)
        gates = []
        for porta in ApprovalGate:
            digest = state.documents.get(porta.value, "")
            item_id = self._item_id(order.id, porta, digest) if digest else ""
            if not digest:
                gate_state = "missing"
            elif state.approved(porta):
                gate_state = "approved"
            else:
                gate_state = "pending"
            gates.append(
                {
                    "gate": porta.value,
                    "state": gate_state,
                    "itemId": item_id,
                    "document": documents.get((porta.value, digest), "") if digest else "",
                }
            )
        history: list[dict[str, Any]] = []
        for checkpoint in self.engine.store.checkpoints(order.id):
            if history and history[-1]["status"] == checkpoint.status:
                continue
            history.append(
                {
                    "status": checkpoint.status,
                    "phase": checkpoint.payload.get("phase", ""),
                    "at": checkpoint.created_at,
                }
            )
        return {
            "projectId": order.id,
            "objective": order.objective,
            "status": status,
            "phase": state.phase.value,
            "phases": phases,
            "gates": gates,
            "history": history,
        }

    # ------------------------------------------------------------- interni

    def _documents(self, project_id: str) -> dict[tuple[str, str], str]:
        """I testi proposti, per (porta, impronta): l'ultimo vince."""
        found: dict[tuple[str, str], str] = {}
        for checkpoint in self.engine.store.checkpoints(project_id):
            data = checkpoint.payload.get(DOCUMENT_KEY)
            if isinstance(data, dict):
                key = (str(data.get("gate") or ""), str(data.get("hash") or ""))
                found[key] = str(data.get("text") or "")
        return found

    def _inbox_act(self, item_id: str, action: str, current_hash: str = "") -> None:
        """La coda del capo, con gli errori tradotti in italiano."""
        try:
            self.inbox.act(item_id, action, current_hash)
        except (KeyError, ContractValidationError):
            raise PolicyError("la voce della coda non si puo' piu' decidere") from None

    @staticmethod
    def _gate(gate: Any) -> ApprovalGate:
        try:
            return ApprovalGate(str(gate or "").strip())
        except ValueError:
            raise PolicyError("porta sconosciuta: si usa idea, spec o product") from None

    @staticmethod
    def _item_id(project_id: str, gate: ApprovalGate, digest: str) -> str:
        return f"{project_id}:{gate.value}:{digest[len('sha256:') :][:12]}"
