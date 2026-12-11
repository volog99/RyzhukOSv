"""Il gate di fusione (SPEC 005 §3, §9) collegato al Live Workspace e alle API (S10b).

`FusionDesk` esegue `FusionGate.verify` su una `Composition` contro la testa del progetto
nel `LiveWorkspace` e, solo con un verdetto `VERIFIED_BY_GATES` ancora valido, mette il
candidato in coda come proposta normale. VERIFIED da solo non unisce mai (decisione di
Carlo, 11/12/2026): la proposta passa poi da verifica, approvazione di una persona dal Gate
(`gate_approval`) e promozione con CAS, come ogni altra.

Regole del collegamento:
- il revisore e' chi chiama `verify` (la sua identita', non un campo della richiesta) ed e'
  sempre richiesto: il processo dei test non e' isolato (`weave_fusion_gates`);
- ogni controllo scrive il report junit (`{junit}` nell'argv o `WEAVE_JUNIT_XML`), altrimenti
  il verdetto e' HOLD senza eseguire nulla;
- permessi `weave_scrittura` e `comandi`, con la riga di audit, per ogni azione.

Limite dichiarato: i verdetti restano in memoria; dopo un riavvio la fusione si riverifica.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .weave_fusion_gates import (
    REPORT_ENV,
    REPORT_PLACEHOLDER,
    Check,
    FusionGate,
    Review,
    Verdict,
    recheck,
)
from .weave_fusion_intent import Composition, FrozenSpec, VerdictState, revision
from .weave_live import LiveWorkspace
from .weave_live_fs import LiveError
from .weave_live_rules import _hidden
from .weave_live_verify import Runner, subprocess_runner


def writes_report(check: Check) -> bool:
    """Il comando del controllo scrive il report junit letto dal gate."""
    return any(REPORT_PLACEHOLDER in item or REPORT_ENV in item for item in check.command.argv)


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
        head = self.ws.head(project_id)
        bare = [c.name for c in self._checks if not writes_report(c)]
        if bare:
            verdict = Verdict(
                VerdictState.HOLD, rev, composition.base_revision, composition.spec_hash,
                reason="Controlli senza report junit (serve --junitxml={junit} o "
                f"{REPORT_ENV}): " + ", ".join(bare) + ".",
            )  # fmt: skip
        else:
            reviewer = str(agent.get("id") or "").strip()
            given = Review(reviewer, rev, review, notes) if review and reviewer else None
            verdict = self._gate.verify(
                composition,
                self.snapshot(project_id, head),
                spec,
                head=lambda: revision(self.snapshot(project_id)),
                review=given,
            )
        self._verdicts[rev] = (project_id, head, composition, spec, verdict)
        return verdict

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
        authors = ", ".join(sorted(composition.authors))
        return self.ws.propose(
            agent,
            project_id,
            task_id="fusione-" + candidate_revision[:12],
            base_revision=head,
            intent=f"fusione verificata dai gate di {authors}: {verdict.reason}"[:500],
            writes=dict(composition.candidate),
            idempotency_key="fusione-" + candidate_revision,
        )

    def verdicts(self) -> Mapping[str, Verdict]:
        return {rev: entry[4] for rev, entry in self._verdicts.items()}
