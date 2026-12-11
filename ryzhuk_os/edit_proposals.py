"""Proposte di modifica ai file (S15b): proponi, rivedi, respingi, applica, ripristina.

Interfaccia piccola per le rotte della parte B. Nessun file del checkout cambia prima
dell'approvazione: `apply` e `rollback` passano da `Gate.check` (permesso «codice», che con
«chiedi» aspetta il capo) e solo dopo chiamano `NativeEditor`, che rifa' il compare-and-swap
e rispetta i lease. Ogni azione, anche rifiutata, lascia una riga nel registro firmato
(`Store.note_action`). Gli eventi `edit.proposal` usano solo gli stati dello schema
(`open`, `accepted`, `rejected`, `applied`, `rolled_back`).

Le proposte sopravvivono al riavvio (S15b parte B1): un file JSON nella cartella di stato di
`native_edit`, scritto in modo atomico sotto lo stesso lock dell'editor. Sul disco vanno solo
gli stati stabili: una proposta a meta' di `apply` torna `open` e non si riapplica da sola
(se il file era gia' stato scritto, il compare-and-swap di `apply` la ferma). Mai proposte su
file di segreti; il percorso riletto si ricontrolla come uno nuovo.
"""

# Idea da langchain-ai/agent-inbox/src/components/agent-inbox/components/interrupted-inbox-item.tsx
# (f1616f3, MIT): accetta, modifica, rispondi, ignora -> apply, revise, reject(why), reject.

from __future__ import annotations

import json
import re
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Callable

from . import permissions
from .gate import Denied
from .native_edit import (
    MAX_BYTES,
    STATE_DIR,
    EditProposal,
    EditReceipt,
    NativeEditError,
    NativeEditor,
    secret,
)

CAPABILITY = "codice"
STATES = ("open", "applying", "applied", "rejected", "rolled_back")
# Non `*.json`: `NativeEditor.recover` legge come journal ogni `*.json` della cartella di stato.
PROPOSALS_FILE = "proposals.store"
STORE_VERSION = 1
_STABLE = ("open", "applied", "rejected", "rolled_back")
_HALFWAY = ("accepted", "applying")  # a meta': senza ricevuta torna «open», con ricevuta «applied»
_ID = re.compile(r"^[0-9a-f]{32}$")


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
        self._stable: dict[str, Proposal] = {}  # cio' che va sul disco
        self._lock = threading.Lock()
        self._load()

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
        """Prende la proposta nello stato atteso; con `busy` la segna in lavorazione.

        Lo stato di lavorazione resta in memoria: sul disco rimane l'ultimo stato stabile.
        """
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
            if item.state in _STABLE and self._stable.get(item.id) != item:
                self._stable[item.id] = item
                self._save()
        return item

    # -- persistenza ---------------------------------------------------------

    def _secret(self, path: str) -> bool:
        try:
            return secret(path) or secret(self.editor.resolve(path))
        except NativeEditError:
            return True  # percorso non piu' valido: non va sul disco

    def _save(self) -> None:
        """Riscrive le proposte di questa squadra, tenendo quelle delle altre (sotto self._lock)."""
        mine = [
            dict(_dump(p), squad_id=self.squad_id)
            for p in self._stable.values()
            if not self._secret(p.path)
        ]
        # Stesso lock dei journal e dei lease di NativeEditor (interno condiviso di proposito).
        with self.editor._lock() as state:
            others = [
                row
                for row in self._read_rows(state / PROPOSALS_FILE)
                if row.get("squad_id") != self.squad_id
            ]
            data = {"version": STORE_VERSION, "proposals": others + mine}
            payload = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
            self.editor._atomic(state / PROPOSALS_FILE, payload)

    @staticmethod
    def _read_rows(path) -> list[dict]:
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            raise ProposalError("archivio delle proposte illeggibile: JSON non valido") from None
        if (
            not isinstance(data, dict)
            or data.get("version") != STORE_VERSION
            or not isinstance(data.get("proposals"), list)
            or not all(isinstance(row, dict) for row in data["proposals"])
        ):
            raise ProposalError("archivio delle proposte illeggibile: formato non riconosciuto")
        return data["proposals"]

    def _load(self) -> None:
        """Rilegge le proposte della squadra; con un archivio guasto non carica nulla."""
        if (self.editor.root / STATE_DIR / PROPOSALS_FILE).exists():
            with self.editor._lock() as state:
                rows = self._read_rows(state / PROPOSALS_FILE)
        else:
            rows = []
        items = {}
        for row in rows:
            if row.get("squad_id") != self.squad_id:
                continue
            try:
                item = self._parse(row)
            except (KeyError, TypeError, ValueError, NativeEditError) as error:
                raise ProposalError(f"archivio delle proposte manomesso: {error}") from None
            items[item.id] = item
        self._items = dict(items)
        self._stable = dict(items)

    def _parse(self, row: dict) -> Proposal:
        pid = row["id"]
        if not isinstance(pid, str) or not _ID.match(pid):
            raise ValueError("identificativo non valido")
        agent = row["agent"]
        if not isinstance(agent, dict) or not _text(agent.get("id")).strip():
            raise ValueError("agente mancante")
        edit = row["edit"]
        fields = ("work_order_id", "agent_id", "path", "updated_text", "diff", "workspace_id")
        if not isinstance(edit, dict) or not all(isinstance(edit.get(k), str) for k in fields):
            raise ValueError("proposta non valida")
        original = edit.get("original_sha256")
        if original is not None and not isinstance(original, str):
            raise ValueError("impronta non valida")
        if edit["workspace_id"] != self.editor.workspace_id:
            raise ValueError("workspace differente")
        if len(edit["updated_text"].encode("utf-8")) > MAX_BYTES:
            raise ValueError("testo troppo grande")
        # Il percorso riletto dal disco si controlla come uno nuovo (radice, link, riservati).
        if secret(edit["path"]) or secret(self.editor.resolve(edit["path"])):
            raise ValueError("file riservato")
        receipt = _receipt(row.get("receipt"), edit)
        state = row["state"]
        if state in _HALFWAY:
            state = "applied" if receipt is not None else "open"
        if state not in _STABLE:
            raise ValueError(f"stato sconosciuto «{_text(state)[:40]}»")
        if state in ("applied", "rolled_back") and receipt is None:
            raise ValueError("ricevuta mancante")
        why = row.get("why", "")
        if not isinstance(why, str):
            raise ValueError("motivo non valido")
        return Proposal(
            pid,
            _agent(agent),
            EditProposal(
                edit["work_order_id"],
                edit["agent_id"],
                edit["path"],
                original,
                edit["updated_text"],
                edit["diff"],
                edit["workspace_id"],
            ),
            state,
            why[:280],
            receipt,
        )

    # -- le azioni -----------------------------------------------------------

    def _open(self, agent: dict, path: str, make: Callable[[], EditProposal]) -> Proposal:
        if not isinstance(agent, dict) or not str(agent.get("id") or "").strip():
            raise ValueError("agente richiesto")
        # spec progetti 7.4: i segreti non finiscono nel diff; il rifiuto resta nel registro,
        # anche per un alias che il controllo del percorso rifiuta (`ENV~1:x`, `GIT~1/config`).
        detail = f"proposta su {str(path)[:200]}"
        try:
            resolved = self.editor.resolve(path) if not secret(path) else ""
        except NativeEditError as error:
            self._note(agent, "rifiutato", detail, str(error)[:300])
            raise ProposalError(f"percorso rifiutato: {error}") from None
        if not resolved or secret(resolved):
            why = "file riservato: niente proposte su segreti e chiavi"
            self._note(agent, "rifiutato", detail, why)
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
        item = self._put(replace(item, state="rolled_back"))
        self._note(item.agent, "ripristinata", detail, actor=actor)
        self._event(item, "rolled_back")
        return item


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _agent(agent: dict) -> dict:
    """Solo cio' che serve a registro e permessi: niente credenziali o istruzioni sul disco."""
    params = agent.get("params")
    if not isinstance(params, dict):
        params = {}
    permits = params.get("permessi")
    kept: dict = {"id": _text(agent.get("id")), "name": _text(agent.get("name"))}
    kept["params"] = {"permessi": dict(permits)} if isinstance(permits, dict) else {}
    return kept


def _dump(item: Proposal) -> dict:
    edit = item.edit
    receipt = item.receipt
    return {
        "id": item.id,
        "agent": _agent(item.agent),
        "state": item.state,
        "why": item.why,
        "edit": {
            "work_order_id": edit.work_order_id,
            "agent_id": edit.agent_id,
            "path": edit.path,
            "original_sha256": edit.original_sha256,
            "updated_text": edit.updated_text,
            "diff": edit.diff,
            "workspace_id": edit.workspace_id,
        },
        "receipt": None
        if receipt is None
        else {
            "transaction_id": receipt.transaction_id,
            "work_order_id": receipt.work_order_id,
            "agent_id": receipt.agent_id,
            "path": receipt.path,
            "before_sha256": receipt.before_sha256,
            "after_sha256": receipt.after_sha256,
            "status": receipt.status,
        },
    }


def _receipt(raw, edit: dict) -> EditReceipt | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("ricevuta non valida")
    keys = ("transaction_id", "work_order_id", "agent_id", "path", "after_sha256", "status")
    if not all(isinstance(raw.get(k), str) for k in keys):
        raise ValueError("ricevuta non valida")
    before = raw.get("before_sha256")
    if before is not None and not isinstance(before, str):
        raise ValueError("ricevuta non valida")
    if (raw["path"], raw["work_order_id"], raw["agent_id"]) != (
        edit["path"],
        edit["work_order_id"],
        edit["agent_id"],
    ) or not _ID.match(raw["transaction_id"]):
        raise ValueError("ricevuta di un'altra proposta")
    return EditReceipt(
        raw["transaction_id"],
        raw["work_order_id"],
        raw["agent_id"],
        raw["path"],
        before,
        raw["after_sha256"],
        raw["status"],
    )
