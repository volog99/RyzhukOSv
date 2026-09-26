# Compute & Desktop Agency Fabric — Implementation Plan

> **Required sub-skill:** Execute task-by-task with test-driven development and verify every gate before continuing.

**Goal:** Implement safe desktop agency, adaptive performance tuning and provider-neutral local/cloud compute in Ryzhuk OS.

**Architecture:** Ports/adapters around the existing policy, approval, secrets, audit and event services. Canonical paths below must be mapped to existing equivalents during Task 0; existing components are extended, never duplicated.

**Tech Stack:** Existing repository stack; typed contracts and database already in use; ConPTY/PTY, UI Automation/accessibility, SSH/WinRM, provider SDKs behind optional adapters, OpenTelemetry-compatible events.

**Spec:** `docs/superpowers/specs/2026-09-23-compute-desktop-agency-fabric-design.md`

## Global constraints

- Work only in Ryzhuk OS. Preserve unrelated changes.
- Reuse authentication, ACL, Governor, approval, audit, secrets, event bus and design system.
- Never bypass UAC, secure desktop, MFA, CAPTCHA or OS protections.
- Every stable backend capability must have a usable frontend control.
- External spend, destructive host actions and privilege escalation require owner policy/approval.
- No completion claim without real command output and recorded evidence.

## Review focus

1. `test_secure_desktop_requires_human`: UAC/secure desktop pauses and requests the owner.
2. `test_cloud_watchdog_survives_client_disconnect`: a remote lease terminates on budget/deadline without the local client.
3. `test_mount_rejects_symlink_escape`: authorized host roots cannot be escaped through links/junctions.
4. `test_unavailable_backend_is_explicit`: Windows Home or missing hypervisor yields unavailable, never false success.
5. `test_human_input_preempts_agent`: physical mouse/keyboard input pauses automation deterministically.

## Canonical file map

- Backend domain: `ryzhuk_os/compute/domain/`, `ryzhuk_os/desktop/domain/`, `ryzhuk_os/performance/domain/`
- Application services: `ryzhuk_os/compute/services/`, `ryzhuk_os/desktop/services/`, `ryzhuk_os/performance/services/`
- Adapters: `ryzhuk_os/compute/adapters/`, `ryzhuk_os/desktop/adapters/`
- API/events: `ryzhuk_os/api/compute.py`, `ryzhuk_os/api/desktop.py`, `ryzhuk_os/events/compute.py`
- Frontend: `frontend/src/features/compute-control/`, `frontend/src/features/desktop-agency/`
- Tests: `tests/compute/`, `tests/desktop/`, `tests/performance/`, `frontend/src/features/**/__tests__/`

## Task 0 — Repository preflight and integration map

**Files:** create `docs/implementation/compute-desktop-integration-map.md`; update `05_PROGRESS_LEDGER.md` in the execution bundle.

1. Discover actual backend/frontend roots, commands and existing policy, approval, audit, secrets, terminal, Observatory and provider code.
2. Run baseline tests, lint, typecheck and build; record exact commands and outcomes.
3. Map every canonical path to an existing path or a justified new module, including database migration strategy.
4. Add an architecture test that fails if a second policy/audit/secrets service is introduced.
5. Commit: `docs: map compute and desktop integration points`.

## Task 1 — Capability, risk and approval contracts

**Files:** create `ryzhuk_os/desktop/domain/actions.*`, `ryzhuk_os/compute/domain/contracts.*`; tests `tests/desktop/test_action_policy.*`, `tests/compute/test_contracts.*`.

Define `DesktopAction`, `ComputeRequest`, `ComputeOffer`, `ComputeLease`, `RiskDecision`, `ApprovalReceipt` and state enums. Validate scope, risk, expiry, budget, idempotency and owner identity. Test forbidden transitions, expired approvals and replay. Integrate existing policy engine; expose no executor yet. Commit: `feat: add compute and desktop capability contracts`.

## Task 2 — Persistent terminal sessions

**Files:** create `ryzhuk_os/desktop/services/terminal_sessions.*`, adapters `desktop/adapters/{conpty,pty,ssh}.*`, API websocket/stream route, tests `tests/desktop/test_terminal_sessions.*`.

Implement PowerShell/CMD/Bash/WSL/SSH profiles, persistence across UI navigation, reconnect cursor, resize, cancellation, exit code, bounded/redacted transcript and process cleanup. Test reconnect and secret redaction. Commit: `feat: add persistent terminal session manager`.

## Task 3 — Screen and semantic desktop observation

**Files:** create `desktop/domain/observation.*`, `desktop/adapters/{screen,uia,accessibility,ocr}.*`; tests `tests/desktop/test_observation_scope.*`.

Return window tree, semantic controls and scoped frames with timestamps and hashes. Prefer UI Automation/accessibility; OCR is fallback. Deny hidden/protected windows and out-of-scope capture. Test minimized windows, DPI scaling, multi-monitor and protected surfaces. Commit: `feat: add scoped desktop observation`.

## Task 4 — Desktop action executor and human arbiter

**Files:** create `desktop/services/action_executor.*`, `desktop/services/human_arbiter.*`, `desktop/adapters/input.*`; tests `tests/desktop/test_action_executor.*`.

Execute click/type/hotkey/scroll/window/clipboard actions from typed targets. Add before/after evidence, timeout, retry policy, human-preemption, UAC pause, emergency stop and compensation. Run Review Focus tests 1 and 5. Commit: `feat: add supervised desktop action execution`.

## Task 5 — Hardware inventory and benchmark engine

**Files:** create `performance/services/inventory.*`, `performance/services/benchmarks.*`, OS/GPU adapters; tests `tests/performance/test_inventory.*` and `test_benchmarks.*`.

Normalize CPU, RAM, GPU/VRAM, disks, drivers, OS, thermals when available and AI runtimes. Benchmarks must be versioned, repeatable and non-destructive. Missing sensors produce unknown, not zero. Commit: `feat: add performance inventory and baselines`.

## Task 6 — Transactional performance profiles

**Files:** create `performance/domain/profiles.*`, `performance/services/profile_transaction.*`; tests `tests/performance/test_profile_rollback.*`.

Implement Quiet/Balanced/Coding/Inference/Training/Maximum as declarative changes with applicability, snapshot, apply, health window, compare and rollback. Exclude BIOS/unsafe tuning. Demonstrate automatic rollback on regression. Commit: `feat: add reversible performance governor`.

## Task 7 — Compute Broker core

**Files:** create `compute/services/broker.*`, `compute/services/lease_manager.*`, `compute/domain/provider.*`; tests `tests/compute/test_broker.*`.

Implement adapter registry, normalized discovery/quote/select/approve/provision/status/stop/suspend/terminate, lease state machine and idempotency. Selection explains cost, capability and constraints; it never silently exceeds policy. Commit: `feat: add provider-neutral compute broker`.

## Task 8 — Lightweight local backends

**Files:** create adapters `compute/adapters/{host,wsl,docker,windows_sandbox}.*`; tests `tests/compute/test_local_backends.*`.

Implement capability detection, images/templates, network/mount policy, resource limits and cleanup. Validate mount roots before launch and again inside the environment. Run Review Focus test 3. Commit: `feat: add local compute backends`.

## Task 9 — VM and Proxmox backends

**Files:** create adapters `compute/adapters/{hyperv,virtualbox,qemu,proxmox}.*`; tests with fake CLIs/APIs in `tests/compute/test_vm_backends.*`.

Support Windows/Linux templates, cloud-init/unattend, CPU/RAM/GPU eligibility, snapshots, pause/resume and termination. Detect unavailable hypervisors and conflicts. Run Review Focus test 4. Commit: `feat: add vm and proxmox adapters`.

## Task 10 — Cloud, GPU and IaC backends

**Files:** create/extend `compute/adapters/{aws,azure,gcp,gpu_generic,opentofu}.*`; tests `tests/compute/test_remote_backends.*`.

Reuse Package 4 GPU adapters. Add normalized live quote, region, quotas, storage, egress estimate, tagging and destruction verification. Terraform/OpenTofu plans require review before apply; state and secrets remain protected. Commit: `feat: add cloud compute adapters`.

## Task 11 — Ryzhuk Agent Daemon and bootstrap

**Files:** create `agent_daemon/`, `compute/services/bootstrap.*`; tests `tests/compute/test_daemon_protocol.*`.

Implement mutual authentication, version negotiation, heartbeat, inventory, task execution, redacted logs, checksummed transfer, checkpoint and self-stop. Bootstrap through SSH/WinRM with temporary credentials. Reject version/protocol mismatch safely. Commit: `feat: add remote agent daemon`.

## Task 12 — Multi-agent isolation and scheduling

**Files:** create `compute/services/scheduler.*`, `compute/services/workspace_isolation.*`; tests `tests/compute/test_isolation.*`.

Bind mission/agent to workspace, identity, resources, locks and lease. Prevent simultaneous conflicting writes; support worktree/container isolation and fair queuing. Commit: `feat: isolate compute work per agent`.

## Task 13 — Budgets, watchdogs and resource residue

**Files:** create `compute/services/{cost_tracker,watchdog,residue_scanner}.*`; tests `tests/compute/test_watchdog.*`.

Track estimated/actual hourly and total cost, deadline, idle time and provider billing state. Deploy remote watchdog independent of the client. Distinguish stop from termination and retain `termination_unconfirmed` alarms. Run Review Focus test 2. Commit: `feat: enforce compute budgets and cleanup`.

## Task 14 — APIs, events and capability catalog

**Files:** update API routes, event schemas and capability registry; contract tests `tests/api/test_compute_desktop_api.*`.

Expose session, action, inventory, benchmark, environment, quote, lease, daemon, cost and recovery operations with RBAC and pagination. Publish versioned events and audit links. Generate/update API documentation. Commit: `feat: expose compute and desktop control APIs`.

## Task 15 — Compute & Desktop Control Center

**Files:** create `frontend/src/features/compute-control/` and `desktop-agency/`; component/E2E tests.

Build dockable persistent terminal, live desktop, control-owner indicator, action queue, approvals, kill switch, performance profiles, benchmark comparison, environment wizard, offer comparison, active leases, live cost, daemon health, snapshots and recovery. Include keyboard navigation and reduced-motion mode. Commit: `feat: add compute and desktop control center`.

## Task 16 — Recovery, export and operator runbook

**Files:** create recovery service/tests and `docs/runbooks/compute-desktop-recovery.md`.

Test crash during action, local disconnect, daemon loss, partial provisioning, failed rollback and termination uncertainty. Export manifests without secrets; restore state projections idempotently. Commit: `docs: add compute recovery and operations`.

## Task 17 — End-to-end certification

**Files:** update acceptance, traceability and ledger files; add `tests/e2e/test_compute_desktop_journey.*`.

Run a local environment journey and one mock/authorized remote journey: request → quote → approval → provision → daemon → terminal/desktop task → checkpoint → terminate → billing confirmation. Run all Review Focus tests, backend suite, frontend suite, lint, typecheck, build and migrations. Record evidence for every requirement; unresolved blockers prevent certification. Commit: `test: certify compute and desktop agency fabric`.
