"""Semantic Fusion, livello 4: intenti e composizione (SPEC 005 §4-6; SPEC 002 §5.2-5.3; S10a).

`compose` controlla gli intenti contro il diff vero (le dichiarazioni non sono
fidate), trova le contraddizioni fra requisiti, unisce con `weave_fusion.fuse`,
se serve chiede un candidato a un mediatore e controlla le dipendenze
(`weave_fusion_deps`). Il risultato al massimo e' un CANDIDATE, mai verificato:
`VERIFIED_BY_GATES` lo produce solo `weave_fusion_gates.FusionGate`.

Requisiti, test ed effetti stanno nella `FrozenSpec` (di chi possiede la SPEC), non
nell'intento dell'agente: l'agente cita solo gli identificativi. Una contraddizione
si vede solo se la SPEC dichiara `requires` e `forbids`.
"""

from __future__ import annotations

import hashlib
import json
import textwrap
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from types import SimpleNamespace

from .weave_fusion import (
    ConflictClass,
    FusionProposal,
    Outcome,
    ResolutionTicket,
    changed_symbols,
    fuse,
    normalize_path,
    outside_symbols,
    symbol_texts,
)
from .weave_fusion_deps import DependencyFindings, analyze
from .weave_fusion_symbols import language_of, parses_cleanly
from .weave_rules import SENSITIVE_WORDS, policy_gates, protected_reason

OPERATIONS = (
    "add_symbol", "replace_symbol", "delete_symbol", "edit_config", "rewrite_document",
    "replace_binary",
)  # fmt: skip
_OWNER_WORDS = ("permission", "permess", "authoriz", "autorizz", "policy")
# cambiano il modo in cui girano i test: anche se nuovi, li guarda un revisore
_TEST_CONFIG = ("pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml", "package.json")
_REVIEW_WORDS = (*_OWNER_WORDS, *SENSITIVE_WORDS, "password", "credential", "token")
_TEST_DIRS = ("tests", "test", "testing", "__tests__", "__mocks__", "spec")
_JS_TEST_MARKS = (".test.", ".spec.")


def is_test_file(path: str) -> bool:
    """Riconosce i test come pytest (`test_*.py`, `*_test.py`) e come i runner JS."""
    parts = normalize_path(path).lower().split("/")
    name = parts[-1]
    stem = name.rsplit(".", 1)[0]
    return (
        any(part in _TEST_DIRS for part in parts[:-1])
        or name.startswith(("test_", "conftest"))
        or stem.endswith("_test")
        or (language_of(name) not in ("", "python") and any(m in name for m in _JS_TEST_MARKS))
    )


class VerdictState(str, Enum):
    CANDIDATE = "CANDIDATE"  # composto, non ancora provato
    VERIFIED_BY_GATES = "VERIFIED_BY_GATES"
    HOLD = "HOLD"
    SERIAL = "SERIAL"
    REJECTED = "REJECTED"
    STALE = "STALE"


class Strategy(str, Enum):
    """Le quattro strade di §6."""

    AUTOMATIC = "AUTOMATIC"
    MEDIATED = "MEDIATED"
    SEQUENTIAL = "SEQUENTIAL"
    OWNER_DECISION = "OWNER_DECISION"


def blob_hash(data: bytes | None) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest() if data is not None else ""


def digest_of(value: object) -> str:
    return blob_hash(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def revision(files: Mapping[str, bytes | None]) -> str:
    """La revisione di un'istantanea: impronta del manifesto (percorso, contenuto)."""
    return digest_of(sorted((p, blob_hash(d)) for p, d in files.items() if d is not None))


def fingerprint(path: str, data: bytes | None, symbol: str = "") -> str:
    """Impronta di un simbolo prima del cambiamento (di tutto il file se `symbol` e' vuoto)."""
    if not symbol:
        return blob_hash(data)
    text = symbol_texts(path, data).get(symbol)
    return blob_hash(text.encode("utf-8")) if text is not None else ""


@dataclass(frozen=True)
class Requirement:
    req_id: str
    tests: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()  # effetti richiesti
    forbids: tuple[str, ...] = ()  # effetti proibiti


@dataclass(frozen=True)
class FrozenSpec:
    spec_id: str
    requirements: tuple[Requirement, ...] = ()
    preserved: tuple[str, ...] = ()  # comportamento di prima, da provare sempre

    @property
    def digest(self) -> str:
        return digest_of(asdict(self))

    def get(self, req_id: str) -> Requirement | None:
        return next((r for r in self.requirements if r.req_id == req_id), None)


@dataclass(frozen=True)
class Operation:
    path: str
    op: str
    symbol: str = ""  # vuoto = tutto il file
    fingerprint: str = ""  # obbligatoria se il bersaglio esiste gia'
    payload_hash: str = ""


@dataclass(frozen=True)
class Intent:
    author: str
    requirement_ids: tuple[str, ...]
    operations: tuple[Operation, ...]
    base_revision: str
    spec_hash: str
    risk_tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class MediationRequest:
    base: Mapping[str, bytes]
    a: Mapping[str, bytes | None]
    b: Mapping[str, bytes | None]
    requirements: tuple[Requirement, ...]
    tickets: tuple[ResolutionTicket, ...]


@dataclass(frozen=True)
class MediationResult:
    mediator: str
    files: Mapping[str, bytes]
    matrix: Mapping[str, Sequence[str]]  # requisito -> test


Mediator = Callable[[MediationRequest], MediationResult]


@dataclass(frozen=True)
class Composition:
    state: VerdictState
    strategy: Strategy
    reason: str
    base_revision: str = ""
    spec_hash: str = ""
    candidate: Mapping[str, bytes | None] = field(default_factory=dict)
    candidate_revision: str = ""
    conflicts: tuple[ConflictClass, ...] = ()
    tickets: tuple[ResolutionTicket, ...] = ()
    requirement_ids: tuple[str, ...] = ()
    authors: tuple[str, ...] = ()
    intents: tuple[Intent, ...] = ()  # il gate ne ricava i requisiti e ricontrolla il diff
    mediator: str = ""
    risk_tags: tuple[str, ...] = ()
    needs_review: bool = False
    needs_owner: bool = False
    public_api_changed: tuple[str, ...] = ()
    invalidation: str = "targeted"
    order: tuple[str, ...] = ()  # per la strada sequenziale

    def to_dict(self) -> dict:
        data = {name: getattr(self, name) for name in self.__dataclass_fields__}
        data.update(
            state=self.state.value,
            strategy=self.strategy.value,
            candidate={path: blob_hash(value) for path, value in self.candidate.items()},
            conflicts=[item.value for item in self.conflicts],
            tickets=[item.to_dict() for item in self.tickets],
            intents=[asdict(item) for item in self.intents],
        )
        return data


def candidate_revision_of(snapshot, candidate, spec_hash: str) -> str:
    return digest_of([revision({**snapshot, **candidate}), revision(snapshot), spec_hash])


# --- Livello 4: intenti -------------------------------------------------------------


def _intent_problem(snapshot, proposal: FusionProposal, claim: Intent, spec: FrozenSpec) -> str:
    """Il primo motivo per cui l'intento non corrisponde al diff vero ('' se corrisponde)."""
    if not claim.author.strip():
        return "Manca chi propone."
    if not claim.requirement_ids or any(spec.get(r) is None for r in claim.requirement_ids):
        return "La proposta non cita requisiti presenti nella SPEC."
    for operation in claim.operations:
        if operation.op not in OPERATIONS:
            return f"Operazione sconosciuta su {operation.path}."
        data = proposal.files.get(operation.path)
        if operation.payload_hash and operation.payload_hash != blob_hash(data):
            return f"Il contenuto dichiarato per {operation.path} non e' quello presentato."
        before = snapshot.get(operation.path)
        if before is None or operation.op == "add_symbol":
            continue
        if operation.fingerprint != fingerprint(operation.path, before, operation.symbol):
            return f"L'impronta di partenza di {operation.path} {operation.symbol} non torna."
    return undeclared_change(snapshot, proposal.files, claim.operations)


def undeclared_change(snapshot, files, operations: Sequence[Operation]) -> str:
    """La prima parte del diff che nessuna operazione dichiara ('' se e' tutto dichiarato)."""
    for path, data in files.items():
        before = snapshot.get(path)
        if data == before:
            continue
        declared = [op.symbol for op in operations if op.path == path]
        if not declared:
            return f"La proposta tocca {path} senza dichiararlo."
        if "" in declared:
            continue
        found = changed_symbols(path, before or b"", data or b"")
        if found is None:
            continue
        for name in (*found[0], *found[1]):
            if not any(name == d or name.startswith(d + ".") for d in declared):
                return f"La proposta tocca anche `{name}` in {path} senza dichiararlo."
        if outside_symbols(path, before or b"") != outside_symbols(path, data or b""):
            return (
                f"La proposta cambia righe fuori dalle funzioni in {path} (import, chiamate di "
                "modulo): va dichiarato tutto il file."
            )
    return ""


def _contradictions(spec: FrozenSpec, a: Intent, b: Intent) -> tuple[str, ...]:
    def effects(claim: Intent) -> tuple[set[str], set[str]]:
        found = [spec.get(r) for r in claim.requirement_ids]
        return (
            {e for r in found if r for e in r.requires},
            {e for r in found if r for e in r.forbids},
        )

    need_a, ban_a = effects(a)
    need_b, ban_b = effects(b)
    return tuple(sorted((need_a & ban_b) | (need_b & ban_a)))


# --- Rischio ------------------------------------------------------------------------


@dataclass(frozen=True)
class Risk:
    review: bool
    owner: bool


def _gates_of(path: str, source: str) -> set[str]:
    return set(policy_gates(SimpleNamespace(file=path, payload=source), source))


def risk_of(snapshot: Mapping[str, bytes], candidate: Mapping[str, bytes | None]) -> Risk:
    """Auth, pagamenti, segreti, permessi, rete e test toccati: decide il diff, non l'agente."""
    review = owner = False
    for path, data in candidate.items():
        before = snapshot.get(path)
        if data == before:
            continue
        found = changed_symbols(path, before or b"", data or b"")
        names = (*found[0], *found[1]) if found else ()
        words = " ".join((path, *names)).lower()
        owner = owner or any(word in words for word in _OWNER_WORDS)
        review = review or any(word in words for word in _REVIEW_WORDS)
        # un test nuovo puo' cambiare il comportamento degli altri (monkeypatch globale, uscita)
        review = review or is_test_file(path) or path.lower().split("/")[-1] in _TEST_CONFIG
        if language_of(path) == "python" and data is not None:
            new_text = data.decode("utf-8", "replace")
            gates = _gates_of(path, new_text) - _gates_of(
                path, (before or b"").decode("utf-8", "replace")
            )
            texts = symbol_texts(path, data)
            for name in names:
                gates |= set(
                    policy_gates(
                        SimpleNamespace(file=path, payload=textwrap.dedent(texts.get(name, ""))),
                        new_text,
                    )
                )
            review = review or bool(gates)
    return Risk(review, owner)


# --- Composizione -------------------------------------------------------------------


def path_problem(snapshot, files: Mapping[str, bytes | None]) -> str:
    existing = {normalize_path(path).casefold(): path for path in snapshot}
    for path in files:
        if protected_reason(path):
            return f"{path}: file protetto, non si tocca con una fusione."
        known = existing.get(normalize_path(path).casefold())
        if known is not None and known != path:
            return f"{path} si scrive diversamente dal file esistente {known}."
    return ""


def compose(
    snapshot: Mapping[str, bytes],
    side_a: tuple[FusionProposal, Intent],
    side_b: tuple[FusionProposal, Intent],
    spec: FrozenSpec,
    *,
    mediator: Mediator | None = None,
) -> Composition:
    """Unisce due proposte con i loro intenti. `snapshot` e' tutto il progetto alla base."""
    (proposal_a, claim_a), (proposal_b, claim_b) = side_a, side_b
    base_rev = revision(snapshot)
    ids = tuple(sorted({*claim_a.requirement_ids, *claim_b.requirement_ids, *spec.preserved}))
    common = Composition(
        VerdictState.HOLD,
        Strategy.OWNER_DECISION,
        "",
        base_rev,
        spec.digest,
        requirement_ids=ids,
        authors=(claim_a.author, claim_b.author),
        intents=(claim_a, claim_b),
        risk_tags=tuple(sorted({*claim_a.risk_tags, *claim_b.risk_tags})),
    )

    def stop(state, reason, **extra) -> Composition:
        return replace(common, state=state, reason=reason, **extra)

    for claim in (claim_a, claim_b):
        if claim.spec_hash != spec.digest or claim.base_revision != base_rev:
            return stop(
                VerdictState.STALE,
                "La proposta e' nata su un'altra base o un'altra SPEC: va ripreparata.",
                conflicts=(ConflictClass.STALE_PROOF,),
            )
    for proposal, claim in (side_a, side_b):
        problem = path_problem(snapshot, proposal.files) or _intent_problem(
            snapshot, proposal, claim, spec
        )
        if problem:
            return stop(VerdictState.REJECTED, problem)
    if not proposal_a.files and not proposal_b.files:
        return stop(VerdictState.REJECTED, "Le proposte non cambiano nessun file.")
    report = fuse(snapshot, proposal_a, proposal_b)
    if report.outcome is Outcome.REJECTED:
        return stop(VerdictState.REJECTED, report.reason)
    conflicts = {item.conflict_class for item in report.files} - {ConflictClass.NO_OVERLAP}
    risk = risk_of(snapshot, proposal_a.files)
    other = risk_of(snapshot, proposal_b.files)
    risk = Risk(risk.review or other.review, risk.owner or other.owner)
    if risk.owner:
        conflicts.add(ConflictClass.POLICY_CONFLICT)
    common = replace(common, needs_review=risk.review, needs_owner=risk.owner)
    clash = _contradictions(spec, claim_a, claim_b)
    if clash:
        return stop(
            VerdictState.HOLD,
            "Requisiti incompatibili (" + ", ".join(clash) + "): decide il proprietario.",
            conflicts=tuple(sorted(conflicts | {ConflictClass.INVARIANT_CONFLICT})),
            tickets=report.tickets,
        )
    if report.outcome is Outcome.SERIAL:
        return stop(
            VerdictState.SERIAL,
            "Prima la proposta A, poi la B ripreparata e provata sulla nuova base.",
            strategy=Strategy.SEQUENTIAL,
            conflicts=tuple(sorted(conflicts)),
            order=(proposal_a.name, proposal_b.name),
        )
    common = replace(common, conflicts=tuple(sorted(conflicts)), tickets=report.tickets)
    candidate = {
        item.path: item.candidate for item in report.files if item.outcome is Outcome.AUTO_CANDIDATE
    }
    held = [item for item in report.files if item.outcome is Outcome.HOLD]
    strategy, who = Strategy.AUTOMATIC, ""
    if held:
        if any(item.conflict_class is ConflictClass.SCHEMA_CONFLICT for item in held):
            return stop(
                VerdictState.HOLD,
                "Migrazioni o lockfile da entrambe le parti: si applicano una alla volta e si provano.",
                strategy=Strategy.SEQUENTIAL,
                order=(proposal_a.name, proposal_b.name),
                invalidation="project",
            )
        if mediator is None or any(
            item.conflict_class is not ConflictClass.SYMBOL_OVERLAP for item in held
        ):
            return stop(VerdictState.HOLD, report.reason)
        request = MediationRequest(
            dict(snapshot),
            dict(proposal_a.files),
            dict(proposal_b.files),
            tuple(r for r in map(spec.get, ids) if r),
            report.tickets,
        )
        try:
            result = mediator(request)
            problem = _mediation_problem(snapshot, side_a, side_b, held, result, request)
        except Exception:  # noqa: BLE001  modello esterno o risposta malformata: il ticket resta
            return stop(VerdictState.HOLD, "Il mediatore non ha dato un candidato leggibile.")
        if not problem and (risk.review or risk.owner) and result.mediator in common.authors:
            problem = "Su codice delicato il mediatore non puo' essere uno dei due autori."
        if problem:
            return stop(VerdictState.HOLD, problem, strategy=Strategy.MEDIATED)
        candidate.update(result.files)
        strategy, who = Strategy.MEDIATED, result.mediator
    found: DependencyFindings = analyze(snapshot, (proposal_a.files, proposal_b.files), candidate)
    if found.drifts:
        return stop(
            VerdictState.HOLD,
            " ".join(found.drifts),
            strategy=Strategy.SEQUENTIAL,
            conflicts=tuple(sorted(conflicts | {ConflictClass.INTERFACE_DRIFT})),
            public_api_changed=found.public_api_changed,
            invalidation=found.scope,
        )
    return stop(
        VerdictState.CANDIDATE,
        "Candidato da provare con i gate.",
        strategy=strategy,
        mediator=who,
        candidate=candidate,
        candidate_revision=candidate_revision_of(snapshot, candidate, spec.digest),
        public_api_changed=found.public_api_changed,
        invalidation=found.scope,
    )


def _mediation_problem(snapshot, side_a, side_b, held, result, request) -> str:
    """Il candidato C e' un terzo diff, completo e senza aggiunte non chieste."""
    if not result.mediator.strip():
        return "Il mediatore non si e' identificato."
    if set(result.files) != {item.path for item in held}:
        return "Il mediatore ha toccato file diversi da quelli in conflitto."
    for requirement in request.requirements:
        listed = set(result.matrix.get(requirement.req_id, ()))
        if not listed or not set(requirement.tests) <= listed:
            return f"Nella matrice del mediatore mancano le prove di {requirement.req_id}."
    for path, data in result.files.items():
        before = snapshot.get(path)
        versions = [before, side_a[0].files.get(path), side_b[0].files.get(path)]
        if data in versions:
            return f"{path}: il candidato ripete una delle versioni invece di comporle."
        if not parses_cleanly(path, data.decode("utf-8", "replace")):
            return f"{path}: il candidato non si legge con il parser."
        wanted: set[str] = set()
        added: set[str] = set()
        for version in versions[1:]:
            diff = changed_symbols(path, before or b"", version or b"")
            if diff:
                wanted |= {*diff[0], *diff[1]}
                added |= set(diff[1])
        mine = changed_symbols(path, before or b"", data)
        if mine is None or not {*mine[0], *mine[1]} <= wanted:
            return f"{path}: il candidato cambia parti che nessuna proposta ha chiesto."
        present = set(symbol_texts(path, data))
        kept = set(symbol_texts(path, versions[1])) & set(symbol_texts(path, versions[2]))
        lost = (added | kept) - present
        if lost:
            return f"{path}: nel candidato sparisce " + ", ".join(sorted(lost)) + "."
    return ""
