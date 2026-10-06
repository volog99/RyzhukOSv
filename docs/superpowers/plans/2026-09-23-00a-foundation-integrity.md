# Foundation Integrity and Delivery Contract Plan

> **Execution order:** mandatory after Plan 00 and before Plan 01. Use `superpowers:executing-plans` and TDD. One Cline task may execute one numbered task only.

**Goal:** remove architectural blockers before feature work: one migration owner, OS-backed secrets, one quality gate, and an early UI capability registry.

**Prerequisites:** Plan 00 read; clean worktree; baseline test report captured.  
**Out of scope:** Office features, GitHub operations, visual redesign.  
**Read first:** `agenthub/store.py`, `agenthub/contract_store.py`, `agenthub/durable.py`, `agenthub/security_state.py`, `agenthub/web/index.html`, `pyproject.toml`, `scripts/quality_gate.py`, `.github/workflows/tests.yml`.

## Task 1 — Single migration owner

**Files:** Modify `agenthub/store.py`; create `agenthub/migrations.py`; modify/adapt `agenthub/contract_store.py`, `agenthub/durable.py`; tests `tests/test_migrations.py`.

**Contract:** `inspect_schema_version(connection) -> SchemaState` performs no writes; `apply_migrations(connection, target) -> MigrationReport` is transactional and idempotent. Initialization order is: open connection read-only enough to inspect metadata → reject future schema before PRAGMA/DDL writes → bootstrap unversioned legacy DB → one atomic migration owner → construct repositories. Retire or delegate legacy `_migrate()`; component stores never own independent DDL.

- [ ] Test populated legacy DB, empty DB, interrupted migration, retry, downgrade rejection and future-version no-byte-change.
- [ ] Implement migration ledger and adapters for all existing DDL.
- [ ] Prove restart idempotence and rollback on failure.

**Stop:** any repository still creates overlapping tables outside the migration owner.

## Task 2 — SecretStore and credential references

**Files:** create `agenthub/secret_store.py`, `agenthub/contracts/credentials.py`; modify `agenthub/store.py`, provider credential paths and `pyproject.toml`; tests `tests/test_secret_store.py`, `tests/test_credential_migration.py`.

**Contract:** `SecretStore.put/get/delete/list_metadata`; application tables persist only opaque `secret_ref`, provider, label, timestamps and scopes. Primary backend uses OS keyring; encrypted local fallback requires owner unlock and stores ciphertext outside application tables. Logs, exports, checkpoints and API responses never contain secret values.

- [ ] Test keyring backend, non-Windows fallback, locked state, revoke, expiry, restart, redaction and unavailable backend.
- [ ] Migrate existing `credentials.secret` values transactionally: write secret → verify reference → clear plaintext; preserve recovery log without secret.
- [ ] Add owner UI/API to add, test, relabel and revoke credentials without terminal or pasted commands.

**Stop:** plaintext remains in SQLite/API/logs or migration cannot be safely resumed.

## Task 3 — Canonical quality gate

**Files:** modify `scripts/quality_gate.py`, `pyproject.toml`, `.github/workflows/tests.yml`; create `scripts/run_acceptance.py`; tests `tests/test_quality_gate_contract.py`.

**Contract:** one documented command is used locally and in CI; it covers `agenthub`, `tests`, `scripts`, contract tests and E2E discovery. The final acceptance mode installs `.[dev,browser]`, Chromium, and fails if browser tests are skipped.

- [ ] Replace mixed unittest/pytest paths with the canonical runner.
- [ ] Report executed/pass/fail/skip counts by suite.
- [ ] Keep fast per-task selectors, but every plan ends with the same canonical regression command.

**Stop:** CI and local commands select different files or final browser coverage can skip.

## Task 4 — UI capability registry before UI work

**Files:** create `agenthub/ui_registry.py`; modify `agenthub/server.py`, `agenthub/web/index.html`; tests `tests/test_ui_registry.py`, `tests/test_web_quality.py`, `tests/test_guscio_browser.py`; docs `docs/user/ui-capability-map.md`.

**Contract:** each owner-visible capability registers `id, route, control, permission, backend_operation, test_id, docs_anchor, status`. Missing backend/test/docs makes the registry validation fail. Every later vertical plan updates these files in the same task.

- [ ] Seed existing capabilities.
- [ ] Render registry-derived availability/disabled reasons.
- [ ] Add parity test rejecting controls without callable backend and backend actions without a discoverable control.

**Checkpoint:** changed files, exact commands/results, migration evidence, secrets redaction evidence, registry coverage and residual risks. Commit only after all four tasks are green.
