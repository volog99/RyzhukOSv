"""Semantic Fusion, livello 5: prove (SPEC 005 §7-9, §11; tappa S10a).

`FusionGate.verify` esegue le prove **lui** (nomi da un elenco fisso, comandi decisi
da chi costruisce il gate) e solo cosi' produce `VERIFIED_BY_GATES`.

Regola di §9: nessun VERIFIED senza test. La impone anche `Verdict` stesso, che
non si costruisce verificato senza le ricevute dei test richiesti. Non esiste
`PROVEN_CORRECT`: una suite verde non prova l'assenza di errori non coperti.

Il codice di uscita non basta: `os._exit(0)` nel candidato chiude pytest con 0 senza
aver eseguito i test. Per questo ogni controllo scrive un report junit in un percorso
nuovo fuori dalla vista (`{junit}` nell'argv, o la variabile `WEAVE_JUNIT_XML`), e il
gate lo legge: report assente, tagliato o senza il test richiesto passato = HOLD.
Gli scanner (`security`, `static`) possono dare un report senza testcase: basta che
ci sia e che non abbia errori. I tipi di test (`behaviour`, `regression`, `integration`,
`property`) devono avere almeno un test passato.

Limite dichiarato: il processo dei test non e' isolato e nessuna tappa lo isola ancora.
Una funzione sorgente puo' scrivere un junit finto in `WEAVE_JUNIT_XML` e chiudere il
processo con 0. Per questo nessun `VERIFIED_BY_GATES` senza un revisore indipendente
(decisione di Carlo, 11/12/2026), qualunque file sia toccato.

Il gate non si fida della `Composition`: ricontrolla percorsi protetti, dipendenze e
intenti sul candidato e ricava i requisiti dagli intenti e dalla SPEC.

Il collegamento al Gate delle approvazioni, ai tipi del registro e al CAS di
SPEC 003 e' di S10b: qui `owner_approval` e `head` sono funzioni passate da fuori.
"""

from __future__ import annotations

import secrets
import time
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .weave_fusion_deps import analyze
from .weave_fusion_intent import (
    Composition,
    FrozenSpec,
    Risk,
    Strategy,
    VerdictState,
    blob_hash,
    candidate_revision_of,
    digest_of,
    path_problem,
    revision,
    risk_of,
    undeclared_change,
)
from .weave_fusion_symbols import language_of, parses_cleanly
from .weave_live_verify import GateCommand, Runner, run_in_view, subprocess_runner

KINDS = (
    "parse", "static", "behaviour", "regression", "integration", "security", "property",
    "differential",
)  # fmt: skip


REPORT_PLACEHOLDER = "{junit}"
REPORT_ENV = "WEAVE_JUNIT_XML"
MAX_REPORT_BYTES = 5_000_000
_TESTED_KINDS = ("behaviour", "property", "integration")
_REPORTED_KINDS = (*_TESTED_KINDS, "regression")  # chiedono almeno un test passato


class FusionGateError(ValueError):
    """Un verdetto senza le prove che dichiara (messaggio in italiano)."""


# --- Livello 5: prove ----------------------------------------------------------------


@dataclass(frozen=True)
class Check:
    """Una prova con nome fisso: comando deciso da chi costruisce il gate."""

    name: str
    kind: str
    command: GateCommand


@dataclass(frozen=True)
class Receipt:
    """I dati di §7. Senza tutti, una prova «passata» e' informativa e non autorizza."""

    name: str
    kind: str
    candidate_revision: str
    tool_digest: str
    test_suite_digest: str
    exit_status: int
    observed_outputs_hash: str
    runner_identity: str
    started_at: float
    finished_at: float
    sandbox_profile: str
    logs_ref: str
    valid_for_revision: str = ""
    invalid_for_head: str = ""  # le prove superate non si cancellano (§8)
    report_digest: str = ""  # impronta del report junit letto dal gate
    passed_tests: tuple[str, ...] = ()  # i test che il report da' per passati
    report_problem: str = ""

    @property
    def proved(self) -> bool:
        """Uscita 0 e report junit leggibile senza falliti; ai tipi di test serve un passato."""
        return (
            self.complete
            and self.exit_status == 0
            and bool(self.report_digest)
            and (bool(self.passed_tests) or self.kind not in _REPORTED_KINDS)
            and not self.report_problem
        )

    def passed(self, test: str) -> bool:
        return any(name == test or name.startswith(test + "[") for name in self.passed_tests)

    @property
    def complete(self) -> bool:
        texts = (
            self.name, self.candidate_revision, self.tool_digest, self.test_suite_digest,
            self.observed_outputs_hash, self.runner_identity, self.sandbox_profile, self.logs_ref,
        )  # fmt: skip
        return all(texts) and self.started_at is not None and self.finished_at is not None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Review:
    """Il giudizio di un revisore: puo' fermare, non puo' sostituire le prove (§9)."""

    reviewer: str
    candidate_revision: str
    verdict: str  # APPROVE | REJECT | UNCLEAR
    notes: str = ""


@dataclass(frozen=True)
class Verdict:
    state: VerdictState
    candidate_revision: str = ""
    base_revision: str = ""
    spec_hash: str = ""
    receipts: tuple[Receipt, ...] = ()
    required_tests: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    reason: str = ""

    def __post_init__(self) -> None:
        if self.state is not VerdictState.VERIFIED_BY_GATES:
            return
        names = {r.name for r in self.receipts}
        kinds = {r.kind for r in self.receipts}
        good = all(
            r.complete
            and r.exit_status == 0
            and r.candidate_revision == self.candidate_revision
            and not r.invalid_for_head
            for r in self.receipts
        )
        required = [r for r in self.receipts if r.name in self.required_tests]
        if not (
            good
            and self.candidate_revision
            and self.required_tests
            and set(self.required_tests) <= names
            and {"behaviour", "regression"} <= kinds
            and all(r.proved for r in required)
        ):
            raise FusionGateError("Nessuna verifica senza le ricevute dei test richiesti.")

    @property
    def proven_correct(self) -> bool:
        return False

    def to_dict(self) -> dict:
        return {
            "state": self.state.value,
            "proven_correct": self.proven_correct,
            "candidate_revision": self.candidate_revision,
            "base_revision": self.base_revision,
            "spec_hash": self.spec_hash,
            "receipts": [r.to_dict() for r in self.receipts],
            "required_tests": list(self.required_tests),
            "missing": list(self.missing),
            "reason": self.reason,
        }


def recheck(verdict: Verdict, head: str, spec_hash: str) -> Verdict:
    """Da chiamare subito prima del commit: HEAD o SPEC cambiati rendono le prove vecchie."""
    if verdict.base_revision == head and verdict.spec_hash == spec_hash:
        return verdict
    receipts = tuple(
        replace(r, valid_for_revision=r.candidate_revision, invalid_for_head=head)
        for r in verdict.receipts
    )
    return replace(
        verdict,
        state=VerdictState.STALE,
        receipts=receipts,
        reason="La base o la SPEC sono cambiate: serve una nuova verifica.",
    )


def read_report(path: Path) -> tuple[str, tuple[str, ...], str]:
    """(impronta, test passati, problema) dal report junit; il problema e' in italiano."""
    try:
        data = path.read_bytes()
    except OSError:
        return "", (), "report dei test assente: il processo potrebbe essere uscito prima"
    if not data or len(data) > MAX_REPORT_BYTES:
        return "", (), "report dei test vuoto o troppo grande"
    if b"<!doctype" in data.lower() or b"<!entity" in data.lower():
        return "", (), "report dei test non valido"
    try:
        root = ElementTree.fromstring(data)  # noqa: S314  niente DTD ne' entita' (controllo sopra)
    except (ElementTree.ParseError, ValueError):
        return "", (), "report dei test illeggibile o tagliato"
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    cases = list(root.iter("testcase"))
    try:
        declared = max(int(suite.get("tests") or 0) for suite in suites) if suites else 0
        # anche senza testcase: errori o fallimenti contati sulla suite sono test falliti
        broken = sum(
            int(node.get(key) or 0) for node in (root, *suites) for key in ("errors", "failures")
        )
    except ValueError:
        return "", (), "report dei test non valido"
    if len(cases) < declared:
        return "", (), "report dei test incompleto"
    if broken > 0:
        return blob_hash(data), (), "il report dei test contiene test falliti"
    if not cases:  # scanner pulito; ai tipi di test non basta (`Receipt.proved`)
        return blob_hash(data), (), ""
    if any(case.find("failure") is not None or case.find("error") is not None for case in cases):
        return blob_hash(data), (), "il report dei test contiene test falliti"
    passed = tuple(case.get("name") or "" for case in cases if case.find("skipped") is None)
    return blob_hash(data), tuple(name for name in passed if name), ""


def _approved(owner_approval: Callable[[str], bool] | None, revision_: str) -> bool:
    if owner_approval is None:
        return False
    try:
        return owner_approval(revision_) is True
    except Exception:  # noqa: BLE001  il Gate che non risponde non approva
        return False


class FusionGate:
    def __init__(
        self,
        checks: Sequence[Check],
        *,
        runner_identity: str,
        sandbox_profile: str,
        runner: Runner = subprocess_runner,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if any(c.kind not in KINDS for c in checks) or len({c.name for c in checks}) != len(checks):
            raise FusionGateError("Elenco dei controlli non valido: tipo ignoto o nome ripetuto.")
        self._checks = tuple(checks)
        self._identity = runner_identity
        self._profile = sandbox_profile
        self._runner = runner
        self._clock = clock
        self._suite = digest_of([[c.name, c.kind, list(c.command.argv)] for c in checks])

    def _receipt(self, name, kind, tool, revision_, status, log, started, report=None) -> Receipt:
        output = blob_hash(log.encode("utf-8"))
        digest, passed, problem = report or ("", (), "")
        return Receipt(
            name, kind, revision_, digest_of(tool), self._suite, status, output, self._identity,
            started, self._clock(), self._profile, "log:" + output, valid_for_revision=revision_,
            report_digest=digest, passed_tests=passed, report_problem=problem,
        )  # fmt: skip

    def _parse(self, composition: Composition) -> Receipt:
        started = self._clock()
        broken = [
            path
            for path, data in composition.candidate.items()
            if data is not None
            and language_of(path)
            and not parses_cleanly(path, data.decode("utf-8", "replace"))
        ]
        return self._receipt(
            "parse", "parse", "parser", composition.candidate_revision, int(bool(broken)),
            "illeggibili: " + ", ".join(broken), started,
        )  # fmt: skip

    def _run(self, check: Check, files, revision_: str) -> Receipt:
        started = self._clock()
        seen: list[tuple[int, str]] = []
        reports: list[tuple[str, tuple[str, ...], str]] = []

        def keep(argv, cwd, env, timeout):
            # fuori dalla vista e con un nome nuovo: il candidato non puo' portarsi il report
            report = Path(cwd).parent / f"junit-{secrets.token_hex(8)}.xml"
            argv = [item.replace(REPORT_PLACEHOLDER, str(report)) for item in argv]
            seen.append(self._runner(argv, cwd, {**env, REPORT_ENV: str(report)}, timeout))
            reports.append(read_report(report))
            return seen[-1]

        try:
            run_in_view(check.command, files, keep)
            status, log = seen[-1]
        except Exception:  # noqa: BLE001  l'errore resta su questo controllo, gli altri girano
            status, log = 126, "il controllo non si e' potuto eseguire"
        return self._receipt(
            check.name, check.kind, list(check.command.argv), revision_, status, log, started,
            reports[-1] if reports else None,
        )  # fmt: skip

    def _required(
        self, composition, spec, risk: Risk, public_api: bool, scope: str
    ) -> tuple[set[str], set[str], list[str]]:
        """(controlli obbligatori, test dei requisiti, cio' che manca nell'elenco)."""
        catalog = {c.name: c for c in self._checks}
        required: set[str] = set()
        cited = {r for claim in composition.intents for r in claim.requirement_ids}
        missing: list[str] = [] if cited else ["nessun requisito dichiarato"]
        for req_id in sorted({*cited, *spec.preserved}):
            requirement = spec.get(req_id)
            if requirement is None or not requirement.tests:
                missing.append(f"nessun test per il requisito {req_id}")
                continue
            for name in requirement.tests:
                check = catalog.get(name)
                if check is None or check.kind not in _TESTED_KINDS:
                    missing.append(f"test {name} di {req_id}")
                else:
                    required.add(name)
        named = set(required)
        kinds = ["behaviour", "regression"]
        if public_api or scope != "targeted":
            kinds.append("integration")
        if risk.review:
            kinds.append("security")
        claimed = (tag for claim in composition.intents for tag in claim.risk_tags)
        if "high" in {*composition.risk_tags, *claimed}:
            kinds.append("property")
        for kind in kinds:
            names = {c.name for c in self._checks if c.kind == kind}
            if not names:
                missing.append(f"nessun controllo di tipo {kind}")
            required |= names
        return required, named, missing

    def _untrusted(self, composition: Composition, snapshot, spec: FrozenSpec) -> str:
        """Cio' che la `Composition` dichiara e il candidato smentisce ('' se torna)."""
        problem = path_problem(snapshot, composition.candidate)
        if problem:
            return problem
        if not composition.intents:
            return "Mancano gli intenti delle proposte: non si sa quali requisiti provare."
        for claim in composition.intents:
            if claim.spec_hash != spec.digest or claim.base_revision != composition.base_revision:
                return "Un intento e' nato su un'altra base o un'altra SPEC."
        if not {claim.author for claim in composition.intents} <= set(composition.authors):
            return "Gli autori della composizione non sono quelli degli intenti."
        if composition.strategy is Strategy.MEDIATED and not composition.mediator.strip():
            return "Il mediatore non si e' identificato."
        operations = [op for claim in composition.intents for op in claim.operations]
        problem = undeclared_change(snapshot, composition.candidate, operations)
        if problem:
            return problem
        cited = {r for claim in composition.intents for r in claim.requirement_ids}
        if set(composition.requirement_ids) != cited | set(spec.preserved):
            return "I requisiti della composizione non sono quelli degli intenti e della SPEC."
        found = analyze(snapshot, (), composition.candidate)
        return " ".join(found.drifts)

    def verify(
        self,
        composition: Composition,
        snapshot: Mapping[str, bytes],
        spec: FrozenSpec,
        *,
        head: Callable[[], str],
        review: Review | None = None,
        owner_approval: Callable[[str], bool] | None = None,
    ) -> Verdict:
        revision_ = composition.candidate_revision
        verdict = Verdict(
            VerdictState.HOLD, revision_, composition.base_revision, composition.spec_hash
        )

        def end(state, reason, **extra) -> Verdict:
            return replace(verdict, state=state, reason=reason, **extra)

        if composition.state is not VerdictState.CANDIDATE:
            kept = (VerdictState.STALE, VerdictState.REJECTED)
            state = composition.state if composition.state in kept else VerdictState.HOLD
            return end(state, composition.reason)
        current = head()
        if (
            current != composition.base_revision
            or revision(snapshot) != composition.base_revision
            or spec.digest != composition.spec_hash
            or revision_ != candidate_revision_of(snapshot, composition.candidate, spec.digest)
        ):
            return end(VerdictState.STALE, "Base, SPEC o candidato sono cambiati: va ricomposto.")
        problem = self._untrusted(composition, snapshot, spec)
        if problem:
            return end(VerdictState.HOLD, problem)
        # il rischio si ricalcola dal candidato: non ci si fida dei campi ricevuti
        found = risk_of(snapshot, composition.candidate)
        risk = Risk(
            found.review or composition.needs_review, found.owner or composition.needs_owner
        )
        deps = analyze(snapshot, (), composition.candidate)
        public_api = bool(composition.public_api_changed or deps.public_api_changed)
        # la portata si ricalcola: vale la piu' larga fra quella dichiarata e quella vista
        scope = deps.scope if deps.scope != "targeted" else composition.invalidation
        required, named, missing = self._required(composition, spec, risk, public_api, scope)
        files = {
            path: (data, False)
            for path, data in {**snapshot, **composition.candidate}.items()
            if data is not None
        }
        receipts = (self._parse(composition),) + tuple(
            self._run(check, files, revision_) for check in self._checks
        )
        verdict = replace(
            verdict,
            receipts=receipts,
            required_tests=tuple(sorted(required)),
            missing=tuple(missing),
        )
        after = head()
        if after != composition.base_revision:
            return recheck(verdict, after, spec.digest)
        failed = [r.name for r in receipts if r.exit_status != 0]
        if failed:
            return end(VerdictState.REJECTED, "Prove fallite: " + ", ".join(failed) + ".")
        if missing or not required:
            return end(VerdictState.HOLD, "Prove insufficienti: " + ", ".join(missing) + ".")
        if not all(r.complete for r in receipts):
            return end(VerdictState.HOLD, "Ricevute incomplete: le prove non autorizzano.")
        unproved = [
            f"{r.name} ({r.report_problem or 'nessun test passato nel report'})"
            for r in receipts
            if r.name in required and not r.proved
        ] + [
            f"{r.name} (il test non risulta passato nel report)"
            for r in receipts
            if r.name in named and r.proved and not r.passed(r.name)
        ]
        if unproved:
            return end(
                VerdictState.HOLD, "Report dei test non valido: " + ", ".join(unproved) + "."
            )
        outsiders = {
            *composition.authors,
            composition.mediator,
            *(claim.author for claim in composition.intents),
        }
        independent = (
            review is not None
            and review.reviewer.strip()
            and review.reviewer not in outsiders
            and review.candidate_revision == revision_
        )
        if review is not None and review.verdict == "REJECT":
            return end(VerdictState.REJECTED, "Il revisore respinge: " + review.notes)
        if review is not None and review.verdict != "APPROVE":
            return end(VerdictState.HOLD, "Il revisore chiede un chiarimento: " + review.notes)
        if not independent:  # il processo dei test non e' isolato: sempre (Carlo, 11/12/2026)
            return end(VerdictState.HOLD, "Serve un revisore indipendente su questo candidato.")
        if risk.owner and not _approved(owner_approval, revision_):
            return end(VerdictState.HOLD, "Serve l'approvazione del proprietario.")
        return end(VerdictState.VERIFIED_BY_GATES, "Prove richieste superate su questo candidato.")
