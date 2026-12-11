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
- Locally run only the touched test files (at most 3) and Ruff. mypy, test folders and the full suite run only in
  CI; read the result with `scripts/rossi-ci.sh <pr>`.
- Never weaken, delete or skip an existing test to make the suite green unless the approved specification changed that behavior; explain any test migration.
- Evidence must include exact command and pass/fail result, not “tests should pass”.
