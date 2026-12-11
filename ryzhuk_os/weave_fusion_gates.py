"""Semantic Fusion, livello 5: prove (SPEC 005 §7-9, §11; tappa S10a).

`FusionGate.verify` esegue le prove **lui** (nomi da un elenco fisso, comandi decisi
da chi costruisce il gate) e solo cosi' produce `VERIFIED_BY_GATES`.

Regola di §9: nessun VERIFIED senza test. La impone anche `Verdict` stesso, che
non si costruisce verificato senza le ricevute dei test richiesti. Non esiste
`PROVEN_CORRECT`: una suite verde non prova l'assenza di errori non coperti.

Il collegamento al Gate delle approvazioni, ai tipi del registro e al CAS di
SPEC 003 e' di S10b: qui `owner_approval` e `head` sono funzioni passate da fuori.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace

from .weave_fusion_deps import analyze
from .weave_fusion_intent import (
    Composition,
    FrozenSpec,
    Risk,
    VerdictState,
    blob_hash,
    candidate_revision_of,
    digest_of,
    revision,
    risk_of,
)
from .weave_fusion_symbols import language_of, parses_cleanly
from .weave_live_verify import GateCommand, Runner, run_in_view, subprocess_runner

KINDS = (
    "parse", "static", "behaviour", "regression", "integration", "security", "property",
    "differential",
)  # fmt: skip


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
        if not (
            good
            and self.candidate_revision
            and self.required_tests
            and set(self.required_tests) <= names
            and {"behaviour", "regression"} <= kinds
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

    def _receipt(self, name, kind, tool, revision_, status, log, started) -> Receipt:
        output = blob_hash(log.encode("utf-8"))
        return Receipt(
            name, kind, revision_, digest_of(tool), self._suite, status, output, self._identity,
            started, self._clock(), self._profile, "log:" + output, valid_for_revision=revision_,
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

        def keep(argv, cwd, env, timeout):
            seen.append(self._runner(argv, cwd, env, timeout))
            return seen[-1]

        try:
            run_in_view(check.command, files, keep)
            status, log = seen[-1]
        except Exception:  # noqa: BLE001  l'errore resta su questo controllo, gli altri girano
            status, log = 126, "il controllo non si e' potuto eseguire"
        return self._receipt(
            check.name, check.kind, list(check.command.argv), revision_, status, log, started
        )

    def _required(
        self, composition, spec, risk: Risk, public_api: bool
    ) -> tuple[set[str], list[str]]:
        """(test obbligatori per nome, cio' che manca nell'elenco dei controlli)."""
        catalog = {c.name: c for c in self._checks}
        required: set[str] = set()
        missing: list[str] = [] if composition.requirement_ids else ["nessun requisito dichiarato"]
        for req_id in sorted({*composition.requirement_ids, *spec.preserved}):
            requirement = spec.get(req_id)
            if requirement is None or not requirement.tests:
                missing.append(f"nessun test per il requisito {req_id}")
                continue
            for name in requirement.tests:
                check = catalog.get(name)
                if check is None or check.kind not in ("behaviour", "property", "integration"):
                    missing.append(f"test {name} di {req_id}")
                else:
                    required.add(name)
        kinds = ["behaviour", "regression"]
        if public_api or composition.invalidation != "targeted":
            kinds.append("integration")
        if risk.review:
            kinds.append("security")
        if "high" in composition.risk_tags:
            kinds.append("property")
        for kind in kinds:
            names = {c.name for c in self._checks if c.kind == kind}
            if not names:
                missing.append(f"nessun controllo di tipo {kind}")
            required |= names
        return required, missing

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
        # il rischio si ricalcola dal candidato: non ci si fida dei campi ricevuti
        found = risk_of(snapshot, composition.candidate)
        risk = Risk(
            found.review or composition.needs_review, found.owner or composition.needs_owner
        )
        public_api = bool(
            composition.public_api_changed
            or analyze(snapshot, (), composition.candidate).public_api_changed
        )
        required, missing = self._required(composition, spec, risk, public_api)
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
        outsiders = (*composition.authors, composition.mediator)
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
        if risk.review and not independent:
            return end(VerdictState.HOLD, "Serve un revisore indipendente su questo candidato.")
        if risk.owner and not _approved(owner_approval, revision_):
            return end(VerdictState.HOLD, "Serve l'approvazione del proprietario.")
        return end(VerdictState.VERIFIED_BY_GATES, "Prove richieste superate su questo candidato.")
