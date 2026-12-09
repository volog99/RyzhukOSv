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
import os
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .weave_claims import EDIT_EXCLUSIVE
from .weave_feed import CausalFeed, Journal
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

# Classi di sovrapposizione. Idea da weave/crates/weave-core/src/v2/classify.rs
# (Apache-2.0), riscritta: NO_OVERLAP e SYMBOL_OVERLAP come li' (§5.1, §5.2); in piu'
# API_OVERLAP per file diversi che cambiano la stessa interfaccia (§16.4).
NO_OVERLAP = "NO_OVERLAP"
SYMBOL_OVERLAP = "SYMBOL_OVERLAP"
API_OVERLAP = "API_OVERLAP"

REGIME_SYMBOLS = "symbols"  # codice analizzabile: un claim per simbolo (§5.1)
REGIME_DOCUMENT = "document"  # testo e SPEC: versione congelata, un autore per volta (§5.4)
REGIME_OPAQUE = "opaque"  # binari, lockfile, ecc.: proprieta' per file (§5.5)
_DOCUMENT_SUFFIXES = (".md", ".txt", ".rst")

# §12: gli agenti non toccano repo di controllo, segreti, permessi, gate e il codice di Weave.
PROTECTED_DIRS = (
    ".git",
    ".github",
    ".githooks",
    ".clinerules",
    ".claude",
    ".cline",
    "data",
    "vault",
)
PROTECTED_FILES = ("permissions.py", "gate.py", "ledger.py", "vault.py", "store.py", ".env")
SENSITIVE_WORDS = ("auth", "payment", "pagament", "migrat", "secret", "security")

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


def file_regime(relative: str) -> str:
    """Regime di collaborazione di un file, dal tipo (§5.1, §5.4, §5.5)."""
    suffix = Path(relative).suffix.lower()
    if suffix == ".py":
        return REGIME_SYMBOLS
    return REGIME_DOCUMENT if suffix in _DOCUMENT_SUFFIXES else REGIME_OPAQUE


def protected_reason(relative: str) -> str:
    """Motivo per cui un percorso non si tocca con una patch (vuoto se e' libero)."""
    parts = [part.lower() for part in Path(str(relative).replace("\\", "/")).parts]
    if any(part in PROTECTED_DIRS for part in parts):
        return "percorso protetto: repo di controllo, dati o regole"
    name = parts[-1] if parts else ""
    if name in PROTECTED_FILES or (name.startswith("weave_") and name.endswith(".py")):
        return "file protetto: permessi, gate, registro, segreti o codice di Weave"
    return ""


def claim_plan(tx: "IbctTransaction") -> tuple[str, str]:
    """Risorsa e modalita' del claim che serve a una transazione, secondo il regime."""
    if file_regime(tx.file) == REGIME_SYMBOLS:
        return f"symbol:{tx.file}::{tx.symbol}", EDIT_EXCLUSIVE
    return f"file:{tx.file}", EDIT_EXCLUSIVE


def _top_functions(source: str) -> dict[str, ast.AST]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return {}
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _called(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                names.add(func.id)
            elif isinstance(func, ast.Attribute):
                names.add(func.attr)
    return names


def _signature(node: ast.AST) -> str:
    returns = getattr(node, "returns", None)
    return ast.dump(node.args) + (ast.dump(returns) if returns else "")  # type: ignore[attr-defined]


def dependency_hashes(source: str, name: str) -> tuple[tuple[str, str], ...]:
    """Hash delle funzioni dello stesso file che il simbolo chiama (i vincoli da cui dipende)."""
    functions = _top_functions(source)
    node = functions.get(name)
    if node is None:
        return ()
    return tuple(
        sorted(
            (callee, symbol_hash(source, callee))
            for callee in _called(node)
            if callee in functions and callee != name
        )
    )


def affected_symbols(source: str, name: str) -> tuple[str, ...]:
    """Funzioni dello stesso file che chiamano il simbolo."""
    return tuple(
        sorted(
            other
            for other, node in _top_functions(source).items()
            if other != name and name in _called(node)
        )
    )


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
    rebased_from: str = ""
    dependencies: tuple[tuple[str, str], ...] = ()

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
            "rebased_from": self.rebased_from,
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
        journal: Journal | None = None,
        feed: CausalFeed | None = None,
        project: str = "",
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
        self._journal = journal
        self._feed = feed
        self._project = project or self.root.name
        self._spec_versions: dict[str, int] = {}
        if journal is not None:
            self.recover()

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
        self._record(tx)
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

    def _record(self, tx: IbctTransaction) -> None:
        """Scrive nel diario prima di cambiare lo stato in memoria (§11)."""
        if self._journal is not None:
            self._journal.append(
                {
                    "ibct": "state",
                    "tx": tx.to_dict(),
                    "staged_digest": tx.staged_digest,
                    "dependencies": [list(pair) for pair in tx.dependencies],
                }
            )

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
            tx = replace(tx, state=DRAFT, dependencies=self._dependencies_now(tx))
            self._items[tx.transaction_id] = tx
            if tx.idempotency_key:
                self._keys[tx.idempotency_key] = tx.transaction_id
            return self._move(tx, PROPOSED)

    def precheck(self, transaction_id: str) -> IbctTransaction:
        """PROPOSED -> PRECHECKED, oppure STALE (simbolo cambiato) o REJECTED."""
        with self._lock:
            tx = self.get(transaction_id)
            reason = protected_reason(tx.file)
            if reason:
                return self._move(tx, REJECTED, reason)
            if any(word in tx.file.lower() for word in SENSITIVE_WORDS) and not tx.requested_gates:
                return self._move(tx, REJECTED, "codice sensibile: servono controlli obbligatori")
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
            for other in self._items.values():
                if (
                    other.transaction_id != tx.transaction_id
                    and other.state in (STAGED, VERIFIED, APPROVED)
                    and self.classify(tx.transaction_id, other.transaction_id) == API_OVERLAP
                ):
                    return self._move(
                        tx,
                        CONFLICT,
                        f"cambia l'interfaccia usata da {other.transaction_id}: da mediare",
                    )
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
            if self._spec_moved(tx):
                return self._move(tx, STALE, "lo SPEC ha una versione nuova: da ricostruire")
            if self._moved_on(tx):
                return self._move(tx, STALE, "il file e' cambiato durante i test: da ricostruire")
            if self._feed is not None:
                stale = self._feed.stale_runs([tx.symbol, *(name for name, _ in tx.dependencies)])
                if stale:
                    raise IbctError("serve un nuovo test prima di integrare: " + ", ".join(stale))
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
            if self._spec_moved(tx):
                return self._move(tx, STALE, "lo SPEC ha una versione nuova: da ricostruire")
            if self._moved_on(tx):
                return self._move(tx, STALE, "il file e' cambiato dopo la verifica: da ricostruire")
            try:
                candidate, current = self._candidate(tx)
                if self._journal is not None:
                    self._journal.append(
                        {
                            "ibct": "commit_started",
                            "transaction_id": tx.transaction_id,
                            "candidate_revision": project_revision({tx.file: candidate}),
                        }
                    )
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
            return self._finish_commit(tx)

    def _finish_commit(self, tx: IbctTransaction) -> IbctTransaction:
        text = self.current_text(tx.file)
        revision = project_revision({tx.file: text})
        if self._feed is not None:
            # evento prima dello stato: dopo un arresto la ripartenza lo ripubblica uguale
            self._feed.symbol_updated(
                event_id=f"{tx.transaction_id}:symbol.updated",
                project=self._project,
                revision=revision,
                path=tx.file,
                symbol=tx.symbol,
                requirements=tx.requirements,
                affected_symbols=affected_symbols(text, tx.symbol),
            )
        return self._move(tx, COMMITTED, candidate_revision=revision)

    def _spec_moved(self, tx: IbctTransaction) -> bool:
        """Una SPEC approvata e' una versione congelata: se ne esce una nuova, si invalida (§5.4)."""
        return self._spec_versions.get(tx.spec_id, tx.spec_version) > tx.spec_version

    def bump_spec(self, spec_id: str, version: int) -> list[str]:
        """Nuova versione dello SPEC: le transazioni aperte sulla vecchia diventano STALE."""
        spec_id = _text(spec_id, "lo SPEC")
        if isinstance(version, bool) or not isinstance(version, int):
            raise IbctError("la versione dello SPEC e' un numero intero")
        with self._lock:
            self._spec_versions[spec_id] = max(version, self._spec_versions.get(spec_id, 0))
            hit = []
            for tx in list(self._items.values()):
                if (
                    tx.spec_id == spec_id
                    and tx.state not in TERMINAL
                    and tx.spec_version < version
                    and STALE in TRANSITIONS[tx.state]
                ):
                    self._move(tx, STALE, "lo SPEC ha una versione nuova: da ricostruire")
                    hit.append(tx.transaction_id)
            return hit

    # ---- stesso file, ricostruzione, protezioni ------------------------
    def _dependencies_now(self, tx: IbctTransaction) -> tuple[tuple[str, str], ...]:
        try:
            return dependency_hashes(self.current_text(tx.file), tx.symbol)
        except IbctError:
            return ()

    def classify(self, first_id: str, second_id: str) -> str:
        """NO_OVERLAP, SYMBOL_OVERLAP o API_OVERLAP fra due transazioni."""
        with self._lock:
            first, second = self.get(first_id), self.get(second_id)
            if first.file == second.file and first.symbol == second.symbol:
                return SYMBOL_OVERLAP
            if self._api_break(first, second) or self._api_break(second, first):
                return API_OVERLAP
            return NO_OVERLAP

    def _api_break(self, changer: IbctTransaction, user: IbctTransaction) -> bool:
        try:
            old = _top_functions(self.current_text(changer.file)).get(changer.symbol)
            new = _top_functions(changer.payload).get(changer.symbol)
            used = _top_functions(user.payload).get(user.symbol)
        except IbctError:
            return False
        if old is None or new is None or used is None:
            return False
        return _signature(old) != _signature(new) and changer.symbol in _called(used)

    def rebase(self, transaction_id: str) -> IbctTransaction:
        """Ricostruisce una transazione STALE sulla revisione di ora (§5.1).

        Serve che il simbolo e cio' da cui dipende non siano cambiati; la nuova
        transazione riparte da PRECHECKED e rifa' stage e controlli.
        """
        with self._lock:
            old = self.get(transaction_id)
            if old.state != STALE:
                raise IbctError("si ricostruisce solo una transazione STALE")
            for other in self._items.values():
                if other.rebased_from == old.transaction_id:
                    return other
            if self._spec_moved(old):
                raise IbctError(
                    "lo SPEC e' cambiato: serve una proposta nuova sulla versione nuova"
                )
            current = self.current_text(old.file)
            if symbol_hash(current, old.symbol) != old.symbol_hash:
                raise IbctError(
                    "lo stesso simbolo e' stato cambiato: serve mediare o ripianificare"
                )
            if dependency_hashes(current, old.symbol) != old.dependencies:
                raise IbctError(
                    "e' cambiato qualcosa da cui il simbolo dipende: serve ripianificare"
                )
            key = f"{old.idempotency_key}:rebase:{old.transaction_id}"
            fresh = replace(
                old,
                transaction_id="",
                base_revision=self.revision([old.file]),
                idempotency_key=key,
                state=DRAFT,
                reason="",
                candidate_revision="",
                staged_digest="",
                rebased_from=old.transaction_id,
            )
            made = self.propose(fresh)
            return self.precheck(made.transaction_id)

    def reconnect(self, agent_id: str) -> list[str]:
        """Un agente remoto si riconnette: la sua base va riconciliata prima del commit (§16.10)."""
        with self._lock:
            hit = []
            for tx in list(self._items.values()):
                if (
                    tx.agent_id == agent_id
                    and tx.state not in TERMINAL
                    and STALE in TRANSITIONS[tx.state]
                ):
                    self._move(tx, STALE, "riconnessione: la base va riconciliata")
                    hit.append(tx.transaction_id)
            return hit

    def history(self, transaction_id: str) -> list[dict]:
        """Passaggi di stato di una transazione, dal diario (§16.12)."""
        if self._journal is None:
            return []
        return [
            {"state": r["tx"]["state"], "reason": r["tx"]["reason"]}
            for r in self._journal.read()
            if r.get("ibct") == "state" and r["tx"]["transaction_id"] == transaction_id
        ]

    # ---- ripartenza ----------------------------------------------------
    def recover(self) -> dict:
        """Rilegge il diario: scarta le fasi a meta' e riespone solo stati completi (§11)."""
        summary: dict[str, Any] = {"restored": 0, "discarded": [], "completed": []}
        if self._journal is None:
            return summary
        records = self._journal.read()
        started: dict[str, str] = {}
        with self._lock:
            for record in records:
                if record.get("ibct") == "commit_started":
                    started[record["transaction_id"]] = record["candidate_revision"]
                elif record.get("ibct") == "state":
                    try:
                        tx = IbctTransaction.from_dict(record["tx"])
                    except (IbctError, KeyError):
                        continue
                    info = record["tx"]
                    tx = replace(
                        tx,
                        transaction_id=info["transaction_id"],
                        state=info["state"],
                        reason=info.get("reason", ""),
                        candidate_revision=info.get("candidate_revision", ""),
                        staged_digest=record.get("staged_digest", ""),
                        rebased_from=info.get("rebased_from", ""),
                        dependencies=tuple(tuple(p) for p in record.get("dependencies", [])),
                    )
                    self._items[tx.transaction_id] = tx
                    if tx.idempotency_key:
                        self._keys[tx.idempotency_key] = tx.transaction_id
                    if tx.state in TERMINAL:
                        started.pop(tx.transaction_id, None)
                    self._spec_versions[tx.spec_id] = max(
                        tx.spec_version, self._spec_versions.get(tx.spec_id, 0)
                    )
            summary["restored"] = len(self._items)
            for tx in list(self._items.values()):
                if tx.state in TERMINAL or tx.state in (PROPOSED, PRECHECKED):
                    continue
                revision = started.get(tx.transaction_id)
                if revision and self._file_revision(tx.file) == revision:
                    self._finish_commit(tx)
                    summary["completed"].append(tx.transaction_id)
                elif STALE in TRANSITIONS[tx.state]:
                    self._move(tx, STALE, "interrotta da un arresto: da ricostruire")
                    summary["discarded"].append(tx.transaction_id)
            self._clean_staging()
        return summary

    def _file_revision(self, relative: str) -> str:
        try:
            return project_revision({relative: self.current_text(relative)})
        except IbctError:
            return ""

    def _clean_staging(self) -> None:
        for base, dirs, names in os.walk(self.root):
            dirs[:] = [name for name in dirs if name not in PROTECTED_DIRS]
            for name in names:
                if name.startswith(".weave-staging-"):
                    try:
                        os.unlink(os.path.join(base, name))
                    except OSError:
                        pass

    def cancel(self, transaction_id: str, reason: str = "annullata") -> IbctTransaction:
        """Annulla: le prove registrate restano, la transazione non e' piu' attiva."""
        with self._lock:
            return self._move(self.get(transaction_id), CANCELLED, reason)
