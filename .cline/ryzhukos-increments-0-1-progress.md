# RyzhukOS Incrementi 0-1 - Registro avanzamento

Branch: `codex/ryzhukos-increments-0-1`
Specifica: `docs/superpowers/specs/2026-09-22-ryzhukos-premium-agent-platform-design.md`
Piano: `docs/superpowers/plans/2026-09-22-ryzhukos-increments-0-1-foundation.md`

## Stato task (tutti completati)

- [x] Task 1 - Quality gate (34a72ab) - 3 test OK.
- [x] Task 2 - Store lifecycle (f6e9859) - 3 test OK.
- [x] Task 3 - CI e baseline (9cb619c) - 4 test OK.
- [x] Task 4 - Contratti comuni/codec (a6d6dd8) - 4 test OK.
- [x] Task 5 - WorkOrder/Budget (44adc7d) - 3 test OK.
- [x] Task 6 - Artifact/Evidence (23edd48) - 2 test OK.
- [x] Task 7 - CapabilityLease/PolicyDecision (0482571) - 2 test OK.
- [x] Task 8 - ModelDescriptor/EventEnvelope (30e7f9d) - 3 test OK.
- [x] Task 9 - ContractRepository SQLite (5091065) - 3 test OK.
- [x] Task 10 - Adapter missione->WorkOrder (3988b56) - 4 test OK.

## Pulizia gate (post-task)

- [x] Riformattazione legacy `ruff format` (1f07ac1) - 55 file.
- [x] Fix errori mypy pre-esistenti (5f8e9d8) - 6 file, 36 errori risolti.

## Verifica finale

- Quality gate: EXIT 0 (ruff, format, mypy, unittest verdi).
- Suite completa: 676 test OK (8 skipped).
- Benchmark: failures 0, soglie rispettate.
- Versione: 1.15.0.

## Note residue

- Config ruff: E/F/W/I; il piano proponeva B/UP/SIM (94 violazioni) - rinviato.
- ResourceWarning su socket/tempfile in test_agenthub.py: solo in shutdown, non falliscono il gate.

## Fase 11 - Store dei contratti e integrazione runtime

- [x] Contratti ImprovementProposal, ResearchCandidate, ExperimentRecord (fb0d650).
- [x] Emissione eventi EventEnvelope al salvataggio (1ae54e3).
- [x] Route HTTP GET /api/contracts/<tipo> e /api/contracts/<tipo>/<id> (1ae54e3).
- Verifica: 682 test OK, quality gate EXIT 0.

## Fase 12 - Mission intake e WorkOrder

- [x] Modulo intake_from_request: richiesta -> requisiti strutturati + brief + WorkOrder validato (08b7c6a).
- [x] Route HTTP POST /api/intake (2fe2bb1).
- Verifica: 31 test contratti OK, mypy 71 file pulito, ruff pulito.
