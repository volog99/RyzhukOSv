# Evolution Domain and Persistence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans task-by-task. Execute one Task per Cline session.

**Goal:** create canonical typed evolutionary contracts, transactional persistence and restart-safe campaign lifecycle.

**Architecture:** immutable version records and append-only events sit behind one repository using the canonical migration owner. Stable objects are referenced, never overwritten by experiments.

**Tech Stack:** Python 3.10+, dataclasses/enums, SQLite, pytest, existing migration/repository patterns.

**Spec:** `docs/superpowers/specs/2026-09-23-ryzhuk-evolutionary-intelligence-design.md`

## Global Constraints

- Plan 12 must be green.
- Reuse canonical IDs, clocks, audit events, migration owner and optimistic concurrency.
- No secret or raw credential in evolution tables.
- JSON payloads require versioned typed codecs and size limits.
- Every state transition is idempotent and audited.

## Review Focus

- Future database version: reject before any write.
- Crash after event append but before snapshot update: one transaction or deterministic recovery.
- Duplicate command/request ID: return original result without duplicate effects.
- Genome references deleted dependency: mark non-reproducible, never silently substitute.
- Oversized or cyclic lineage: reject with actionable validation error.

## Canonical signatures

```python
class EvolutionRepository(Protocol):
    def create_campaign(self, campaign: EvolutionCampaign, request_id: str) -> EvolutionCampaign: ...
    def append_event(self, campaign_id: str, expected_version: int, event: EvolutionEvent, request_id: str) -> CampaignSnapshot: ...
    def save_genome(self, genome: Genome) -> Genome: ...
    def load_lineage(self, campaign_id: str) -> tuple[LineageEdge, ...]: ...
    def checkpoint(self, campaign_id: str, payload: CampaignCheckpoint) -> CampaignCheckpoint: ...

class CampaignService:
    def start(self, campaign_id: str, actor: Actor, request_id: str) -> CampaignSnapshot: ...
    def safe_stop(self, campaign_id: str, actor: Actor, request_id: str) -> CampaignSnapshot: ...
```

---

### Task 1: Canonical domain contracts

**Files:**
- Create: `agenthub/evolution/__init__.py`
- Create: `agenthub/evolution/contracts.py`
- Create: `agenthub/evolution/validation.py`
- Test: `tests/evolution/test_contracts.py`

**Interfaces:**
- Produces: `EvolutionState`, `GenomeKind`, `ImprovementOpportunity`, `EvolutionCampaign`, `Genome`, `Mutation`, `LineageEdge`, `BudgetPolicy`, `StopPolicy`.
- Produces: `validate_campaign(campaign) -> tuple[ValidationIssue, ...]`; `validate_genome(genome) -> tuple[ValidationIssue, ...]`.

- [ ] **Step 1: Write failing contract tests**

```python
def test_genome_requires_reproducible_dependencies():
    genome = Genome.example(dependency_hashes={})
    assert "dependency_hashes" in {i.field for i in validate_genome(genome)}

def test_stable_scope_requires_owner_promotion():
    campaign = EvolutionCampaign.example(auto_adopt_scope="global")
    assert "auto_adopt_scope" in {i.field for i in validate_campaign(campaign)}
```

- [ ] **Step 2:** Run `python -m pytest tests/evolution/test_contracts.py -q`; expect import failure.
- [ ] **Step 3:** Implement frozen contracts, explicit enums, schema_version, UTC timestamps, bounded strings/collections and validation shown above.
- [ ] **Step 4:** Run the targeted test; expect PASS.
- [ ] **Step 5:** Run Ruff/mypy on the new package.
- [ ] **Step 6:** Commit `feat(evolution): define canonical domain contracts`.

### Task 2: Migrations and repository

**Files:**
- Create: `agenthub/evolution/repository.py`
- Create: `agenthub/evolution/codecs.py`
- Modify: canonical migration module created by Plan 00A
- Test: `tests/evolution/test_repository.py`
- Test: `tests/evolution/test_migrations.py`

**Interfaces:**
- Consumes: Task-1 contracts.
- Produces: `EvolutionRepository.create_campaign(campaign, request_id)`; `append_event(campaign_id, expected_version, event, request_id)`; `load_campaign(campaign_id)`; `save_genome(genome)`; `load_lineage(campaign_id)`; `checkpoint(campaign_id, payload)`.

- [ ] **Step 1: Write failing atomicity and idempotence tests**

```python
def test_duplicate_request_does_not_append_twice(repo, campaign):
    first = repo.create_campaign(campaign, request_id="r1")
    second = repo.create_campaign(campaign, request_id="r1")
    assert first == second
    assert repo.event_count(campaign.id) == 1
```

- [ ] **Step 2:** Add populated legacy, future-version-no-write, interrupted transaction, restart and missing-dependency fixtures; run targeted tests and confirm failure.
- [ ] **Step 3:** Add normalized tables for campaigns, genomes, lineage, events, checkpoints and request deduplication; payload tables store typed versioned JSON, never secrets.
- [ ] **Step 4:** Implement one-transaction append + snapshot update and optimistic concurrency.
- [ ] **Step 5:** Run repository/migration tests; expect PASS.
- [ ] **Step 6:** Commit `feat(evolution): persist campaigns and lineage atomically`.

### Task 3: Campaign lifecycle and permissions

**Files:**
- Create: `agenthub/evolution/campaign_service.py`
- Modify: existing Governor permission/audit integration
- Test: `tests/evolution/test_campaign_service.py`
- Create: `docs/user/evolution-campaigns.md`

**Interfaces:**
- Produces: `CampaignService.create_draft(owner_id, opportunity_id, policy)`; `start(campaign_id, actor, request_id)`; `pause(...)`; `resume(...)`; `safe_stop(...)`; `record_failure(...)`.
- Consumes hierarchical-memory ACL and Governor authorization decisions.

- [ ] **Step 1: Write failing transition tests**

```python
def test_non_owner_cannot_expand_campaign_permissions(service, staff):
    with pytest.raises(PermissionDenied):
        service.start("c1", staff.with_added_scope("network"), "r1")
```

- [ ] **Step 2:** Test restart from every state, budget exhaustion, safe-stop, duplicate command and permission conflict; confirm failure.
- [ ] **Step 3:** Implement explicit state machine `DRAFT→READY→RUNNING↔PAUSED→STOPPING→STOPPED/COMPLETED/FAILED`; no implicit permission expansion.
- [ ] **Step 4:** Persist audit and checkpoint before dispatch; verify restart does not duplicate work.
- [ ] **Step 5:** Run targeted plus Governor regression tests; update user documentation.
- [ ] **Step 6:** Commit `feat(evolution): add governed campaign lifecycle`.

## Plan gate

Run targeted suite and canonical regression command. Checkpoint must include migrations, restart matrix, idempotence evidence, files, commit and residual risks.
