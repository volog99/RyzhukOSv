# Ryzhuk OS — acceptance gate for Lead Agent dispatch

> Piano storico. Per le successive prove locali e i loro limiti consulta il [rapporto di integrazione](BACKUP-BRANCH-INTEGRATION-2026-12-07.md).

Status: pending execution. This document is a test plan, not a claim of success.

## Scope

PR #47 connects the Lead Agent to the canonical WorkOrderEngine. The dispatcher must not create a separate queue or bypass assignment validation. The integration test persists a WorkOrder in SQLite and verifies that AgentMessageBus emits a task_assignment for the selected agent.

## Required commands (repository root, Windows project environment)

1. `python -m unittest tests.test_lead_agent_orchestration`
2. `python -m pytest tests/test_work_orders.py -q`
3. `python -m scripts.quality_gate`

Record the command, date, Python version, exit status, and logs. Do not merge on an unverified or failed gate. The browser suite can take several minutes; do not silently skip it.

## Acceptance criteria

- An activated agent receives a persisted assigned WorkOrder and one task_assignment message.
- An inactive/paused/disabled agent cannot receive new work via LeadAgent.dispatch.
- Missing WorkOrderEngine, missing required title/objective, or negative budgets fail before dispatch.
- No task assignment is issued if the mission is not running.
- Existing WorkOrder dependency and state rules continue to apply.
- No live provider call, cloud GPU, paid CI or real secret is needed for these tests.

## Remaining integration risks

- The Lead Agent's orchestration-active state is not by itself proof of a valid heartbeat lease; a runtime integration must check live agent health before execution.
- The current Lead Agent stores missions in memory; restart/recovery must use durable mission/work-order state, not assume this dictionary survives a crash.
- Claude/Codex VS Code sessions are not automatically equivalent to background provider adapters. Real connector authentication and coordination require a separate smoke test and owner approval before enabling Claude.

## Next milestone

Run an isolated end-to-end mission with fake providers: create objective, assign WorkOrder, execute via governed runtime, capture evidence, evaluate result, test crash recovery, and verify no unauthorized actions. Only then run the same workflow against authorized real Codex/Claude integrations.
