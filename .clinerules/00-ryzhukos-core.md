# RyzhukOS execution contract

- Source of truth: docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md.
- Execution order: docs/superpowers/plans/2026-09-23-00-cline-deepseek-execution-index.md.
- Work on exactly one numbered plan and one task at a time.
- Before editing, read only the current plan, its named interfaces and files found with targeted search.
- Never scan or restate the whole repository when the plan supplies paths.
- Follow red → green → local refactor → targeted tests → commit → checkpoint.
- Preserve existing architecture; extend current Store, WorkflowStore, ToolCatalog, Governor, terminal, files, tasks and telemetry instead of creating parallel systems.
- Every owner-facing capability requires backend, persistence, permission, audit, frontend control, error states, tests and documentation.
- Do not claim completion without fresh command output.
- Maximum two correction attempts for the same failure. Then stop and report root cause, evidence and required decision.
- Never widen scope, change the approved architecture, expose secrets, edit protected branches or skip a plan gate.
- Update docs/superpowers/checkpoints/office-lab-workbench.md after each completed task with only commit, tests, decisions, risks and next task.
- End each task response with: RESULT, FILES, TESTS, COMMIT, RISKS, NEXT. Keep it concise.
