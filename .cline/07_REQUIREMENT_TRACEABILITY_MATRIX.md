# Pacchetto 5 — Requirement Traceability Matrix

| Requisito | Task | Implementazione | Test | UI/voce | Evidenza | Stato |
|---|---|---|---|---|---|---|
| Shell e navigazione | U2 | `agenthub/cognitive_shell.py` (LayoutProfile, NavigationState, resolve_route) | `tests/test_cognitive_shell.py` (10) | pagina `org/cognitive` (`web/index.html`) | commit `fcc87a9` | done |
| Assistant Dock/Command Center | U3 | `agenthub/command_center.py` | `tests/test_command_center.py` (5) | vista `renderCognitive` comando Ctrl+K | commit `6daeead` | done |
| Owner Inbox/Inspector | U4 | `agenthub/owner_inbox.py` (OwnerInbox, inspect_resource) | `tests/test_owner_inbox.py` (8) | vista inbox + rotte `/api/cognitive/inbox/*` | commit `7399b60` | done |
| Modalita operative | U5 | `cognitive_shell.py` (MODES, DENSITIES, DETAILS, normalize_layout) | `tests/test_cognitive_shell.py` | vista modalità in `renderCognitive` | commit `fcc87a9` | done |
| Builder/Mission Control | U6 | riuso `web/index.html` (file/terminale/codice) + `mission.py` (P1–P3) | suite esistente | pagine `progetto/*`, `auto/missioni` | pre-esistente | done |
| Cognitive Observatory | U7 | `agenthub/observatory.py` (label_event, group_by_agent, sort_timeline) | `tests/test_observatory.py` (7) | vista `org/cognitive` | commit `3dd6c81` | done |
| Decision Record/verificatori | U8 | `agenthub/cognitive_verification.py` (require_decision, detect_anomalies) | `tests/test_cognitive_verification.py` (7) | — (backend; anomalie esposte via state) | commit `353634c` | done |
| Replay/Simulation/Emergency | U9 | `agenthub/emergency.py` (ReplayCursor, EmergencyController) | `tests/test_emergency.py` (6) | — (backend via broker) | commit `676337c` | done |
| Health/accessibilita | U10 | `agenthub/health.py` + ARIA in `index.html` | `tests/test_health.py` (6) + `tests/test_accessibility.py` (4) | viste con `aria-label` | commit `676337c`/`81718b2` | done |
| Event Envelope/Vault | D1–D2 | `contracts/event_envelope.py` + `agenthub/vault.py` | `tests/contracts/test_event_envelope.py` (6) + `tests/test_vault_lineage.py` (3) | vista `org/datacenter` (vaultSize/integrity) | commit `b847874`/`dee0f2c` | done |
| Index e query | D3 | riuso `store.py` (SQLite) + `parquet_projection.py` | `tests/test_parquet_projection.py` (1) | vista `org/datacenter` | commit `81718b2` | done |
| Collectors/redaction | D4 | `agenthub/collector.py` (via `guardrails.py`) | `tests/test_collector.py` (5) | — (backend) | commit `dee0f2c` | done |
| Experience/Artifact Store | D5 | `agenthub/artifact_store.py` + riuso `experience.py` (P4) | `tests/test_artifact_store.py` (4) | — (backend) | commit `dee0f2c` | done |
| Feedback | D6 | `agenthub/feedback.py` (FeedbackStore) | `tests/test_feedback.py` (5) | — (backend) | commit `9682535` | done |
| Qualita/poisoning | D7 | `agenthub/quality.py` | `tests/test_quality.py` (5) | — (backend) | commit `dee0f2c` | done |
| Dataset Factory | D8 | `agenthub/exporters.py` + riuso `dataset_factory.py` (P4) | `tests/test_exporters.py` (4) | — (backend) | commit `dee0f2c` | done |
| Lineage/Registry | D9 | `agenthub/lineage.py` + riuso `model_registry.py` (P4) | `tests/test_vault_lineage.py` (3) | — (backend) | commit `dee0f2c` | done |
| Revoca/retention | D10 | `agenthub/revocation.py` | `tests/test_revocation.py` (4) | — (backend) | commit `9682535` | done |
| Data & Learning Center | D11 | `agenthub/data_center.py` + rotte `/api/data/*` | `tests/test_data_center.py` (5) | vista `org/datacenter` | commit `dee0f2c` | done |
| Improvement recommender | D12 | `agenthub/improvement_recommender.py` | `tests/test_improvement_recommender.py` (6) | — (backend) | commit `9682535` | done |

