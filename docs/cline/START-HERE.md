# Cline/Clean + DeepSeek V4 Pro — Start Here

This repository contains an approved specification and twelve ordered implementation plans. Use one Cline task per numbered plan. Do not ask DeepSeek to implement all plans in one conversation.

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
Execute only Plan 01 for RyzhukOS.

Read, in this order:
1. docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md
2. docs/superpowers/plans/2026-09-23-00-cline-deepseek-execution-index.md
3. docs/superpowers/plans/2026-09-23-01-foundation-persistence.md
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

After Plan 01:
- run its quality gate;
- report only RESULT, FILES, TESTS, COMMITS, RISKS and NEXT;
- stop and wait for my review.
```

## Following plans

For each new Cline task, replace both occurrences of Plan 01 and the plan path with the next number. Always keep one numbered plan per task:

1. 01-foundation-persistence
2. 02-workbench-workspace-terminal
3. 03-offices-model-discovery
4. 04-forms-frontdesk-quote
5. 05-github-plugins
6. 06-workbench-studios
7. 07-execution-test-observability
8. 08-prompt-engineering-studio
9. 09-capability-skill-hub
10. 10-ai-architecture-studio
11. 11-creative-style-studio
12. 12-ui-control-acceptance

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

RyzhukOS is complete only after Plan 12 passes the full pytest, Ruff check, Ruff format check, mypy and UI capability parity gate. A verbal statement from the model is not completion evidence.
