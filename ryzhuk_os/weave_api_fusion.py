"""Il gate di fusione (SPEC 005 §3, §9) collegato al Live Workspace e alle API (S10b).

`FusionDesk` esegue `FusionGate.verify` su una `Composition` contro la testa del progetto
nel `LiveWorkspace` e, solo con un verdetto `VERIFIED_BY_GATES` ancora valido, mette il
candidato in coda come proposta normale. VERIFIED da solo non unisce mai (decisione di
Carlo, 11/12/2026): la proposta passa poi da verifica, approvazione di una persona dal Gate
(`gate_approval`) e promozione con CAS, come ogni altra.

Regole del collegamento:
- il revisore e' chi chiama `verify` (la sua identita', non un campo della richiesta) ed e'
  sempre richiesto: il processo dei test non e' isolato (`weave_fusion_gates`);
- ogni controllo scrive il report junit (`{junit}` nell'argv, o `$WEAVE_JUNIT_XML` dentro una shell), altrimenti
  il verdetto e' HOLD senza eseguire nulla;
- permessi `weave_scrittura` e `comandi`, con la riga di audit, per ogni azione.

- chi ha scritto o mediato la fusione non la verifica (`POLICY_DENIED` prima di ogni controllo);
  e' parte in causa anche chi ha una proposta aperta sulla stessa SPEC che tocca un file del
  candidato, anche se la richiesta omette il suo intento;
- autori, intenti e SPEC si ricavano dal Workspace, non dalla richiesta: ogni intento deve
  corrispondere a una proposta registrata dal suo autore (stessi file, stesso contenuto) e la
  SPEC deve essere quella registrata con `set_spec` (testo da `spec_text`); altrimenti HOLD;
- la proposta in coda porta lo `spec_id`: se la SPEC cambia prima della promozione, SPEC_STALE.

Limiti dichiarati: i verdetti restano in memoria (dopo un riavvio la fusione si riverifica);
il mediatore e' un nome della composizione, non un agente registrato.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import PureWindowsPath

from .weave_fusion_gates import (
    REPORT_ENV,
    REPORT_PLACEHOLDER,
    Check,
    FusionGate,
    Review,
    Verdict,
    recheck,
)
from .weave_fusion_intent import Composition, FrozenSpec, Intent, VerdictState, revision
from .weave_live import LiveWorkspace
from .weave_live_fs import LiveError, normalize_path
from .weave_live_rules import (
    APPROVED,
    CONFLICT,
    PROPOSED,
    RECONCILED,
    STALE,
    VERIFIED,
    _hidden,
)
from .weave_live_verify import Runner, subprocess_runner

# Solo una shell espande `$WEAVE_JUNIT_XML` scritto nell'argv; senza shell resta letterale.
SHELLS = frozenset(
    {"sh", "bash", "zsh", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe"}
)
# Proposte non chiuse (ne' promosse, ne' respinte, ne' ritirate): i loro autori sono parti in causa.
OPEN_STATES = (PROPOSED, RECONCILED, VERIFIED, APPROVED, CONFLICT, STALE)


def writes_report(check: Check) -> bool:
    """Il comando del controllo scrive il report junit letto dal gate."""
    argv = tuple(check.command.argv)
    if any(REPORT_PLACEHOLDER in item for item in argv):
        return True
    shell = bool(argv) and PureWindowsPath(argv[0]).name.lower() in SHELLS
    return shell and any(REPORT_ENV in item for item in argv[1:])


def spec_text(spec: FrozenSpec) -> str:
    """Il testo da registrare con `set_spec`: la sua impronta e' `spec.digest`."""
    return json.dumps(asdict(spec), sort_keys=True, ensure_ascii=False)


def _matches(claim: Intent, writes: Mapping[str, object]) -> bool:
    """L'intento dichiara i file e i contenuti di una proposta registrata."""
    if not claim.operations:
        return False
    for operation in claim.operations:
        if operation.path not in writes:
            return False
        entry = writes[operation.path]
        digest = "sha256:" + str(entry.get("sha256")) if isinstance(entry, dict) else ""
        if operation.payload_hash and operation.payload_hash != digest:
            return False
    return True


class FusionDesk:
    def __init__(
        self,
        ws: LiveWorkspace,
        checks: Sequence[Check],
        *,
        runner: Runner = subprocess_runner,
        runner_identity: str = "gateway",
        sandbox_profile: str = "vista-temporanea",
    ) -> None:
        self.ws = ws
        self._checks = tuple(checks)
        self._gate = FusionGate(
            self._checks,
            runner=runner,
            runner_identity=runner_identity,
            sandbox_profile=sandbox_profile,
        )
        # revisione del candidato -> (progetto, testa del Workspace, composizione, SPEC, verdetto)
        self._verdicts: dict[str, tuple[str, str, Composition, FrozenSpec, Verdict]] = {}

    def snapshot(self, project_id: str, head: str | None = None) -> dict[str, bytes]:
        """I file visibili della testa: la base su cui si compone e si verifica."""
        manifest = self.ws.manifest(project_id, head or self.ws.head(project_id))
        rev = head or self.ws.head(project_id)
        return {p: self.ws.read_file(project_id, p, rev) for p in manifest if not _hidden(p)}

    def verify(
        self,
        agent: dict,
        project_id: str,
        composition: Composition,
        spec: FrozenSpec,
        *,
        review: str = "",
        notes: str = "",
    ) -> Verdict:
        rev = composition.candidate_revision
        self.ws.authorize(agent, f"verifica la fusione {rev[:16]} di {project_id}")
        self.ws.authorize(agent, f"controlli della fusione {rev[:16]}", "comandi")
        reviewer = str(agent.get("id") or "").strip()
        insiders = {
            *composition.authors,
            composition.mediator,
            *(claim.author for claim in composition.intents),
            *self._owners(project_id, composition, spec),
        }
        if not reviewer or reviewer in insiders:
            raise LiveError(
                "POLICY_DENIED",
                "Chi ha scritto o mediato la fusione non puo' verificarla",
                retryable=False,
            )
        head = self.ws.head(project_id)
        bare = [c.name for c in self._checks if not writes_report(c)]
        unregistered = self._unregistered(project_id, composition, spec)
        if bare or unregistered:
            reason = unregistered or (
                "Controlli senza report junit (serve --junitxml={junit} o "
                f"{REPORT_ENV} in una shell): " + ", ".join(bare) + "."
            )
            verdict = Verdict(
                VerdictState.HOLD, rev, composition.base_revision, composition.spec_hash,
                reason=reason,
            )  # fmt: skip
        else:
            given = Review(reviewer, rev, review, notes) if review else None
            verdict = self._gate.verify(
                composition,
                self.snapshot(project_id, head),
                spec,
                head=lambda: revision(self.snapshot(project_id)),
                review=given,
            )
        self._verdicts[rev] = (project_id, head, composition, spec, verdict)
        return verdict

    def _owners(self, project_id: str, composition: Composition, spec: FrozenSpec) -> set[str]:
        """Chi ha proposte aperte sulla stessa SPEC che toccano un file del candidato.

        Sono parti in causa anche se la richiesta omette il loro intento.
        """
        touched = {normalize_path(path) for path in composition.candidate}
        owners: set[str] = set()
        for summary in self.ws.proposals(project_id, OPEN_STATES):
            data = self.ws.proposal(summary["transaction_id"])
            if data["spec_id"] == spec.spec_id and touched & set(data["writes"]):
                owners.add(str(data["agent_id"]))
        return owners

    def _unregistered(self, project_id: str, composition: Composition, spec: FrozenSpec) -> str:
        """Cio' che la richiesta dichiara e il Workspace non ha registrato ('' se torna)."""
        registered = self.ws.registered_spec(project_id, spec.spec_id)
        if not registered or registered != spec.digest or composition.spec_hash != spec.digest:
            return "La SPEC indicata non e' quella registrata nel Workspace: niente controlli."
        if not composition.intents:
            return "Nessun intento: non ci sono proposte registrate da fondere."
        sources: list[tuple[str, dict]] = []
        for summary in self.ws.proposals(project_id):
            data = self.ws.proposal(summary["transaction_id"])
            if data["spec_id"] == spec.spec_id and data["spec_hash"] == registered:
                sources.append((str(data["agent_id"]), dict(data["writes"])))
        for claim in composition.intents:
            if not any(owner == claim.author and _matches(claim, w) for owner, w in sources):
                return (
                    f"L'intento di {claim.author or '?'} non corrisponde a una proposta "
                    "registrata nel Workspace."
                )
        if set(composition.authors) != {claim.author for claim in composition.intents}:
            return "Gli autori della composizione non sono quelli delle proposte registrate."
        return ""

    def submit(self, agent: dict, candidate_revision: str) -> dict:
        """Mette in coda il candidato verificato: l'unione resta alla persona dal Gate."""
        self.ws.authorize(agent, f"mette in coda la fusione {str(candidate_revision)[:16]}")
        entry = self._verdicts.get(str(candidate_revision or ""))
        if entry is None or entry[4].state is not VerdictState.VERIFIED_BY_GATES:
            raise LiveError(
                "GATE_FAILED", "Fusione non verificata dai gate: niente coda", retryable=False
            )
        project_id, head, composition, spec, verdict = entry
        current = self.ws.head(project_id)
        fresh = recheck(verdict, revision(self.snapshot(project_id, current)), spec.digest)
        if current != head or fresh.state is not VerdictState.VERIFIED_BY_GATES:
            raise LiveError(
                "HEAD_MOVED", "La testa e' cambiata: la fusione va riverificata", retryable=True
            )
        if self.ws.registered_spec(project_id, spec.spec_id) != spec.digest:
            raise LiveError(
                "SPEC_STALE", "Lo SPEC e' cambiato: la fusione va riverificata", retryable=True
            )
        authors = ", ".join(sorted(composition.authors))
        return self.ws.propose(
            agent,
            project_id,
            task_id="fusione-" + candidate_revision[:12],
            base_revision=head,
            intent=f"fusione verificata dai gate di {authors}: {verdict.reason}"[:500],
            writes=dict(composition.candidate),
            idempotency_key="fusione-" + candidate_revision,
            spec_id=spec.spec_id,  # SPEC cambiata prima della promozione: SPEC_STALE
            expected_spec_hash=spec.digest,  # ricontrollata nella transazione della proposta
        )

    def verdicts(self) -> Mapping[str, Verdict]:
        return {rev: entry[4] for rev, entry in self._verdicts.items()}
