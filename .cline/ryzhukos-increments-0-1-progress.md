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

## Fase 13 - Governor (supervisore centrale)

- [x] Ciclo di miglioramento a stadi (8.1), rollback e policy di autonomia G0-G4 (8.2) (8e5a32b).
- [x] Guardie del supervisore: separazione autore/verifier, revisione indipendente da G2, tetto di budget (8e5a32b).
- [x] Pianificazione: il Director non implementa, genera un WorkOrder per l'ufficio competente (8526ada).
- [x] Mapping rischio/autonomia: G0-G1 basso, G2 medio, G3 alto, G4 critico (8526ada).
- Verifica: 11 test governor OK, 31 test contratti OK, mypy 69 file pulito, ruff pulito.

## Fase 14 - Quattro uffici specializzati

- [x] Contratto OfficeProfile: missione, ruoli, prompt, tool, input, output, criteri di accettazione ed evidenze (6ebe4c3).
- [x] Profili dalla specifica 6.1-6.5: Direzione, Sviluppo Web, Design e Grafica, Strategia Digitale, Copywriting e Contenuti (6ebe4c3).
- [x] Ogni ufficio ha lead, revisore indipendente e ruoli propri, con validazione fail-closed (6ebe4c3).
- [x] I ruoli del Governor (6.6) restano fuori dagli uffici: il Governor non e un quinto ufficio (6ebe4c3).
- [x] specialists_for: gli specialisti si istanziano solo se il piano li richiede; da rischio medio entra la revisione indipendente, che non puo essere l autore (6ebe4c3).
- [x] Il Work Order del Governor va al lead dell ufficio competente, il proponente resta Improvement Architect (e8481d1).
- Verifica: 32 test uffici+governor OK, 31 test contratti OK, mypy 70 file pulito, ruff pulito.

## Fase 15 - Collaborazione fra uffici

- [x] Contratto Handoff: due uffici diversi, evidenze dichiarate, accettazione e motivazione di rifiuto (4d2551f).
- [x] Handoff immutabile, JSON-serializzabile, round-trip nel codec con schema_version 1.0 (4d2551f).
- [x] Dipendenze: unsatisfied_dependencies, ready/blocked, waiting_dependency applicato e richiuso (5e3e823).
- [x] Task cross-office: altro ufficio, ruolo valido di quell ufficio, stessa catena e dipendenza sull origine (5e3e823).
- [x] Blocco delle consegne incomplete: senza evidenze non si propone, senza evidenze ricevute non si accetta (5e3e823).
- [x] Revisioni: nessun rilascio fuori da integration_review, senza revisione indipendente o con evidenze mancanti (5e3e823).
- [x] correlation_chain raggruppa i WorkOrder di una stessa catena (5e3e823).
- Verifica: 34 test fase 15 OK, 39 test contratti OK, mypy 72 file pulito, ruff pulito.
