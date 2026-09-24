# Cognitive UI and Observatory Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the advanced Ryzhuk OS shell, operating modes and verifiable Cognitive Observatory.

**Architecture:** Extend the existing desktop shell and Observatory. Use one shared event/query API and reusable UI surfaces; do not create page-specific copies of assistant, approval, inspector or telemetry logic.

**Tech Stack:** Existing repository stack discovered in Task 0; OpenTelemetry-compatible event contracts; existing frontend framework and test runner.

**Spec:** `01_SPEC_COGNITIVE_OPERATING_ENVIRONMENT.md`

## Global Constraints

- Preserve existing user changes and architecture.
- Label information observed, declared, inferred, verified, contradicted or unavailable.
- Do not claim access to hidden provider reasoning.
- Every user-facing backend capability has frontend or voice access.
- Critical actions continue through Capability Broker and owner policy.

## Review Focus

- Restart during a live mission restores layout and trace position without repeating side effects.
- A model with no reasoning field shows unavailable plus Decision Record, never a fabricated trace.
- Ten or more simultaneous agents remain filterable and do not freeze the UI.
- Keyboard-only and screen-reader operation can reach every critical control.
- Emergency controls remain available when normal telemetry is degraded.

---

### Task U0: Repository preflight and integration map

- [ ] Detect actual backend/frontend paths, state management, event bus, test commands and existing Package 1–4 components.
- [ ] Record baseline build, test, lint and typecheck commands/results in `05_PROGRESS_LEDGER.md`.
- [ ] Produce mapping `requirement -> existing component -> extension point -> test -> UI` before creating files.
- [ ] Fail the task if a proposed component duplicates Assistant Dock, approvals, audit, memory, Observatory or Model Registry.

### Task U1: Cognitive event contracts and query boundary

- [ ] Write failing schema tests for trace, Decision Record, evidence reference, verification and six truth labels.
- [ ] Implement versioned contracts and additive migrations following repository conventions.
- [ ] Add query interfaces for timeline, agent lanes, graph and inspector without exposing Secret Store values.
- [ ] Test invalid labels, missing provenance, truncated reasoning and incompatible schema versions.
- [ ] Run focused tests, suite, lint/typecheck; review diff and checkpoint atomically.

### Task U2: Adaptive desktop shell and navigation

- [ ] Write failing navigation/state tests for Home, Workspace, Missions, Offices, Assistant, Automations, Models, Memory, Observatory, Lab, Health and Settings.
- [ ] Implement one adaptive NavigationView-equivalent, breadcrumb and deep-link router using existing design tokens.
- [ ] Persist layout profile, density, panel sizes and multi-monitor-safe window state.
- [ ] Test small window, missing monitor, corrupted layout and back/forward navigation.

### Task U3: Global Assistant Dock and Command Center

- [ ] Test persistent voice state across route changes, barge-in, mute, pause, cancel and provider fallback.
- [ ] Implement dock with transcript, model/provider, local/API state, waveform, interrupt and expansion.
- [ ] Implement `Ctrl+K` Command Center for pages, files, models, missions and typed capability actions.
- [ ] Enforce broker authorization for commands and test ambiguous, denied and unavailable actions.

### Task U4: Owner Inbox and universal Inspector

- [ ] Test one queue for approvals, costs, promotions, anomalies and reviews with expiry and exact resource binding.
- [ ] Implement approve, modify, deny and postpone without losing mission state.
- [ ] Implement one Inspector contract for agents, missions, offices, files, models, GPU and workflows.
- [ ] Test stale approval, changed hash, deleted resource and insufficient evidence.

### Task U5: Operating modes and saved workspaces

- [ ] Implement Focus, Builder, Mission Control, Office Operations, Cognitive Observatory, Forensic, Model Lab, Simulation and Emergency profiles.
- [ ] Make modes views over shared state, never separate data stores.
- [ ] Add Simple, Advanced, Technical and Forensic detail levels plus Comfortable/Compact/Technical density.
- [ ] Test profile switch during work, custom layouts, reset and recovery after crash.

### Task U6: Builder Studio and Mission Control

- [ ] Integrate existing file explorer, tab editor, Git diff, persistent terminal, preview, tests and assistant into resizable panels.
- [ ] Implement mission graph, evidence-based progress, dependencies, blocks, cost, checkpoints and pause/resume/cancel/rollback.
- [ ] Test terminal persistence, unsaved file protection, mission resume and idempotent cancellation.

### Task U7: Cognitive Observatory live views

- [ ] Implement synchronized Agent Lanes, unified timeline, filters and anomaly-only view.
- [ ] Implement Cognitive Graph and Decision Matrix with evidence links.
- [ ] Implement Model Mind Comparison without presenting declarations as verified facts.
- [ ] Add virtualization/backpressure tests for high event volume and many concurrent agents.

### Task U8: Decision Record and independent verification

- [ ] Require structured Decision Record before significant actions when provider reasoning is missing.
- [ ] Capture exposed reasoning separately from final response and record truncation/availability.
- [ ] Connect Critic, Policy, Evidence, Action and Outcome verification results to the same trace.
- [ ] Test plan/action divergence, unsupported source, false success claim and out-of-scope memory.

### Task U9: Forensic replay, Simulation and Emergency

- [ ] Implement immutable replay cursor, checkpoint state, speed control and jump-to-anomaly.
- [ ] Implement dry-run impact preview for files, permissions, cost, tests and rollback.
- [ ] Implement freeze agent, revoke network, block writes, terminate GPU and export incident through broker policies.
- [ ] Test degraded telemetry, offline mode, partial rollback and emergency action audit.

### Task U10: Health, accessibility and UI certification

- [ ] Add health state and actionable diagnostics for assistant, voice, models, memory, database, GitHub, browser, terminal, Governor, GPU and disk.
- [ ] Test keyboard navigation, focus order, screen reader names, contrast, zoom and reduced motion.
- [ ] Run E2E flows for daily work, programming, mission, office, incident and model comparison.
- [ ] Update traceability and ledger with commands, results and screenshots/evidence.
