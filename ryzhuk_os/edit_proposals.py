"""Proposte di modifica ai file (S15b): proponi, rivedi, respingi, applica, ripristina.

Interfaccia piccola per le rotte della parte B. Nessun file del checkout cambia prima
dell'approvazione: `apply` e `rollback` passano da `Gate.check` (permesso «codice», che con
«chiedi» aspetta il capo) e solo dopo chiamano `NativeEditor`, che rifa' il compare-and-swap
e rispetta i lease. Ogni azione, anche rifiutata, lascia una riga nel registro firmato
(`Store.note_action`). Gli eventi `edit.proposal` usano solo gli stati dello schema
(`open`, `accepted`, `rejected`, `applied`, `rolled_back`).

Le proposte sopravvivono al riavvio (S15b parte B1): un file JSON nella cartella di stato di
`native_edit`, scritto in modo atomico sotto lo stesso lock dell'editor. Sul disco vanno solo
gli stati stabili: una proposta a meta' di `apply` torna `open` e non si riapplica da sola.
Al caricamento i journal di `native_edit` dicono cosa e' successo davvero: un file gia' scritto
(o gia' ripristinato) prima del crash riporta la proposta ad `applied` (o `rolled_back`).
Mai proposte su file di segreti; il percorso riletto si ricontrolla come uno nuovo; una riga
guasta resta sul disco com'e', messa da parte con il motivo in `problems`. Dell'agente si
salvano solo id e nome: i permessi si rileggono dallo `Store` a ogni `apply` e `rollback`.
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
    digest,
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
# Agenti di sistema senza riga in `agents`: i loro permessi vengono dalle loro manopole.
_SYSTEM_AGENTS: dict[str, Callable[..., dict]] = {
    permissions.ASSISTANT_AGENT_ID: permissions.assistant_agent,
    permissions.MANAGER_AGENT_ID: permissions.manager_agent,
}
_UNKNOWN = object()  # impronta del file non leggibile al caricamento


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
    # Intento di ripristino salvato prima di scrivere: solo con questo, al caricamento, un file
    # tornato a `before` vale come ripristino (altrimenti puo' averlo riscritto un altro).
    undoing: bool = False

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
        self._set_aside: list[dict] = []  # righe guaste di questa squadra: restano sul disco
        self.problems: list[str] = []  # in italiano, per il pannello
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

    def _current_agent(self, item: Proposal, detail: str, actor: str = "") -> dict:
        """L'agente con i permessi di adesso (Store o manopola di sistema), mai quelli salvati.

        Un agente che non c'e' piu' e' rifiutato, con o senza riavvio.
        """
        agent_id = str(item.agent.get("id") or "")
        system = _SYSTEM_AGENTS.get(agent_id)
        if system is not None:
            return system(self.gate.store)
        fresh = self.gate.store.agent(agent_id)
        if isinstance(fresh, dict):
            return fresh
        why = "l'agente della proposta non c'e' piu'"
        self._note(item.agent, "rifiutato", detail, why, actor=actor)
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
        if secret(path):
            return True
        try:
            return secret(self.editor.resolve(path))
        except NativeEditError:
            return False  # non e' un segreto: alla rilettura la riga sara' messa da parte

    def _save(self) -> None:
        """Riscrive le proposte di questa squadra, tenendo quelle delle altre (sotto self._lock)."""
        mine: list[dict] = []
        for item in self._stable.values():
            if self._secret(item.path):
                problem = f"proposta {item.id} su file riservato: non salvata"
                if problem not in self.problems:
                    self.problems.append(problem)
                continue
            mine.append(dict(_dump(item), squad_id=self.squad_id))
        # le righe messe da parte vanno dopo le attive; quelle con un id attivo si scartano
        active = {row["id"] for row in mine}
        mine += [row for row in self._set_aside if row.get("id") not in active]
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
        """Rilegge le proposte della squadra e le riallinea ai journal di `native_edit`.

        Archivio illeggibile: `ProposalError` e nulla caricato. Riga guasta: messa da parte
        (resta sul disco com'e') con il motivo in `problems`; le altre si caricano.
        """
        if not (self.editor.root / STATE_DIR / PROPOSALS_FILE).exists():
            return
        with self.editor._lock() as state:
            rows = self._read_rows(state / PROPOSALS_FILE)
            journals = _journals(state)
            paths = {row["edit"].get("path") for row in rows if _has_edit(row)}
            current = {path: self._digest_now(path) for path in paths if isinstance(path, str)}
        items: dict[str, Proposal] = {}
        for row in rows:
            if row.get("squad_id") != self.squad_id:
                continue
            try:
                item = self._parse(row)
                if item.id in items:
                    raise ValueError("proposta ripetuta")
            except (KeyError, TypeError, ValueError, NativeEditError) as error:
                self._set_aside.append(row)
                self.problems.append(f"archivio delle proposte manomesso: {error}")
                continue
            items[item.id] = item
        changed = _reconcile(items, journals, current)
        self._items = dict(items)
        self._stable = dict(items)
        if changed:
            with self._lock:
                self._save()

    def _digest_now(self, path: str):
        """Impronta del file adesso (sotto il lock dell'editor), o `_UNKNOWN`."""
        try:
            return digest(self.editor._read(self.editor._path(path)))
        except (OSError, NativeEditError):
            return _UNKNOWN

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
        if agent["id"] != edit["agent_id"]:
            raise ValueError("agente diverso da quello della modifica")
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
        undoing = row.get("undoing", False)
        if not isinstance(undoing, bool) or (undoing and state != "applied"):
            raise ValueError("intento di ripristino non valido")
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
            undoing,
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
            agent = self._current_agent(item, detail)
            self._stopped(agent, detail)
            self.gate.check(agent, CAPABILITY, detail)
            self._event(item, "accepted")
            accepted = True
            receipt = self.editor.apply(item.edit, authorize=lambda _p: self._still_allowed(agent))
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
        with self._lock:  # l'intento va sul disco prima che il file cambi
            self._stable[item.id] = replace(item, undoing=True)
            try:
                self._save()
            except Exception:
                # niente intento sul disco: la proposta resta «applied», com'era
                self._stable[item.id] = item
                self._items[item.id] = item
                raise
        try:
            if boss:
                self.editor.rollback(receipt, authorize=lambda _r: True)
            else:
                agent = self._current_agent(item, detail, actor=actor)
                self._stopped(agent, detail)
                self.gate.check(agent, CAPABILITY, detail)
                self.editor.rollback(receipt, authorize=lambda _r: self._still_allowed(agent))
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
    """Solo id e nome: niente credenziali, istruzioni o permessi sul disco (non firmato)."""
    return {"id": _text(agent.get("id")), "name": _text(agent.get("name"))}


def _journals(state) -> dict[str, dict]:
    """I journal di `NativeEditor` (sola lettura, sotto il suo lock); i guasti si ignorano."""
    found: dict[str, dict] = {}
    for manifest in state.glob("*.json"):
        try:
            row = json.loads(manifest.read_text("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            found[row["id"]] = row
    return found


def _has_edit(row: dict) -> bool:
    return isinstance(row.get("edit"), dict)


def _reconcile(items: dict[str, Proposal], journals: dict[str, dict], current: dict) -> bool:
    """Riallinea lo stato a cio' che i journal e il file dicono successo davvero.

    `open` con un journal dello stesso cambio: `committed` -> `applied`, `rolled_back` ->
    `rolled_back`, `prepared` -> `applied` solo se il file ha gia' l'impronta nuova (come
    `NativeEditor.recover`). `applied`: journal `rolled_back`, o intento di ripristino
    salvato e file gia' tornato a `before`, -> `rolled_back`. Niente si riscrive sul checkout. True se qualcosa cambia.
    """
    used = {p.receipt.transaction_id for p in items.values() if p.receipt is not None}
    changed = False
    for pid, item in list(items.items()):
        now = current.get(item.path, _UNKNOWN)
        if item.state == "applied" and item.receipt is not None:
            receipt = item.receipt
            row = journals.get(receipt.transaction_id) or {}
            undone = row.get("status") == "rolled_back" or (
                item.undoing and now == receipt.before_sha256
            )
            if undone:
                items[pid] = replace(item, state="rolled_back", undoing=False)
                changed = True
            elif item.undoing:  # il ripristino non e' arrivato sul file: resta applicata
                items[pid] = replace(item, undoing=False)
                changed = True
            continue
        if item.state != "open":
            continue
        edit = item.edit
        wanted = digest(edit.updated_text.encode("utf-8"))
        for tid, row in sorted(journals.items()):
            status = row.get("status")
            if tid in used or status not in ("committed", "rolled_back", "prepared"):
                continue
            if status == "prepared" and now != wanted:
                continue  # la scrittura non e' arrivata: resta aperta
            if (
                row.get("path"),
                row.get("agent_id"),
                row.get("work_order_id"),
                row.get("before"),
                row.get("after"),
            ) != (edit.path, edit.agent_id, edit.work_order_id, edit.original_sha256, wanted):
                continue
            receipt = EditReceipt(
                tid,
                edit.work_order_id,
                edit.agent_id,
                edit.path,
                edit.original_sha256,
                wanted or "",
                "committed",
            )
            state = "rolled_back" if status == "rolled_back" else "applied"
            items[pid] = replace(item, state=state, receipt=receipt)
            used.add(tid)
            changed = True
            break
    return changed


def _dump(item: Proposal) -> dict:
    edit = item.edit
    receipt = item.receipt
    return {
        "id": item.id,
        "agent": _agent(item.agent),
        "state": item.state,
        "why": item.why,
        "undoing": item.undoing,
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
