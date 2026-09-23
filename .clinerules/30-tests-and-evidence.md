---
paths:
  - "tests/**"
  - ".github/workflows/**"
  - "docs/superpowers/checkpoints/**"
---

# Test and evidence rules

- Write the failing test before implementation and record why it fails.
- Test observable behavior, permissions, persistence, restart, idempotency and error recovery.
- Mock boundaries such as HTTP, models, filesystem clocks and subprocesses; do not mock the unit under test.
- During a task run only targeted tests. At each plan gate run all affected tests plus Ruff and mypy. Run the full suite only at the final gate or when shared infrastructure changes.
- Never weaken, delete or skip an existing test to make the suite green unless the approved specification changed that behavior; explain any test migration.
- Evidence must include exact command and pass/fail result, not “tests should pass”.
