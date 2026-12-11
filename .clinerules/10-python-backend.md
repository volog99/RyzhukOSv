---
paths:
  - "agenthub/**/*.py"
  - "pyproject.toml"
---

# Python backend rules

- Python 3.10 compatibility is mandatory.
- Use focused modules, frozen dataclasses for contracts and typed public signatures.
- SQLite writes go through repositories and explicit transactions; migrations are numbered and idempotent.
- Mutating operations require owner/permission checks, audit and typed recoverable errors.
- External services use adapters and test fakes; unit tests never require live network or paid model calls.
- Side effects must be idempotent or guarded by durable operation IDs.
- Secrets are referenced by ID and redacted from prompts, logs, API responses and fixtures.
- Run the current task's targeted pytest first, then Ruff on touched files. mypy runs only in CI; read its result
  with `scripts/rossi-ci.sh <pr>`.
