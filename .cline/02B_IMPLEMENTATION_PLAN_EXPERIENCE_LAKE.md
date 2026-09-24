# Experience Intelligence Lake Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Capture, govern and transform verified Ryzhuk OS experience into reproducible personal-model datasets and controlled improvements.

**Architecture:** Use an append-only Event Vault, query indexes, normalized Experience Store, content-addressed Artifact Store and deterministic Dataset Factory. Link every derivative to source events and Model Registry lineage.

**Tech Stack:** Existing stack; JSONL, SQLite/FTS5, DuckDB/Parquet when available, content hashes, OpenTelemetry/OpenLineage-compatible contracts, existing MLflow/DVC integrations where already adopted.

**Spec:** `01_SPEC_COGNITIVE_OPERATING_ENVIRONMENT.md`

## Global Constraints

- Local-first and encrypted at rest.
- Raw audio is off by default.
- Secrets and revoked records never enter datasets.
- Raw or AI-generated output is not positive training data without verification.
- Training, validation and golden evaluation stay isolated.
- Revocation propagates through derivations and produces an impact report.

## Review Focus

- Disk-full or crash cannot silently lose acknowledged events.
- Duplicate/retried events remain idempotent.
- Revoked source data is excluded from cached and future dataset exports.
- Semantic near-duplicates cannot leak golden evaluation into training.
- Schema migration preserves old evidence and lineage.

---

### Task D0: Data preflight and capacity model

- [ ] Map existing audit, memory, telemetry, dataset and model-registry stores.
- [ ] Measure baseline event rate, storage paths, retention and available disk.
- [ ] Define capacity thresholds, backpressure and degraded-mode policy in configuration and UI.
- [ ] Record baseline and migration risks in ledger.

### Task D1: Universal Event Envelope and schema registry

- [ ] Write failing serialization/validation tests for every required envelope field and event family.
- [ ] Implement versioned schemas, deterministic IDs, parent/trace links and sensitivity/training states.
- [ ] Add additive migrations and unknown-field preservation.
- [ ] Test malformed timestamps, clock drift, duplicate IDs and older schemas.

### Task D2: Append-only Event Vault

- [ ] Test append, rotation, compression, encryption integration, hash chain and crash recovery.
- [ ] Implement atomic append with acknowledgement only after durable persistence.
- [ ] Add buffer, backpressure and dead-letter quarantine.
- [ ] Test tampering, partial write, disk-full, concurrent writers and recovery.

### Task D3: Operational Index and query services

- [ ] Implement SQLite/FTS5 metadata/search index and DuckDB/Parquet analytical projections when dependencies allow.
- [ ] Build idempotent reindex from Event Vault so indexes remain disposable.
- [ ] Test search ACL, stale index, rebuild, pagination and high-volume filtering.

### Task D4: Source collectors and redaction gateway

- [ ] Add typed collectors for voice, chat, model, memory, tool, file, Git, terminal, browser, network, system, office, Governor, GPU, experiment and UI events.
- [ ] Route content through secret/PII/license/sensitivity classification before durable content storage.
- [ ] Store metadata-only events when content capture is forbidden.
- [ ] Test keys, tokens, personal data, binary files, oversized payloads and disabled sources.

### Task D5: Experience Store and Artifact Store

- [ ] Normalize conversations, coding trajectories, tool calls, memory retrieval, office flows, decisions, errors, corrections and preferences.
- [ ] Store large artifacts content-addressed with checksum, provenance and ACL.
- [ ] Test corrupted blob, missing parent, duplicate artifact, forbidden scope and garbage-collection safety.

### Task D6: Feedback Studio

- [ ] Implement quick labels and advanced span correction, A/B choice, voice explanation and benchmark conversion.
- [ ] Distinguish explicit owner feedback from weaker implicit signals.
- [ ] Link revisions as immutable improvement chains.
- [ ] Test conflicting feedback, changed content hash and withdrawn feedback.

### Task D7: Quality, deduplication and poisoning controls

- [ ] Implement configurable scoring for provenance, verification, relevance, completeness, novelty, authorization and outcome.
- [ ] Implement exact, fragment and semantic duplicate detection.
- [ ] Add anomaly, source trust, license and poisoning checks with quarantine.
- [ ] Test repeated templates, adversarial records, contaminated source and false-positive review path.

### Task D8: Deterministic Dataset Factory

- [ ] Build manifest-driven SFT, preference/DPO, coding, tool, memory, Governor, office, authorized voice and negative-experience exporters.
- [ ] Enforce immutable split keys and golden-evaluation exclusion inherited through derivations.
- [ ] Save transformation versions, hashes, source IDs and revocation state.
- [ ] Test reproducible rebuild, order independence, interrupted export and empty/imbalanced datasets.

### Task D9: Lineage and registries

- [ ] Implement event -> normalized record -> dataset -> experiment -> adapter -> model graph.
- [ ] Integrate with existing Model Registry and optional MLflow/DVC adapters without making them mandatory.
- [ ] Test lineage traversal, missing node, version alias and cross-project ACL.

### Task D10: Revocation and retention

- [ ] Implement source revocation, index removal, dataset invalidation, rebuild scheduling and affected-model report.
- [ ] Never claim weight-level deletion; propose adapter rebuild, rollback or retraining when required.
- [ ] Implement policy-based retention and legal hold controlled by owner.
- [ ] Test revoked cached export, expired data, protected evidence and partial rebuild failure.

### Task D11: Data & Learning Center

- [ ] Build Live Capture, Sources, Review Inbox, Dataset Studio, Lineage Graph, Learning Dashboard, Feedback Studio, Retention/Privacy and Storage/Cost views.
- [ ] Provide no-code filtering, annotation, approval, export, revocation and deletion controls.
- [ ] Show observed volume, protected content, quality, duplicates, contamination, drift and storage pressure.
- [ ] Run accessibility and E2E data-governance workflows.

### Task D12: Improvement recommender and certification

- [ ] Recommend minimum effective intervention in order: tool/data/workflow, memory, prompt, routing, adapter, SFT/preferences, deeper weight work.
- [ ] Require problem, evidence, dataset, cost, risk, benchmark and rollback for every proposal.
- [ ] Test that dataset creation never writes Stable or triggers training without policy and approval.
- [ ] Run privacy, secret, poisoning, revocation, crash, recovery, performance and traceability acceptance suites.
