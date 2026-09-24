# Ryzhuk OS Voice Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a provider-neutral, voice-first personal assistant for Ryzhuk OS with local memory, Governor orchestration, controlled tools, frontend controls, verification and rollback.

**Architecture:** Keep all model access behind a Model Gateway. Keep voice, memory, permissions and tools in Ryzhuk OS. Use a Capability Broker as the only path from model output to system actions.

**Tech Stack:** Existing Ryzhuk OS stack; SQLite/FTS5 for local memory; typed JSON schemas for plans/tools; pluggable STT/TTS; DeepSeek and OpenRouter adapters; existing frontend and test infrastructure.

**Spec:** `docs/specs/RYZHUK_OS_VOICE_ASSISTANT_SPEC.md`

## Global Constraints

- Memory and identity must survive model/provider changes.
- Default autonomy is Autonomo sorvegliato.
- Irreversible actions and permission expansion require explicit confirmation.
- No raw audio retention by default.
- Every backend capability needs a frontend or voice path.
- Every material action needs audit, verification and rollback where applicable.
- Keep provider secrets out of prompts and logs.

## Review Focus

- Provider changes during an active mission must preserve context and idempotency.
- Voice interruption must stop speech without duplicating tool calls.
- Memory ACL failures must deny access rather than leak context.
- A failed tool or test must stop dependent mission tasks.
- Restart after crash must resume from a checkpoint without repeating side effects.

---

### Task 1: Define contracts and capability schemas

**Files:**
- Create: `docs/contracts/assistant_contracts.md`
- Create: `schemas/action_plan.schema.json`
- Create: `schemas/tool_call.schema.json`
- Test: `tests/contracts/test_assistant_contracts.py`

- [ ] Define `ActionPlan`, `ToolCall`, `ConfirmationRequest`, `MissionState` and `ProviderModelProfile` schemas.
- [ ] Add validation tests for valid, missing-field and unauthorized payloads.
- [ ] Document idempotency keys and error categories.
- [ ] Run the contract tests.

### Task 2: Implement Model Gateway and provider adapters

**Files:**
- Create: `ryzhuk_os/models/gateway.py`
- Create: `ryzhuk_os/models/providers/deepseek.py`
- Create: `ryzhuk_os/models/providers/openrouter.py`
- Create: `ryzhuk_os/models/registry.py`
- Test: `tests/models/test_gateway.py`
- Test: `tests/models/test_provider_adapters.py`

- [ ] Implement one normalized request/response interface.
- [ ] Add model discovery, capability metadata and health checks.
- [ ] Add manual selection, policy routing and ordered fallback.
- [ ] Add structured output and tool-call validation.
- [ ] Test provider failure, timeout, invalid JSON and fallback behavior.

### Task 3: Implement local memory and ACLs

**Files:**
- Create: `ryzhuk_os/memory/store.py`
- Create: `ryzhuk_os/memory/schema.sql`
- Create: `ryzhuk_os/memory/retrieval.py`
- Create: `ryzhuk_os/memory/policy.py`
- Test: `tests/memory/test_store.py`
- Test: `tests/memory/test_acl.py`

- [ ] Create hierarchical memory tables and FTS5 indexes.
- [ ] Implement provenance, confidence, versioning and retention.
- [ ] Enforce read/write/delete ACLs before retrieval or mutation.
- [ ] Add explicit remember, forget and scope commands.
- [ ] Test model-independent retrieval, conflicts and denied access.

### Task 4: Implement Assistant Core and autonomy policy

**Files:**
- Create: `ryzhuk_os/assistant/core.py`
- Create: `ryzhuk_os/assistant/policy.py`
- Create: `ryzhuk_os/assistant/mission.py`
- Test: `tests/assistant/test_core.py`
- Test: `tests/assistant/test_policy.py`

- [ ] Implement intent, context, missing-information and confirmation states.
- [ ] Implement Autonomo sorvegliato and bounded Missione autonoma.
- [ ] Add proactive-notification priorities and silent mode.
- [ ] Persist active mission state and idempotency keys.
- [ ] Test missing data, confirmation expiry and mission recovery.

### Task 5: Implement Capability Broker and audit/rollback

**Files:**
- Create: `ryzhuk_os/capabilities/broker.py`
- Create: `ryzhuk_os/capabilities/catalog.py`
- Create: `ryzhuk_os/audit/store.py`
- Create: `ryzhuk_os/rollback/checkpoints.py`
- Test: `tests/capabilities/test_broker.py`
- Test: `tests/audit/test_rollback.py`

- [ ] Register typed tools and permission scopes.
- [ ] Execute authorized actions through a single broker boundary.
- [ ] Create checkpoints before material changes.
- [ ] Record request, policy, tool, result, error and rollback metadata.
- [ ] Test denial, dry-run, idempotency, checkpoint and restoration.

### Task 6: Integrate Governor, offices and agents

**Files:**
- Create or modify: `ryzhuk_os/governor/`
- Create or modify: `ryzhuk_os/offices/`
- Test: `tests/governor/`
- Test: `tests/offices/`

- [ ] Map missions to offices and agents with explicit scopes.
- [ ] Implement dependency graph and blocked-task handling.
- [ ] Add verifier-agent handoff and result envelopes.
- [ ] Persist office configuration and model policies.
- [ ] Test sequential, parallel, failed and resumed missions.

### Task 7: Add realtime voice runtime

**Files:**
- Create: `ryzhuk_os/voice/runtime.py`
- Create: `ryzhuk_os/voice/turns.py`
- Create: `ryzhuk_os/voice/stt.py`
- Create: `ryzhuk_os/voice/tts.py`
- Test: `tests/voice/test_turns.py`
- Test: `tests/voice/test_runtime.py`

- [ ] Implement startup health check, greeting and listening states.
- [ ] Add provider-neutral STT/TTS interfaces.
- [ ] Add endpointing, barge-in, stop, pause, resume and silent mode.
- [ ] Ensure interrupted speech cannot duplicate a tool call.
- [ ] Test microphone failure, provider delay and reconnection.

### Task 8: Build frontend control plane

**Files:**
- Modify: existing frontend dashboard routes/components.
- Create: model registry/evaluation views.
- Create: office/governor/mission views.
- Create: memory/audit/rollback views.
- Test: frontend unit and integration suites.

- [ ] Add persistent voice panel and live status.
- [ ] Add provider/model management and benchmark comparison.
- [ ] Add office, Governor, mission and permission controls.
- [ ] Add memory inspector, audit timeline and rollback actions.
- [ ] Test that every capability has a usable frontend path.

### Task 9: Evaluation, resilience and security gate

**Files:**
- Create: `tests/e2e/assistant_scenarios/`
- Create: `docs/runbooks/assistant_operations.md`
- Modify: CI configuration.

- [ ] Run end-to-end startup, voice, model switch, memory and mission scenarios.
- [ ] Run provider outage, crash-resume and rollback scenarios.
- [ ] Run secret redaction, ACL and unauthorized-tool tests.
- [ ] Run performance and cost instrumentation checks.
- [ ] Publish the acceptance report and only then promote the feature.
