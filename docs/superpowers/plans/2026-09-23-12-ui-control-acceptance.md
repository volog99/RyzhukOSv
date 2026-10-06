# Final UI Control and Acceptance Certification Plan

> **Execution order:** last plan only. It certifies already implemented behavior; it must not invent APIs, stores or placeholder controls. Use one Cline task per task below.

**Goal:** certify that every owner-facing RyzhukOS capability is reachable, understandable, authorized, documented and browser-tested without terminal or manual API use.

**Prerequisites:** Plans 00A, 01–11, 03A and 11A green; UI registry contains no unresolved entry; canonical quality gate available.  
**Out of scope:** new features, backend invention, broad refactors, ryzhukai.net integration.  
**Read first:** `agenthub/ui_registry.py`, generated capability matrix, canonical quality runner, browser test configuration, specification acceptance sections.

## Certification invariants

- Every owner-facing backend operation maps to a visible control, permission, handler, loading/empty/error/success/recovery states, test and documentation anchor.
- Internal callbacks/streams may lack a direct button only with a recorded reason and a visible health/result/recovery surface.
- Simple and Expert modes edit the same persisted version.
- Safe-stop remains keyboard-reachable during Governor activity.
- Destructive actions show exact targets and confirmation; reversible actions expose undo/rollback.
- Secrets are never returned after save.
- No required browser test may skip in final acceptance.

## Task 1 — Freeze and validate the capability matrix

**Files:** modify `docs/user/ui-capability-map.md`, `agenthub/ui_registry.py`, `tests/test_ui_registry.py`, `tests/test_web_quality.py`.

- [ ] Generate the matrix from the registry and fail on duplicate IDs, missing backend operation, missing DOM test ID, missing permission, unresolved status or missing docs anchor.
- [ ] Compare all public owner-mutating routes against the registry; exceptions must be exact, minimal and justified.
- [ ] Compare the registry against required controls for Workspace, terminal, Offices/AI Architect, models, forms, Front Desk, quote simulation, Git/GitHub, capabilities/skills, studios, Governor, Test Center, health, demos and settings.
- [ ] Stop and return the owning earlier plan for any missing implementation; do not repair it here.

## Task 2 — Required browser acceptance

**Files:** modify `tests/e2e/test_ui_capability_parity.py`, `tests/test_guscio_browser.py`, canonical runner and CI only if needed.

- [ ] Install/use `.[dev,browser]` and Chromium in the dedicated acceptance job.
- [ ] Fail if Playwright, Chromium, server fixture or any mandatory browser suite is unavailable.
- [ ] Exercise every registered control for success, loading, disabled/permission, error and relevant conflict/recovery state.
- [ ] Verify keyboard order/focus/dialogs, 200% zoom, 1280×720, long strings, reconnect/restart and no dead ends.
- [ ] Record executed/pass/fail/skip counts; required skip count must be zero.

## Task 3 — Cross-role, persistence and recovery audit

- [ ] Prove Governor/global configuration owner-only; staff/clients see only authorized surfaces.
- [ ] Restart during terminal, sync, import, Work Order and graph run; verify idempotence and honest state.
- [ ] Verify workspace conflict protection, recoverable deletion, secret redaction, revoked capability/provider behavior and safe-stop.
- [ ] Verify configuration exports contain no secrets and versioned objects round-trip.

## Task 4 — Final documentation and guided proof

**Files:** create/update `docs/office-lab-workbench-user-guide.md`; modify `README.md`, capability map and feature guides; create/update final E2E scenario.

- [ ] Consolidate verified behavior from all plans only after browser acceptance.
- [ ] Include owner workflows, permissions, recovery, known limits and screenshots from the current build.
- [ ] Run guided E2E: local workspace → Front Desk → imported form → simulated quote → Office Architect approval → two-office governed work/reviewer → report; plus fake-server GitHub read-only and PR-granted cases.
- [ ] Ensure all per-feature docs and registry anchors resolve.

## Task 5 — True global gate and final report

Run the single canonical acceptance command. It must include full pytest, Ruff check and format over `agenthub tests scripts`, mypy, contract/E2E suites and required browser tests. Regenerate the capability matrix after the last change and rerun the gate.

**Acceptance:** zero failures; zero required skips; no unresolved/placeholder registry entries; clean diff limited to certification fixes; current screenshots/docs; secrets scan clean.

**Stop:** if a missing feature, architecture contradiction, flaky required test or security issue appears, mark FAIL, identify the owning earlier plan and stop. Two correction attempts maximum for a certification-only defect.

**Final report format:** RESULT, BASE/HEAD, COMMITS, FILES, TEST COUNTS, BROWSER COUNTS, CAPABILITY COVERAGE, DOCS, SECURITY/SECRET CHECK, RISKS, NEXT. A verbal “complete” is not evidence.
