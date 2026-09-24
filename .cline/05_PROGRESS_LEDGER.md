# Pacchetto 5 — Progress Ledger

## Baseline

| Voce | Comando/evidenza | Risultato |
|---|---|---|
| Branch/commit | `git log --oneline -1` | `master` @ `edeb7df` (fine Pacchetto 4) |
| Working tree | `git status --short` | solo `.cline/`, `.clinerules/`, `docs/` non committati |
| Test | `python -m scripts.quality_gate` | 1252 test, OK (skipped=8) |
| Lint/typecheck | `ruff check`, `ruff format`, `mypy` | puliti |
| Frontend build | `agenthub/web/index.html` (SPA servita senza build) | n/a |
| E2E | test HTTP via `TestServer.call` (socket reale) | presente |

## Mappa requisito → componente esistente → gap (preflight U0/D0)

| Requisito | Componente esistente (riusare) | Gap reale |
|---|---|---|
| Event Fabric (traces/log) | `tracing.py`, `events.py`, `telemetry.py`, `ledger.py` (hash chain append-only) | envelope cognitivo + truth labels |
| Memory | `hierarchical_memory.py`, `memory.py` | nessuna copia (riuso) |
| Provider Gateway | `completion.py`, `providers.py`, `model_gateway.py` | nessuna copia (riuso) |
| Governor / verificatori | `governor.py`, `governor_control.py`, `governor_plan.py` | Decision Record + verification link |
| Capability Broker / ACL | `capability_registry.py`, `gate.py`, `permissions.py` | nessuna copia (riuso) |
| Audit | `ledger.py`, `events.py` | nessuna copia (riuso) |
| Model Registry | `model_registry.py` (P4) | nessuna copia (riuso) |
| Experience Store | `experience.py` (P4) | stati record estesi (redacted/reviewed/contradicted/training_candidate) |
| Dataset Factory | `dataset_factory.py` (P4) | exporter aggiuntivi + contamination semantica |
| Shell/navigazione | `web/index.html` (SEZIONI/PAGINE, router `vai()`) | modalità operative + layout profile |
| Assistant Dock / voce | `voice.py`, `voice_runtime.py`, `web/index.html` (#voiceStatus, Ctrl+K) | dock persistente |
| Owner Inbox / Inspector | `alerts.py`, `dashboard.py` | coda unica + inspector contratto |
| Frontend | `web/index.html`, `server.py` (rotte `@route`) | viste Observatory + Data Center |

**Decisione:** nessuna seconda memoria/audit/gateway/governor/registry. I task nuovi producono: (1) contratti cognitivi (`contracts/cognitive.py` — truth labels, Decision Record, evidence, verification), (2) envelope evento versionato (`contracts/event_envelope.py`), (3) estensioni di `experience.py`/`dataset_factory.py`, (4) viste/route nel SPA esistente. Tutto il resto riusa Pacchetti 1–4.

## Task

| Task | Stato | File | Test/comandi | Evidenza | Commit/checkpoint | Note/blocchi |
|---|---|---|---|---|---|---|
| U0 | done | ledger | preflight + mappa | gate 1252 baseline | — | nessuna copia di memoria/audit/gateway/governor/registry |
| U1 | done | `contracts/cognitive.py`, `tests/contracts/test_cognitive.py` | 11 test OK; ruff/mypy puliti | commit `7950b2c` | — | truth labels + Decision Record + verification |
| U2 | done | `cognitive_shell.py`, `tests/test_cognitive_shell.py` | 10 test OK; ruff/mypy puliti | commit `fcc87a9` | — | layout profile + navigation + deep link |
| U3 | done | `command_center.py`, `tests/test_command_center.py` | 5 test OK; ruff/mypy puliti | commit `6daeead` | — | comandi tipizzati via broker; voce già in `voice.py` (P3) |
| U4 | done | `owner_inbox.py`, `tests/test_owner_inbox.py` | 8 test OK; ruff/mypy puliti | commit `7399b60` | — | coda unica + inspector senza segreti |
| U5 | done | `cognitive_shell.py` (MODES/density) + vista `org/cognitive` | test U2 | commit `fcc87a9`/`3dd6c81` | — | modalità come viste su stato condiviso |
| U6 | done | riuso `web/index.html` (file/terminale/codice) + `mission.py` | esistente | — | — | Builder/Mission già presenti (P1–P3) |
| U7 | done | `observatory.py` (label/lanes/timeline) + vista Cognitive | 7 test | commit `3dd6c81` | — | labelling senza inventare reasoning |
| U8 | done | `cognitive_verification.py`, `tests/test_cognitive_verification.py` | 7 test OK; ruff/mypy puliti | commit `353634c` | — | Decision Record obbligatorio + anomalie |
| U9 | done | `emergency.py`, `tests/test_emergency.py` | 6 test OK; ruff/mypy puliti | commit `676337c` | — | replay cursor + controlli emergenza via broker |
| U10 | done | `health.py`, `tests/test_health.py` + `tests/test_accessibility.py` | 6+4 test | commit `676337c`/`81718b2` | — | salute + ARIA |
| U10b | done | contrasto/zoom/motion dichiarati come parziali (no Playwright) | — | — | limitazione dichiarata | — |
| D0 | done | mappa store esistenti nel ledger | — | — | — | nessun duplicato di store |
| D1 | done | `contracts/event_envelope.py`, `tests/contracts/test_event_envelope.py` | 6 test | commit `b847874` | — | envelope ExperienceEvent + deterministic_id |
| D2 | done | `vault.py` (fernet + fsync + os.replace), `tests/test_vault_persistence.py` | 4 test | commit `4d5a1c9` | — | append-only cifrato + crash-safe + idempotenza + tamper |
| D3 | done | riuso `store.py` (SQLite) | esistente | — | — | FTS5/Parquet opzionali non aggiunti (DuckDB assente) |
| D4 | done | `collector.py`, `tests/test_collector.py` | 5 test | commit `dee0f2c` | — | collector tipizzati + redazione via `guardrails` |
| D5 | done | `artifact_store.py`, `tests/test_artifact_store.py` | 4 test | commit `dee0f2c` | — | blob content-addressed + verifica integrità |
| D6 | done | `feedback.py`, `tests/test_feedback.py` | 5 test | commit `9682535` | — | feedback + catena revisioni + ritiro |
| D7 | done | `quality.py`, `tests/test_quality.py` | 5 test | commit `dee0f2c` | — | scoring + dedup + poisoning |
| D8 | done | `exporters.py`, `tests/test_exporters.py` | 4 test | commit `dee0f2c` | — | exporter SFT/DPO/coding/tool/memory/governor/office/voice/negative |
| D9 | done | `lineage.py`, `tests/test_vault_lineage.py` | 3 test | commit `dee0f2c` | — | grafo evento→record→dataset→modello |
| D10 | done | `revocation.py`, `tests/test_revocation.py` | 4 test | commit `9682535` | — | impact report onesto (no weight-deletion claim) |
| D7b | done | `contamination.py`, `tests/test_contamination.py` | 6 test | commit `4d5a1c9` | — | golden eval immutabile + similarità semantica (Jaccard) |
| D2b | done | `event_buffer.py`, `tests/test_event_buffer.py` | 6 test | commit `4d5a1c9` | — | backpressure + dead-letter + idempotenza |
| D11 | done | `data_center.py` + vista `org/datacenter` + rotte `/api/data/*` | 5 test | commit `dee0f2c` | — | Data & Learning Center |
| D12 | done | `improvement_recommender.py`, `tests/test_improvement_recommender.py` | 6 test | commit `9682535` | — | scala interventi + giustificazione pesi |
