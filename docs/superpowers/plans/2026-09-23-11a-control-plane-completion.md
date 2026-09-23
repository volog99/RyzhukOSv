# Control Plane Completion Plan

> **Execution order:** mandatory after Plan 11 and before Plan 12. Plan 12 is certification only.

**Goal:** implement every remaining backend/API operation promised by the specification so final UI acceptance never invents behavior.

**Prerequisites:** Plans 00–11 plus 00A and 03A green; UI registry current.  
**Out of scope:** new product concepts, ryzhukai.net synchronization, weakening confirmations.  
**Read first:** specification Workbench/App Launcher/Problems/terminal/Git sections, Plans 02/05/09/12, UI registry.

## Task 1 — Workspace file operations and recovery

**Files:** extend workspace contracts/store/API; modify UI; tests plus docs.

**Contract:** create, rename, duplicate, move, trash/recover, favorites, recents, content index/search, typed previews, system-open policy, autosaved drafts, external-change conflict resolution. All paths remain inside approved roots; destructive actions use recoverable trash and explicit confirmation.

## Task 2 — Persistent terminal and diagnostics

**Contract:** persistent sessions, split panes, session list/reconnect, search, copy/export log, restart, close, resize and bounded history. Problems panel aggregates diagnostics with source, severity, path/line, quick action and stale marker. Console/network views expose only local app telemetry and redact secrets.

## Task 3 — Complete local Git

**Contract:** status, diff, stage/unstage selected hunks/files, commit, branches, log, stash, conflict inspection and safe abort. Remote push/pull remains separately permissioned. Every mutating action has preview, target and recovery guidance.

## Task 4 — App Launcher and environment actions

**Contract:** searchable command/app launcher with permission-aware actions; environment manager performs approved dependency checks/install actions through backend jobs, never pasted shell commands. Record provenance and rollback guidance.

## Task 5 — One capability lifecycle

**Files:** refactor `plugin_center.py`, `capability_hub.py`, `capability_install.py`, `tool_catalog.py`; migration and compatibility tests; docs.

**Contract:** Capability Hub extends the Plan-05 Plugin Center; one authoritative `CapabilityRecord`, store and state machine handles discover → inspect → grant → install → health → disable/revoke/remove. Migrate Plan-05 records; do not create a parallel registry. Skills reference capabilities through IDs.

## Task 6 — Packaging and document imports

**Files:** modify `pyproject.toml`, `agenthub/parsers.py`, form import tests and docs.

**Contract:** PDF, DOCX and XLSX parsers are normal supported dependencies (`pypdf`, `python-docx`, `openpyxl`); OCR remains capability-gated. XLSX values/formulas are distinguished, sheets are bounded, macros are never executed, and imports expose warnings/unmapped content.

## Task 7 — Per-capability parity closure

For every task above, update `agenthub/ui_registry.py`, `agenthub/web/index.html`, `tests/test_web_quality.py`, required browser tests, `docs/user/ui-capability-map.md` and the feature guide in the same commit. Split this plan into one Cline task per numbered task.

**Stop:** unresolved registry entries, placeholder controls, skipped required browser tests, duplicate stores, or operations lacking permission/confirmation/recovery semantics.  
**Checkpoint:** capability matrix delta, exact tests/results, browser executed/pass/skip counts, screenshots, docs links and residual risks.
