"""Intent-Bound Code Transaction (IBCT): ogni modifica è una transazione con contratto.

SPEC Weave 002 §1-2 (un solo stato autorevole; Weave gestisce file e transazioni,
Ryzhuk OS decide chi fa cosa e con quali permessi), §4 (stati e revisione) e §17
(dimostratore). Idee da weave/crates/weave-cli/src/land.rs (Apache-2.0) e dal
prototipo `weave_prototype_v0.1.py`, riscritte.

Il libro NON scrive da solo: l'ultimo passo passa dal `WeaveGateway`, che
accetta solo con l'approvazione del proprietario. Permessi e registro restano
quelli autorevoli: ogni passaggio di stato esce come evento (`on_event`) e chi
costruisce il libro lo collega al registro.
"""

from __future__ import annotations

import ast
import hashlib
import json
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .weave_gateway import FileProposal, WeaveConflict, WeaveGateway

DRAFT = "DRAFT"
PROPOSED = "PROPOSED"
PRECHECKED = "PRECHECKED"
STAGED = "STAGED"
VERIFIED = "VERIFIED"
APPROVED = "APPROVED"
COMMITTED = "COMMITTED"
REJECTED = "REJECTED"
CONFLICT = "CONFLICT"
STALE = "STALE"
CANCELLED = "CANCELLED"
ROLLED_BACK = "ROLLED_BACK"

MAIN_PATH = (DRAFT, PROPOSED, PRECHECKED, STAGED, VERIFIED, APPROVED, COMMITTED)
OUTCOMES = (REJECTED, CONFLICT, STALE, CANCELLED, ROLLED_BACK)
STATES = MAIN_PATH + OUTCOMES
TERMINAL = (COMMITTED, REJECTED, CONFLICT, STALE, CANCELLED, ROLLED_BACK)

# Dallo stato X si va avanti di uno, oppure a un esito alternativo.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    state: (MAIN_PATH[index + 1],) + (REJECTED, CONFLICT, STALE, CANCELLED)
    for index, state in enumerate(MAIN_PATH[:-1])
}
TRANSITIONS[COMMITTED] = (ROLLED_BACK,)
for _end in (REJECTED, CONFLICT, STALE, CANCELLED, ROLLED_BACK):
    TRANSITIONS[_end] = ()
TRANSITIONS[DRAFT] = (PROPOSED, CANCELLED)

MAX_PAYLOAD_BYTES = 200_000
SUPPORTED_OPERATIONS = ("replace_symbol",)


class IbctError(ValueError):
    """Transazione non valida o passaggio non permesso (messaggio in italiano)."""


def digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def project_revision(files: Mapping[str, str], params: str = "") -> str:
    """Revisione = hash del manifesto canonico (percorso, hash) + parametri (§4.2)."""
    manifest = sorted((str(path), digest(text)) for path, text in files.items())
    return digest(
        json.dumps({"files": manifest, "params": params}, sort_keys=True, ensure_ascii=False)
    )


def _find_function(source: str, name: str) -> tuple[int, int, str]:
    """Righe [inizio, fine) e testo di una funzione top-level (decorator inclusi)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        raise IbctError("il file non e' Python valido: non si puo' cercare il simbolo") from error
    hits = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    ]
    if len(hits) != 1:
        raise IbctError(f"il simbolo {name!r} non c'e' oppure e' ambiguo")
    node = hits[0]
    first = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
    end = node.end_lineno or node.lineno
    lines = source.splitlines(keepends=True)
    return first, end, "".join(lines[first:end])


def symbol_hash(source: str, name: str) -> str:
    return digest(_find_function(source, name)[2])


def _relative_ok(name: str) -> bool:
    """Percorso relativo dentro il progetto, valido anche su Windows (`/x`, `C:x`)."""
    path = Path(name)
    if name[:1] in ("/", "\\") or path.is_absolute() or path.drive:
        return False
    return bool(path.parts) and not any(part in ("..", "", ".") for part in path.parts)


def _flag(value: object) -> bool:
    if not isinstance(value, bool):
        raise IbctError("requires_approval e' vero o falso")
    return value


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise IbctError(f"{label} e' obbligatorio")
    return value.strip()


def _texts(value: object, label: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise IbctError(f"{label} e' un elenco di testi")
    return tuple(_text(item, label) for item in value)


@dataclass(frozen=True)
class IbctTransaction:
    """La transazione di §4, appiattita. `payload` e' il testo della funzione nuova."""

    transaction_id: str
    task_id: str
    spec_id: str
    spec_version: int
    requirements: tuple[str, ...]
    agent_id: str
    role: str
    base_revision: str
    file: str
    symbol: str
    symbol_hash: str
    intent: str
    payload: str
    invariants: tuple[str, ...] = ()
    requested_gates: tuple[str, ...] = ()
    requires_approval: bool = False
    idempotency_key: str = ""
    state: str = DRAFT
    reason: str = ""
    candidate_revision: str = ""
    staged_digest: str = ""

    @classmethod
    def from_dict(cls, data: Mapping) -> "IbctTransaction":
        """Costruisce dalla forma JSON di §4 (spec/agent/base/operations annidati)."""
        if not isinstance(data, Mapping):
            raise IbctError("la transazione e' un oggetto")
        spec, agent, base = (data.get(key) or {} for key in ("spec", "agent", "base"))
        if not all(isinstance(part, Mapping) for part in (spec, agent, base)):
            raise IbctError("spec, agent e base sono oggetti")
        operations = data.get("operations")
        if not isinstance(operations, (list, tuple)) or len(operations) != 1:
            raise IbctError("serve esattamente una operazione")
        operation = operations[0]
        if not isinstance(operation, Mapping) or operation.get("kind") not in SUPPORTED_OPERATIONS:
            raise IbctError("operazione non supportata: per ora solo replace_symbol")
        version = spec.get("version", 0)
        if isinstance(version, bool) or not isinstance(version, int):
            raise IbctError("la versione dello SPEC e' un numero intero")
        return cls(
            transaction_id=str(data.get("transaction_id") or "").strip(),
            task_id=_text(data.get("task_id"), "il compito"),
            spec_id=_text(spec.get("id"), "lo SPEC"),
            spec_version=version,
            requirements=_texts(spec.get("requirements"), "i requisiti"),
            agent_id=_text(agent.get("id"), "l'agente"),
            role=_text(agent.get("role"), "il ruolo"),
            base_revision=_text(base.get("project_revision"), "la revisione di partenza"),
            file=_text(base.get("file"), "il file"),
            symbol=_text(base.get("symbol"), "il simbolo"),
            symbol_hash=_text(base.get("symbol_hash"), "l'hash del simbolo"),
            intent=_text(data.get("intent"), "l'intento"),
            payload=_text(operation.get("payload"), "il codice proposto"),
            invariants=_texts(data.get("invariants"), "gli invarianti"),
            requested_gates=_texts(data.get("requested_gates"), "i controlli"),
            requires_approval=_flag(data.get("requires_approval", False)),
            idempotency_key=str(data.get("idempotency_key") or "").strip(),
        )

    def validate(self) -> None:
        """Controlli di forma (precheck di schema): chiamato alla proposta."""
        if not self.requirements:
            raise IbctError("ogni incarico fa riferimento ad almeno un requisito (SPEC-to-Code)")
        if not _relative_ok(self.file):
            raise IbctError("il file deve stare dentro il progetto (percorso relativo)")
        if len(self.payload.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise IbctError("il codice proposto e' troppo grande")

    def to_dict(self) -> dict:
        return {
            "transaction_id": self.transaction_id,
            "task_id": self.task_id,
            "spec": {
                "id": self.spec_id,
                "version": self.spec_version,
                "requirements": list(self.requirements),
            },
            "agent": {"id": self.agent_id, "role": self.role},
            "base": {
                "project_revision": self.base_revision,
                "file": self.file,
                "symbol": self.symbol,
                "symbol_hash": self.symbol_hash,
            },
            "intent": self.intent,
            "operations": [
                {"kind": "replace_symbol", "target": self.symbol, "payload": self.payload}
            ],
            "invariants": list(self.invariants),
            "requested_gates": list(self.requested_gates),
            "requires_approval": self.requires_approval,
            "idempotency_key": self.idempotency_key,
            "state": self.state,
            "reason": self.reason,
            "candidate_revision": self.candidate_revision,
        }


class IbctBook:
    """Libro delle transazioni su un progetto: stati, CAS e commit dal gateway."""

    def __init__(
        self,
        root: str | Path,
        *,
        gateway: WeaveGateway | None = None,
        on_event: Callable[[dict], None] | None = None,
        approval_check: Callable[[IbctTransaction, str], bool] | None = None,
    ) -> None:
        self.root = Path(root).resolve(strict=True)
        self._gateway = gateway or WeaveGateway(self.root)
        self._on_event = on_event
        # Verifica dell'approvazione prodotta dal Gate (cablaggio in S07/S08).
        # Senza, nessuna transazione si approva: sicuro di base.
        self._approval_check = approval_check
        self._lock = threading.RLock()
        self._items: dict[str, IbctTransaction] = {}
        self._keys: dict[str, str] = {}

    # ---- lettura -------------------------------------------------------
    def transactions(self) -> list[IbctTransaction]:
        with self._lock:
            return list(self._items.values())

    def get(self, transaction_id: str) -> IbctTransaction:
        with self._lock:
            if transaction_id not in self._items:
                raise IbctError("transazione sconosciuta")
            return self._items[transaction_id]

    def current_text(self, relative: str) -> str:
        """Testo autorevole di un file del progetto (solo file regolari dentro la radice)."""
        item = Path(relative)
        if not _relative_ok(relative):
            raise IbctError("il file deve stare dentro il progetto (percorso relativo)")
        unresolved = self.root.joinpath(item)
        if unresolved.is_symlink():
            raise IbctError("i collegamenti simbolici non sono ammessi")
        target = unresolved.resolve()
        if not target.is_relative_to(self.root) or not target.is_file():
            raise IbctError("il file non esiste nel progetto")
        try:
            return target.read_bytes().decode("utf-8")
        except UnicodeDecodeError as error:
            raise IbctError("il file non e' testo UTF-8") from error

    def revision(self, files: Iterable[str]) -> str:
        """Revisione del progetto, limitata ai file indicati."""
        return project_revision({name: self.current_text(name) for name in sorted(set(files))})

    # ---- passaggi ------------------------------------------------------
    def _move(
        self, tx: IbctTransaction, new_state: str, reason: str = "", **changes: Any
    ) -> IbctTransaction:
        if new_state not in TRANSITIONS.get(tx.state, ()):
            raise IbctError(f"da {tx.state} non si puo' passare a {new_state}")
        tx = replace(tx, state=new_state, reason=reason, **changes)
        self._items[tx.transaction_id] = tx
        if self._on_event:
            try:
                self._on_event(
                    {
                        "event": f"weave.transaction.{new_state.lower()}",
                        "transaction_id": tx.transaction_id,
                        "task_id": tx.task_id,
                        "agent_id": tx.agent_id,
                        "file": tx.file,
                        "symbol": tx.symbol,
                        "reason": reason,
                    }
                )
            except Exception:  # noqa: BLE001 - il registro non ferma lo stato gia' scritto
                pass
        return tx

    def propose(self, tx: IbctTransaction) -> IbctTransaction:
        """DRAFT -> PROPOSED. Stessa chiave di idempotenza = stessa transazione."""
        with self._lock:
            if tx.idempotency_key and tx.idempotency_key in self._keys:
                return self._items[self._keys[tx.idempotency_key]]
            tx.validate()
            if not tx.transaction_id:
                tx = replace(tx, transaction_id=f"weave-tx-{len(self._items) + 1:04d}")
            if tx.transaction_id in self._items:
                raise IbctError("esiste gia' una transazione con questo identificativo")
            tx = replace(tx, state=DRAFT)
            self._items[tx.transaction_id] = tx
            if tx.idempotency_key:
                self._keys[tx.idempotency_key] = tx.transaction_id
            return self._move(tx, PROPOSED)

    def precheck(self, transaction_id: str) -> IbctTransaction:
        """PROPOSED -> PRECHECKED, oppure STALE (simbolo cambiato) o REJECTED."""
        with self._lock:
            tx = self.get(transaction_id)
            try:
                current = self.current_text(tx.file)
                current_hash = symbol_hash(current, tx.symbol)
                self._parse_replacement(tx)
            except IbctError as error:
                return self._move(tx, REJECTED, str(error))
            if current_hash != tx.symbol_hash:
                return self._move(tx, STALE, "il simbolo e' stato cambiato da un'altra modifica")
            return self._move(tx, PRECHECKED)

    @staticmethod
    def _parse_replacement(tx: IbctTransaction) -> str:
        try:
            tree = ast.parse(tx.payload)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
            raise IbctError("il codice proposto non e' Python valido") from error
        if (
            len(tree.body) != 1
            or not isinstance(tree.body[0], (ast.FunctionDef, ast.AsyncFunctionDef))
            or tree.body[0].name != tx.symbol
        ):
            raise IbctError("il codice proposto deve contenere solo la funzione indicata")
        return tx.payload.rstrip() + "\n"

    def stage(self, transaction_id: str) -> IbctTransaction:
        """PRECHECKED -> STAGED: costruisce il candidato sul testo autorevole di ora."""
        with self._lock:
            tx = self.get(transaction_id)
            if tx.state != PRECHECKED:
                raise IbctError(f"da {tx.state} non si puo' passare a {STAGED}")
            try:
                candidate, current = self._candidate(tx)
            except IbctError as error:
                return self._move(tx, STALE, str(error))
            if candidate == current:
                return self._move(tx, REJECTED, "la proposta non cambia nulla")
            return self._move(
                tx,
                STAGED,
                candidate_revision=project_revision({tx.file: candidate}),
                staged_digest=digest(current),
            )

    def _candidate(self, tx: IbctTransaction) -> tuple[str, str]:
        current = self.current_text(tx.file)
        if symbol_hash(current, tx.symbol) != tx.symbol_hash:
            raise IbctError("il simbolo e' cambiato: serve ricostruire la proposta")
        first, end, _ = _find_function(current, tx.symbol)
        lines = current.splitlines(keepends=True)
        replacement = self._parse_replacement(tx)
        if "\r\n" in current:
            replacement = replacement.replace("\n", "\r\n")
        return "".join(lines[:first]) + replacement + "".join(lines[end:]), current

    def verify(self, transaction_id: str, passed_gates: Iterable[str]) -> IbctTransaction:
        """STAGED -> VERIFIED, se tutti i controlli richiesti sono passati sul candidato."""
        with self._lock:
            tx = self.get(transaction_id)
            if isinstance(passed_gates, str):
                raise IbctError("i controlli superati sono un elenco di testi")
            passed = set(passed_gates)
            missing = [gate for gate in tx.requested_gates if gate not in passed]
            if tx.state != STAGED:
                raise IbctError(f"da {tx.state} non si puo' passare a {VERIFIED}")
            if self._moved_on(tx):
                return self._move(tx, STALE, "il file e' cambiato durante i test: da ricostruire")
            if missing:
                return self._move(tx, REJECTED, "controlli non superati: " + ", ".join(missing))
            return self._move(tx, VERIFIED)

    def approve(self, transaction_id: str, approved_by: str) -> IbctTransaction:
        """VERIFIED -> APPROVED, solo se il controllo del Gate conferma l'approvatore.

        L'approvatore non puo' essere l'agente che ha proposto.
        """
        by = _text(approved_by, "chi approva")
        with self._lock:
            tx = self.get(transaction_id)
            if by == tx.agent_id:
                raise IbctError("chi propone non puo' approvare la propria modifica")
            if self._approval_check is None:
                raise IbctError("nessun controllo di approvazione collegato: non si approva")
            if self._approval_check(tx, by) is not True:
                raise IbctError("l'approvazione non e' stata concessa")
            return self._move(tx, APPROVED, f"approvata da {by}")

    def _moved_on(self, tx: IbctTransaction) -> bool:
        try:
            return digest(self.current_text(tx.file)) != tx.staged_digest
        except IbctError:
            return True

    def commit(self, transaction_id: str) -> IbctTransaction:
        """APPROVED -> COMMITTED con controllo CAS: se il file e' cambiato, STALE."""
        with self._lock:
            tx = self.get(transaction_id)
            if tx.state != APPROVED:
                raise IbctError(f"da {tx.state} non si puo' passare a {COMMITTED}")
            if self._moved_on(tx):
                return self._move(tx, STALE, "il file e' cambiato dopo la verifica: da ricostruire")
            try:
                candidate, current = self._candidate(tx)
                proposal = FileProposal(
                    tx.transaction_id,
                    tx.agent_id,
                    tx.task_id,
                    tx.file,
                    current.replace("\r\n", "\n"),
                    candidate.replace("\r\n", "\n"),
                    tx.requirements,
                )
                self._gateway.apply(
                    proposal,
                    owner_approved=True,  # l'approvazione e' gia' stata verificata in approve()
                    expected_sha256=tx.staged_digest.removeprefix("sha256:"),
                )
            except WeaveConflict:
                return self._move(tx, STALE, "il file e' cambiato dopo la verifica: da ricostruire")
            except IbctError as error:
                return self._move(tx, REJECTED, str(error))
            except PermissionError:
                return self._move(tx, REJECTED, "il gateway non permette di scrivere questo file")
            except (OSError, ValueError):
                return self._move(tx, REJECTED, "la scrittura non e' riuscita: il file e' intatto")
            return self._move(
                tx,
                COMMITTED,
                candidate_revision=project_revision({tx.file: self.current_text(tx.file)}),
            )

    def cancel(self, transaction_id: str, reason: str = "annullata") -> IbctTransaction:
        """Annulla: le prove registrate restano, la transazione non e' piu' attiva."""
        with self._lock:
            return self._move(self.get(transaction_id), CANCELLED, reason)
