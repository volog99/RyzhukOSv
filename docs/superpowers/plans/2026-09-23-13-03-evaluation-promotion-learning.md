# Evaluation, Promotion and Learning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans task-by-task. Execute one Task per Cline session.

**Goal:** evaluate populations independently, produce proof-carrying candidates, control shadow/canary promotion and consolidate verified lessons.

**Architecture:** Evaluation Council combines deterministic and AI graders; Pareto selection retains specialists; Promotion Controller owns the only path from experiment to stable state.

**Tech Stack:** Python, existing Test Center/memory/Governor, statistics from standard library or already-approved dependency, pytest.

**Spec:** `docs/superpowers/specs/2026-09-23-ryzhuk-evolutionary-intelligence-design.md`

## Global Constraints

- Plan 13-02 green.
- Generator cannot be sole evaluator.
- Holdout identifiers/content are inaccessible to optimizer contexts.
- No single opaque score replaces dimension metrics.
- Owner approval token is scoped, expiring and single-use for stable/global promotion.

## Review Focus

- Judge disagreement: expose disagreement and reduce confidence.
- Small sample apparent win: block promotion below configured evidence floor.
- Holdout contamination: invalidate campaign.
- Canary telemetry delayed/missing: pause, never assume success.
- Rollback failure: safe-stop and retain previous stable reference.

## Canonical signatures

```python
class EvaluationCouncil:
    async def evaluate(self, campaign_id: str, genome_ids: tuple[str, ...], suite_id: str) -> EvaluationReport: ...

class PromotionController:
    def request_promotion(self, candidate_id: str, scope: PromotionScope) -> PromotionRequest: ...
    def approve(self, request_id: str, owner_grant: OwnerGrant) -> CanaryDeployment: ...
    def rollback(self, deployment_id: str, reason: str) -> RollbackRecord: ...

class LearningConsolidator:
    def extract(self, campaign_id: str) -> tuple[LearnedLesson, ...]: ...
```

---

### Task 1: Evaluation Council and holdout firewall

**Files:**
- Create: `agenthub/evolution/evaluation.py`
- Create: `agenthub/evolution/holdout.py`
- Test: `tests/evolution/test_evaluation.py`
- Test: `tests/evolution/test_holdout.py`

**Interfaces:**
- Produces: `EvaluationCouncil.evaluate(campaign_id, genome_ids, suite_id) -> EvaluationReport`.
- Produces: `HoldoutVault.checkout(run_id, evaluator_identity) -> HoldoutLease`; optimizer identities are rejected.
- Metrics retain value, direction, sample count, dispersion/confidence, provenance and measured/estimated/judged class.

- [ ] **Step 1: Write failing independence test**

```python
def test_generator_identity_cannot_read_holdout(vault):
    with pytest.raises(PermissionDenied):
        vault.checkout("run-1", evaluator_identity="optimizer:campaign-1")
```

- [ ] **Step 2:** Test deterministic grader, schema grader, blind pairwise judge, multiple judges, disagreement, missing judge and repeated runs; confirm failure.
- [ ] **Step 3:** Implement grader protocol and aggregation without hiding per-grader results.
- [ ] **Step 4:** Implement holdout leases, contamination event and campaign invalidation.
- [ ] **Step 5:** Run tests and commit `feat(evolution): add independent evaluation council`.

### Task 2: Pareto, confidence and counterfactual replay

**Files:**
- Create: `agenthub/evolution/selection.py`
- Create: `agenthub/evolution/counterfactual.py`
- Test: `tests/evolution/test_selection.py`
- Test: `tests/evolution/test_counterfactual.py`

**Interfaces:**
- Produces: `pareto_front(profiles, objectives) -> ParetoFront`; `compare(candidate, champion, policy) -> ComparisonDecision`.
- Produces: `CounterfactualRunner.replay(trajectory_id, intervention) -> CounterfactualResult`.

- [ ] **Step 1:** Test equal candidates, conflicting objectives, minimum sample, instability, one-variable intervention and confounded replay.
- [ ] **Step 2:** Confirm failure.
- [ ] **Step 3:** Implement dominance, owner profiles and confidence floor; return `INCONCLUSIVE` when evidence is insufficient.
- [ ] **Step 4:** Replay from pinned snapshots; label association versus causal support explicitly.
- [ ] **Step 5:** Run tests and commit `feat(evolution): select robust pareto candidates`.

### Task 3: Evidence Package and Candidate Registry

**Files:**
- Create: `agenthub/evolution/evidence.py`
- Create: `agenthub/evolution/candidate_service.py`
- Modify: `agenthub/evolution/repository.py`
- Test: `tests/evolution/test_evidence.py`

**Interfaces:**
- Produces: `build_evidence(candidate_id) -> EvidencePackage`; `CandidateService.nominate(genome_id, evaluation_id) -> Candidate`.
- Evidence validation rejects missing raw-result references, environment hashes, negative evidence, validity limits, rollback plan or evaluator provenance.

- [ ] **Step 1:** Write failing completeness and immutable-hash tests.
- [ ] **Step 2:** Run and confirm failure.
- [ ] **Step 3:** Implement canonical serialization, content hash, signed audit reference and human-readable summary.
- [ ] **Step 4:** Verify tampering, incomplete proof and non-reproducible genome cannot be nominated.
- [ ] **Step 5:** Commit `feat(evolution): create proof-carrying candidates`.

### Task 4: Shadow, canary, promotion and rollback

**Files:**
- Create: `agenthub/evolution/promotion.py`
- Create: `agenthub/evolution/deployment.py`
- Modify: Governor authorization/audit integration
- Test: `tests/evolution/test_promotion.py`
- Create: `docs/user/evolution-promotions.md`

**Interfaces:**
- Produces: `start_shadow(candidate_id, policy)`; `request_promotion(candidate_id, scope)`; `approve(request_id, owner_grant)`; `start_canary(...)`; `observe(...)`; `rollback(...)`.
- Stable pointer changes through one compare-and-swap transaction only.

- [ ] **Step 1: Write failing owner-gate test**

```python
def test_global_promotion_requires_valid_owner_grant(controller, candidate):
    with pytest.raises(PermissionDenied):
        controller.approve(candidate.request_id, owner_grant=None)
```

- [ ] **Step 2:** Test expired/reused grant, delayed telemetry, threshold degradation, concurrent promotion, crash and rollback failure; confirm failure.
- [ ] **Step 3:** Implement shadow with no output influence; canary with bounded scope and automatic stop.
- [ ] **Step 4:** Implement atomic pointer promotion and rollback record; never delete retired Champion.
- [ ] **Step 5:** Run tests/docs and commit `feat(evolution): govern candidate promotion and rollback`.

### Task 5: Curriculum and learning consolidation

**Files:**
- Create: `agenthub/evolution/curriculum.py`
- Create: `agenthub/evolution/learning.py`
- Modify: hierarchical memory service and Test Center adapters
- Test: `tests/evolution/test_learning.py`
- Test: `tests/evolution/test_curriculum.py`

**Interfaces:**
- Produces: `CurriculumBuilder.propose(source_runs) -> tuple[TestCaseDraft, ...]`; `LearningConsolidator.extract(campaign_id) -> tuple[LearnedLesson, ...]`; `promote_lesson(lesson_id, memory_scope, actor)`.
- Learned lessons include applicability, counterexamples, provenance, confidence and expiry/revalidation policy.

- [ ] **Step 1:** Test duplicate lesson, false generalization, ACL denial, secret-containing trajectory, test leakage and cross-office transfer.
- [ ] **Step 2:** Confirm failure.
- [ ] **Step 3:** Implement redacted lesson extraction and owner-configured automatic storage in allowed memory scopes.
- [ ] **Step 4:** Generate test drafts from failures; publishing into permanent suites requires validation and preserves unseen holdout separation.
- [ ] **Step 5:** Run memory/Test Center regressions and commit `feat(evolution): consolidate verified learning`.

## Plan gate

Run targeted suites and canonical regression. Checkpoint grader disagreement, holdout firewall, Evidence Package hash, owner gate, canary rollback and memory ACL evidence.
