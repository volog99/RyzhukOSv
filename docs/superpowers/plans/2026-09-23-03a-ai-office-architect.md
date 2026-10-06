# AI Office Architect and Office Completeness Plan

> **Execution order:** mandatory after Plan 03 and before Plan 04. Use TDD. One Cline task per numbered task.

**Goal:** deliver the missing AI-assisted, research-grounded office creation flow and complete Office Studio operations before intake work.

**Prerequisites:** Plans 00–03 and 00A green; SecretStore and UI registry available.  
**Out of scope:** publishing to ryzhukai.net, autonomous web actions, unsupervised approval.  
**Read first:** specification sections on Offices/AI Architect, `agenthub/contracts/models.py`, `agenthub/model_gateway.py`, `agenthub/contract_store.py`, Plan 03 and UI registry.

## Task 1 — Canonical provider discovery contract

**Files:** modify `agenthub/contracts/models.py`, `agenthub/model_gateway.py`; create `agenthub/provider_sync_store.py`; modify Plan-03 implementation files; tests `tests/test_provider_discovery.py`, `tests/test_provider_sync_store.py`.

**Contracts:** `ProviderCredentialRef` contains only `secret_ref`; `ProviderConnection`, `ProviderSyncRun`, `ModelSnapshot`, `ModelDiff` persist provenance and confidence. Adapters cover OpenRouter, OpenAI, Anthropic and owner-defined OpenAI-compatible providers.

- [ ] Test pagination, rate limits, partial failure, rename/deprecation, metadata confidence, snapshot diff and restart visibility.
- [ ] Refresh all configured providers; never label the action OpenRouter-only.
- [ ] Surface per-provider results, timestamps, errors and retry controls.

## Task 2 — Research and draft contracts

**Files:** create `agenthub/contracts/office_architect.py`, `agenthub/office_research_store.py`; tests `tests/contracts/test_office_architect.py`, `tests/test_office_research_store.py`.

**Contracts:** `ResearchRun`, `ResearchSource`, `ResearchClaim`, `OfficeDraft`, `DraftDecision`. Every material draft field links to claims and sources; external content is untrusted data. Runs and decisions are restart-safe and auditable.

- [ ] Test URL/source allowlist, hostile prompt injection text, missing provenance, conflicting sources, stale evidence and schema-invalid drafts.
- [ ] Reject unsourced material claims and drafts that contain secret/requested-action leakage.

## Task 3 — AI Office Architect service

**Files:** create `agenthub/office_architect.py`, `agenthub/office_architect_api.py`; modify `agenthub/server.py`; tests `tests/test_office_architect.py`, `tests/test_office_architect_api.py`.

**Contract:** `start_research`, `add_owner_source`, `build_draft`, `validate_draft`, `compare_draft`, `approve_draft`, `reject_draft`. Research requires explicit owner intent and bounded scope; only owner approval can create/update an office version.

- [ ] Use schema-constrained model output and deterministic validation.
- [ ] Keep assumptions separate from sourced facts.
- [ ] Audit model, prompt version, sources, cost estimate, decisions and final changes.

## Task 4 — Complete Office Studio operations

**Files:** modify the Plan-03 repository/API; tests `tests/test_office_studio.py`, `tests/test_office_api.py`.

**Contract:** add duplicate, promote baseline, rollback, template instantiate, import/export configuration pack, and full role/tool/model/budget/gate/test editing. Configuration packs are versioned, validated, secret-free and round-trip stable. Migrate all five built-ins through the same contract.

## Task 5 — Owner UI and documentation

**Files:** modify `agenthub/web/index.html`, `agenthub/ui_registry.py`, browser/web-quality tests; create `docs/user/ai-office-architect.md`, update `docs/user/ui-capability-map.md`.

- [ ] Wizard: describe office → authorize research scope → inspect sources/claims → edit draft → validate → approve/reject.
- [ ] Add every Office operation as a visible control with safe confirmation and undo/rollback where applicable.
- [ ] Test owner-only access, keyboard use, narrow viewport, restart/resume and zero terminal dependency.

**Stop:** no approval without provenance; no UI control without implemented backend/test/docs.  
**Checkpoint:** files, commands/results, source fixtures, rejected hostile cases, UI registry delta, restart proof, risks.
