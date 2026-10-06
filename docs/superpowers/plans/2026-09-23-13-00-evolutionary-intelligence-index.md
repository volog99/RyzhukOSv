# Ryzhuk Evolutionary Intelligence — Execution Index

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Execute one Task per Cline session; checkbox syntax tracks completion.

**Goal:** implementare Evolutionary Intelligence dopo il completamento certificato del Piano 12.

**Architecture:** four vertical plans share typed contracts, the canonical migration owner, UI registry, Test Center, Governor and hierarchical memory. No parallel registries or direct stable-state mutation.

**Tech Stack:** Python 3.10+, SQLite, pytest, existing local web UI, OpenTelemetry GenAI, existing model/provider gateway.

**Spec:** `docs/superpowers/specs/2026-09-23-ryzhuk-evolutionary-intelligence-design.md`

## Preconditions

- Plan 12 final acceptance is green with zero required browser skips.
- Clean worktree created at execution time.
- Canonical quality command and UI capability registry exist.
- SecretStore and hierarchical memory ACL are operational.
- No ryzhukai.net integration.

## Review Focus

- A Plan 13 task started before Plan 12 certification must stop without edits.
- A task loading the entire repository/spec instead of its bounded context must be reduced before work.
- A required interface absent from the live code must update the plan, not be guessed.
- A test/browser gate that skips must fail final acceptance.
- A checkpoint without exact command/count/commit evidence is incomplete.

## Binding order

1. `13-01-evolution-domain-persistence.md`
2. `13-02-population-experiment-engine.md`
3. `13-03-evaluation-promotion-learning.md`
4. `13-04-ui-integration-acceptance.md`

Do not begin a plan before the previous plan has targeted tests, canonical regression gate, checkpoint and reviewed commit. Within a plan execute one Task per Cline session.

## Inherited assignment envelope

Every Task inherits:

- **Result:** only the named independently testable deliverable.
- **Out of scope:** later Tasks, unrelated refactors, provider lock-in, direct production modification.
- **Reads:** this index, current plan, cited spec sections and named files; use `rg` before opening large files.
- **Writes:** named files only; explain any additional file in the checkpoint before editing.
- **Cycle:** baseline → failing test → minimal implementation → passing test → local refactor → canonical regression.
- **Limits:** two correction attempts for one failure; then stop with root-cause evidence.
- **Stop:** incompatible live interfaces, missing prerequisite, secret exposure, required permission expansion, flaky unreproducible test or unlisted architecture change.
- **Parity:** each owner-facing backend operation updates UI registry, UI, browser/web-quality tests and docs in the same Task.
- **Report:** RESULT, FILES, TESTS with counts, COMMITS, RISKS, NEXT.

## Global invariants

- Experiments never mutate stable objects.
- Stable/global promotion requires owner approval.
- Generator cannot be sole certifier.
- Final holdout is hidden from optimizers.
- Every run is restart-safe, reproducible and provenance-complete.
- Safe-stop, budget and permission boundaries remain active.
- No normal workflow requires terminal or raw JSON.

## Final gate

Use the repository's canonical acceptance command. It must cover pytest, Ruff check/format for `agenthub tests scripts`, mypy, required browser E2E, migration/restart tests and secrets scan. Required skip count is zero. Regenerate the UI capability matrix after the last change.
