# Cline/Clean + DeepSeek V4 Pro — Start Here

> Istruzioni della campagna di settembre. Per riprendere oggi parti dallo [stato dello sviluppo](../STATO-SVILUPPO.md). I vecchi piani possono citare il nome precedente del pacchetto, `agenthub`.

This repository contains an approved specification and an ordered set of implementation plans, including mandatory corrective plans 00A, 03A and 11A. Use one Cline task per bounded Task; never execute an entire broad plan in one conversation. Do not ask DeepSeek to implement all plans in one conversation.

## Recommended Cline settings

- Enable Checkpoints.
- Start in Plan mode for baseline verification; switch to Act only after the plan matches the repository.
- Auto-approve only read/search operations.
- Keep file edits, commands, network, package installation and MCP actions subject to approval.
- Keep the four workspace rules in .clinerules enabled.
- Use Auto-Compact when available; start a new task at each numbered plan.
- Do not attach the full repository or paste every plan into chat.

## First task prompt

Paste exactly this into a new Cline task with DeepSeek V4 Pro:

```text
Execute only Task 1 of Plan 00A for RyzhukOS.

Read, in this order:
1. docs/superpowers/plans/2026-09-23-00-cline-deepseek-execution-index.md
2. docs/superpowers/plans/2026-09-23-00a-foundation-integrity.md
3. only the specification sections referenced by that task
4. .clinerules/00-ryzhukos-core.md

Then inspect only the files named by the first unfinished task, using targeted search before opening large files.

Before editing:
- report current branch and dirty files;
- run the targeted baseline command required by that task;
- compare the real interfaces with the plan;
- stop and report any contradiction instead of guessing.

During execution:
- perform one task at a time using red → green → refactor;
- do not start the next numbered plan;
- do not add unrelated features or dependencies;
- keep backend, frontend, tests and docs synchronized where the task requires them;
- update docs/superpowers/checkpoints/office-lab-workbench.md after each task;
- create the exact small commit requested by the plan.

After the selected Task:
- run its quality gate;
- report only RESULT, FILES, TESTS, COMMITS, RISKS and NEXT;
- stop and wait for my review.
```

## Following plans

For each new Cline task, name exactly one unfinished Task from the current plan and include only its compact context pack. Required order:

1. 00A-foundation-integrity
2. 01-foundation-persistence
3. 02-workbench-workspace-terminal
4. 03-offices-model-discovery
5. 03A-ai-office-architect
6. 04-forms-frontdesk-quote
7. 05-github-plugins
8. 06-workbench-studios
9. 07-execution-test-observability
10. 08-prompt-engineering-studio
11. 09-capability-skill-hub
12. 10-ai-architecture-studio
13. 11-creative-style-studio
14. 11A-control-plane-completion
15. 12-ui-control-acceptance
16. 13-01-evolution-domain-persistence
17. 13-02-population-experiment-engine
18. 13-03-evaluation-promotion-learning
19. 13-04-ui-integration-acceptance

## Correction prompt

Use only after a failed task:

```text
Diagnose the failed task before editing. Reproduce the failure with the smallest targeted command, identify the root cause, and compare it with the approved interface in the current plan. Apply one minimal correction, rerun the targeted test, and report evidence. If the same failure remains after the second correction attempt, stop without broad refactoring and report the blocker.
```

## Review prompt

Use after each plan:

```text
Review the completed plan against its specification and commits. Check requirement coverage, interface consistency, frontend parity where applicable, permissions, persistence, restart behavior, error recovery, test evidence and unrelated changes. Do not modify code. Return PASS or FAIL with exact file and reason for every finding.
```

## Final completion rule

The Office Lab/Workbench baseline is complete only after Plan 12 passes. Evolutionary Intelligence is complete only after Plans 13-01…13-04 pass the full pytest, Ruff check, Ruff format check, mypy and UI capability parity gate. A verbal statement from the model is not completion evidence.
