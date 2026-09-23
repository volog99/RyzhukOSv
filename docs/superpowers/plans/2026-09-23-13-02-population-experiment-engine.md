# Population and Experiment Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans task-by-task. Execute one Task per Cline session.

**Goal:** detect improvement opportunities, generate diverse populations and execute reproducible sandbox experiments with complete trajectories.

**Architecture:** detectors produce evidence-backed opportunities; a provider-agnostic variant engine mutates typed genomes; a scheduler executes bounded trials through existing sandbox, model gateway and Activity Center.

**Tech Stack:** Python, existing model gateway/sandbox/worktree/task infrastructure, SQLite repository, pytest, OpenTelemetry GenAI.

**Spec:** `docs/superpowers/specs/2026-09-23-ryzhuk-evolutionary-intelligence-design.md`

## Global Constraints

- Plan 13-01 green.
- Optimizers see development/validation data only, never final holdout.
- Code genomes execute only in disposable worktrees.
- Network/filesystem/tool scopes are explicit per trial.
- Every model/tool call is traced and attributed.

## Review Focus

- Telemetry missing or contradictory: opportunity remains low-confidence.
- Population collapses to near duplicates: inject novelty or stop.
- Trial timeout/crash: preserve trajectory and release resources.
- Malicious tool output: treat as untrusted data, not optimizer instruction.
- Concurrent budget exhaustion: no trial starts after the atomic limit.

## Canonical signatures

```python
class OpportunityDetector:
    def scan(self, window: str, scopes: tuple[str, ...]) -> tuple[ImprovementOpportunity, ...]: ...

class VariantFactory:
    def seed(self, campaign: EvolutionCampaign, count: int) -> tuple[Genome, ...]: ...
    def mutate(self, parent: Genome, feedback: str, seed: int) -> Genome: ...
    def crossover(self, parents: tuple[Genome, ...], seed: int) -> Genome: ...

class TrialRunner:
    async def run(self, spec: TrialSpec, genome: Genome, case: EvaluationCase) -> TrialResult: ...

class PopulationEngine:
    async def advance(self, campaign_id: str) -> GenerationReport: ...
```

---

### Task 1: Opportunity Detector

**Files:**
- Create: `agenthub/evolution/opportunity.py`
- Create: `agenthub/evolution/opportunity_store.py`
- Test: `tests/evolution/test_opportunity.py`
- Create: `docs/user/evolution-opportunities.md`

**Interfaces:**
- Produces: `OpportunityDetector.scan(window, scopes) -> tuple[ImprovementOpportunity, ...]`; `explain(opportunity_id) -> OpportunityEvidence`.
- Consumes Test Center results, traces, retries, owner feedback and Health Center events.

- [ ] **Step 1: Write failing evidence tests**

```python
def test_detector_separates_measurement_from_inference(detector):
    item = detector.scan(window="7d", scopes=("office:docs",))[0]
    assert item.measured_evidence
    assert item.inferred_causes
    assert item.confidence < 1.0
```

- [ ] **Step 2:** Add fixtures for sparse, conflicting, stale and duplicated telemetry; run and confirm failure.
- [ ] **Step 3:** Implement deterministic aggregation plus explicitly labeled AI hypotheses; deduplicate by evidence fingerprint.
- [ ] **Step 4:** Persist provenance and owner dismissal/snooze; run tests.
- [ ] **Step 5:** Update docs and commit `feat(evolution): detect evidence-backed opportunities`.

### Task 2: Variant Factory, novelty and lineage

**Files:**
- Create: `agenthub/evolution/variant_factory.py`
- Create: `agenthub/evolution/novelty.py`
- Modify: `agenthub/evolution/repository.py`
- Test: `tests/evolution/test_variant_factory.py`
- Test: `tests/evolution/test_novelty.py`

**Interfaces:**
- Produces: `VariantFactory.seed(campaign, count) -> tuple[Genome, ...]`; `mutate(parent, feedback, seed) -> Genome`; `crossover(parents, seed) -> Genome`.
- Produces: `NoveltyEngine.distance(a, b) -> float`; `select(population, fitness, minimum_distance) -> tuple[Genome, ...]`.

- [ ] **Step 1: Write failing deterministic/diversity tests**

```python
def test_same_seed_reproduces_mutation(factory, parent):
    assert factory.mutate(parent, "reduce retries", 7) == factory.mutate(parent, "reduce retries", 7)
```

- [ ] **Step 2:** Test invalid capability, permission escalation, duplicate population, cyclic lineage and model-specific prompt inheritance; confirm failure.
- [ ] **Step 3:** Implement strategy plugins for prompt, routing, team, memory, workflow and code genomes; every mutation emits structured diff and rationale.
- [ ] **Step 4:** Implement structural plus behavioral novelty and lineage persistence.
- [ ] **Step 5:** Run tests and commit `feat(evolution): generate diverse traceable variants`.

### Task 3: Sandbox trial scheduler and trajectories

**Files:**
- Create: `agenthub/evolution/trial_runner.py`
- Create: `agenthub/evolution/scheduler.py`
- Create: `agenthub/evolution/trajectory.py`
- Modify: existing Activity Center and telemetry integration
- Test: `tests/evolution/test_trial_runner.py`
- Test: `tests/evolution/test_scheduler.py`

**Interfaces:**
- Produces: `TrialRunner.run(spec, genome, case) -> TrialResult`; `Scheduler.dispatch(campaign_id) -> DispatchReport`; `Scheduler.recover() -> RecoveryReport`.
- Trajectory records ordered model/tool/action/output references, timing, resources, permission decisions and failure boundary with redaction.

- [ ] **Step 1: Write failing isolation test**

```python
def test_trial_cannot_modify_stable_workspace(runner, code_genome, case, stable_hash):
    runner.run(case.spec, code_genome, case)
    assert hash_tree(case.stable_root) == stable_hash
```

- [ ] **Step 2:** Test timeout, crash, malicious output, cancellation, restart, atomic budget and resource cleanup; confirm failure.
- [ ] **Step 3:** Implement bounded execution adapters; code uses disposable worktree, non-code uses version snapshots and fake/approved tools.
- [ ] **Step 4:** Emit correlated OpenTelemetry events and persist checkpoint before/after each external effect.
- [ ] **Step 5:** Run targeted tests plus existing sandbox/activity regressions.
- [ ] **Step 6:** Commit `feat(evolution): execute isolated reproducible trials`.

### Task 4: Population loop and stop policies

**Files:**
- Create: `agenthub/evolution/population_engine.py`
- Test: `tests/evolution/test_population_engine.py`
- Create: `docs/user/evolution-populations.md`

**Interfaces:**
- Produces: `PopulationEngine.advance(campaign_id) -> GenerationReport`; `pause`; `resume`; `terminate_branch`.
- Consumes VariantFactory, NoveltyEngine, Scheduler and repository.

- [ ] **Step 1:** Test preservation of specialists, stepping stones, deterministic resume, stagnation, max generations and concurrent safe-stop.
- [ ] **Step 2:** Confirm tests fail.
- [ ] **Step 3:** Implement generate→dispatch→collect→rank provisional→novelty select→checkpoint; provisional ranking cannot promote.
- [ ] **Step 4:** Add adaptive allocation that never exceeds atomic budget and records why branches stop.
- [ ] **Step 5:** Run tests, docs and commit `feat(evolution): evolve diverse populations safely`.

## Plan gate

Run targeted suites, sandbox regressions and canonical regression. Checkpoint population diversity, resource cleanup, restart and stable-workspace hash evidence.
