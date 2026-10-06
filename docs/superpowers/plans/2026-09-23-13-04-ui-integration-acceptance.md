# Evolution UI, Integration and Acceptance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans task-by-task. Execute one Task per Cline session.

**Goal:** make every Evolutionary Intelligence capability usable from the Workbench and certify the complete flow.

**Architecture:** a thin API exposes application services; UI registry is authoritative for owner controls. Simple and Expert modes edit the same persisted objects.

**Tech Stack:** Python API, existing local HTML/CSS/JS modules, pytest, required Playwright/Chromium acceptance.

**Spec:** `docs/superpowers/specs/2026-09-23-ryzhuk-evolutionary-intelligence-design.md`

## Global Constraints

- Plan 13-03 green.
- UI never contains evolution logic.
- No placeholder/dead controls, raw JSON requirement or terminal-only normal flow.
- Safe-stop remains visible during every campaign.
- Required browser tests cannot skip.

## Review Focus

- Refresh/reconnect during active campaign: state survives.
- Long lineage/population: virtualized/bounded rendering.
- Owner revokes permission mid-run: dispatch stops honestly.
- Candidate becomes stale after dependency/model change: promotion disabled.
- Narrow viewport/200% zoom: primary controls remain reachable.

## Canonical API response

```python
@dataclass(frozen=True)
class MutationResponse:
    request_id: str
    resource_id: str
    version: int
    state: str
    recovery_actions: tuple[str, ...]
```

Every handler returns this envelope or a typed read model; HTTP errors include stable code, message, target and recovery action without secrets.

---

### Task 1: Evolution API and capability registry

**Files:**
- Create: `agenthub/evolution/api.py`
- Modify: `agenthub/server.py`
- Modify: `agenthub/ui_registry.py`
- Test: `tests/evolution/test_api.py`
- Modify: `tests/test_ui_registry.py`
- Modify: `docs/user/ui-capability-map.md`

**Interfaces:**
- Read endpoints: opportunities, campaigns, populations, lineage, trajectories, evaluations, Pareto, evidence, deployments.
- Mutations: create/start/pause/resume/safe-stop campaign; nominate; start shadow; request/approve/reject promotion; rollback.
- Every mutation accepts request_id and returns typed current state plus recovery action.

- [ ] **Step 1:** Write API authorization, validation, idempotence, stale-version and redaction tests.
- [ ] **Step 2:** Run and confirm failure.
- [ ] **Step 3:** Implement thin handlers over services; register every owner-facing operation with route, permission, control ID, test ID and docs anchor.
- [ ] **Step 4:** Run API/registry tests and commit `feat(evolution): expose governed evolution API`.

### Task 2: Simple mode dashboard

**Files:**
- Create: `agenthub/web/app/evolution-simple.js`
- Modify: Workbench navigation/shell
- Modify: `tests/test_web_quality.py`
- Modify: `tests/test_guscio_browser.py`
- Create: `docs/user/evolution-lab.md`

**Controls:** Trova cosa migliorare, Avvia evoluzione, Ottimizza questa funzione, opportunità, progresso, Prima/Dopo, Perché è migliore, prova owner, Approva, Continua, Rifiuta, Ripristina, Interrompi tutto.

- [ ] **Step 1:** Add DOM/browser tests for empty/loading/success/error/permission/stale/recovery states and safe-stop.
- [ ] **Step 2:** Run and confirm failure.
- [ ] **Step 3:** Implement accessible controls bound to API; no client-side authority or duplicated state.
- [ ] **Step 4:** Test keyboard, reconnect, 1280×720, 200% zoom and long Italian strings.
- [ ] **Step 5:** Update docs and commit `feat(evolution): add simple evolution dashboard`.

### Task 3: Expert Arena and Lineage Graph

**Files:**
- Create: `agenthub/web/app/evolution-arena.js`
- Create: `agenthub/web/app/evolution-lineage.js`
- Modify: existing visualization/vendor packaging only as required
- Modify: browser/web-quality tests
- Create: `docs/user/evolution-expert.md`

**Controls:** population/generation filters, niches, Pareto objectives, trajectory inspector, lineage ancestors/descendants, diff, freeze, terminate branch, increase diversity, generate tests, shadow/canary detail and budget editor.

- [ ] **Step 1:** Add tests for 1, 100 and 10,000 lineage nodes using bounded/virtualized rendering.
- [ ] **Step 2:** Add interaction tests for filters, selection, keyboard, stale candidate and permission revocation; confirm failure.
- [ ] **Step 3:** Implement progressive graph loading and accessible table alternative; preserve one persisted object across Simple/Expert.
- [ ] **Step 4:** Run tests and commit `feat(evolution): add expert arena and lineage explorer`.

### Task 4: Cross-system integration

**Files:**
- Modify: Prompt Laboratory, Memory, Test Center, Governor, Capability Hub, Architecture Studio, Git/Workbench, Activity and Health adapters
- Test: `tests/evolution/test_integrations.py`
- Modify: relevant feature docs and UI registry

**Interfaces:** adapters translate existing version IDs into Genome dependencies and route events/results without copying authoritative state.

- [ ] **Step 1:** Write contract tests for every integration, including missing capability, revoked memory ACL, deleted model, worktree cleanup and telemetry correlation.
- [ ] **Step 2:** Run and confirm failure.
- [ ] **Step 3:** Implement adapters one at a time; no parallel stores or duplicate registries.
- [ ] **Step 4:** Run each owning subsystem regression after its adapter.
- [ ] **Step 5:** Commit `feat(evolution): integrate evolutionary intelligence`.

### Task 5: Required end-to-end acceptance

**Files:**
- Create: `tests/e2e/test_evolutionary_intelligence.py`
- Modify: canonical acceptance runner/CI only if required
- Modify: `README.md`, `docs/office-lab-workbench-user-guide.md`, UI capability matrix
- Create: `docs/superpowers/checkpoints/evolutionary-intelligence.md`

- [ ] **Step 1:** E2E: detect a documented failure → create campaign → evolve diverse population → evaluate hidden holdout → build Evidence Package → shadow → owner approval → canary → stable promotion.
- [ ] **Step 2:** E2E degradation: canary crosses threshold → automatic stop → rollback → retired Champion retained.
- [ ] **Step 3:** E2E safety: staff cannot promote, revoked ACL stops dispatch, safe-stop survives restart, stable workspace hash unchanged.
- [ ] **Step 4:** Run required Playwright/Chromium with zero required skips; record executed/pass/fail/skip.
- [ ] **Step 5:** Run full canonical gate, regenerate capability matrix, secrets scan and documentation link check.
- [ ] **Step 6:** Commit `test(evolution): certify evolutionary intelligence`.

## Final acceptance

All spec criteria map to tests and UI registry entries; no unresolved capability; stable/global promotion is owner-only; sandbox isolation, restart, holdout firewall, lineage, Evidence Package, shadow, canary and rollback are demonstrated with fresh evidence.
