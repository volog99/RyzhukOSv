# RyzhukOS Incrementi 0-1 - Registro avanzamento

Branch: `codex/ryzhukos-increments-0-1`
Specifica: `docs/superpowers/specs/2026-09-22-ryzhukos-premium-agent-platform-design.md`
Piano: `docs/superpowers/plans/2026-09-22-ryzhukos-increments-0-1-foundation.md`

## Stato task

- [x] Task 1 - Quality gate (commit 34a72ab) - 3 test OK, ruff pulito.
- [x] Task 2 - Store lifecycle (commit f6e9859) - 3 test OK, suite 651 OK.
- [x] Task 3 - CI e baseline (commit 9cb619c) - 4 test OK, benchmark failures 0.
- [x] Task 4 - Contratti comuni/codec (commit a6d6dd8) - 4 test OK, mypy pulito.
- [ ] Task 5 - WorkOrder/Budget
- [ ] Task 6 - Artifact/Evidence
- [ ] Task 7 - CapabilityLease/PolicyDecision
- [ ] Task 8 - ModelDescriptor/EventEnvelope
- [ ] Task 9 - ContractRepository SQLite
- [ ] Task 10 - Adapter missione->WorkOrder

## Problemi residui

- 20 errori mypy pre-esistenti (sso.py, cli.py, router.py): da risolvere prima del gate finale.
- Config ruff: mantenuta ruff.toml esistente (E/F/W/I); il piano proponeva B/UP/SIM (94 violazioni) - rinviato.