# Ryzhuk OS Assistant — Progress Ledger

Questo file è lo stato canonico dell'esecuzione. Aggiornarlo alla fine di ogni task e prima di interrompere una sessione.

## Baseline

- Data: 2026-09-23
- Branch: `master`
- Commit iniziale: `962c028` (fine Pacchetto 2)
- Stack rilevato: Python 3.14.7 (`.venv`); package **`agenthub/`** (NON `ryzhuk_os/`); runner `unittest` (pytest installato ma non canonico); ruff, mypy.
- Comandi test ufficiali: `python -m scripts.quality_gate`, `python -m scripts.benchmark_baseline --iterations 25`.
- Test iniziali: 1129 test, 0 falliti / 0 errori / 8 skipped (gate verde).
- Modifiche preesistenti preservate: `docs/specs/`, `docs/superpowers/plans/`, `docs/ai-execution/`, `docs/contracts/`, `schemas/` (nuovi, non committati); regole `.clinerules/00-08` e `.cline/`.

## Mappa dei componenti reali

| Requisito | Componente esistente | File canonici | Decisione |
|---|---|---|---|
| Model Gateway | Model Gateway + routing + catalog + provider | `agenthub/model_gateway.py`, `model_routing.py`, `providers.py`, `catalog.py`, `router.py` | riusare, non creare `ryzhuk_os/models/` |
| Memoria locale | memoria per-agente + gerarchica + conoscenza | `agenthub/memory.py`, `hierarchical_memory.py`, `knowledge.py`, `knowledge_graph.py` | riusare, non creare `ryzhuk_os/memory/` |
| Assistant Core | loop agente, identità, contesto, autonomia | `agenthub/hub.py`, `mission.py`, `governor.py` | riusare + colmare gap conferme/stati |
| Capability Broker | registry, catalogo tool, permessi, sandbox | `agenthub/capability_registry.py`, `tool_catalog.py`, `tools.py`, `permissions.py`, `gate.py`, `sandbox.py`, `security_controls.py` | riusare, non creare `ryzhuk_os/capabilities/` |
| Governor/Uffici | Governor + uffici + collaborazione | `agenthub/governor.py`, `governor_control.py`, `governor_plan.py`, `offices.py`, `collaboration.py` | riusare |
| Voice Runtime | STT/TTS locali (SAPI5) | `agenthub/stt.py`, `tts.py` | riusare + colmare gap VAD/endpointing/barge-in |
| Frontend | dashboard SPA + server | `agenthub/web/index.html`, `server.py` | riusare (ha già mic/parla) |
| Audit/Rollback | ledger firmato, provenance, durable, editor con undo | `agenthub/ledger.py`, `provenance.py`, `durable.py`, `selfedit.py`, `dogfooding.py` | riusare |

**Decisione fondamentale (non bloccante, documentata):** il piano propone un package parallelo `ryzhuk_os/` che duplicherebbe `agenthub/`. Per mandato esplicito («adatta i percorsi senza creare duplicati») NON creo `ryzhuk_os/`: adatto ogni task al componente `agenthub/` esistente e implemento solo i gap reali. I percorsi del piano (`ryzhuk_os/...`) vanno letti come `agenthub/...`; `schemas/*.json` restano in `schemas/` come artefatti di contratto, ma la validazione vive in `agenthub/structured.py` e nei contratti.

## Stato task

| Task | Stato | Commit/checkpoint | Test | Note/blocchi |
|---|---|---|---|---|
| 1 — Contratti | Completato | 6f1857f | 8 test nuovi; gate 1137 | JSON Schema + doc mappati su `WorkOrder`/`ToolManifestRecord` |
| 2 — Model Gateway | Completato (verificato, già presente) | — | gate 1137 | `model_gateway.py`+`model_routing.py`+`providers.py`+`pricing.py` (DeepSeek/OpenRouter, health, fallback_chain, route) |
| 3 — Memoria | Completato (verificato, già presente) | — | gate 1137 | `memory.py`+`hierarchical_memory.py` (7 livelli, ACL, versioni, retention, FTS5/semantico), route `/api/memory/*` |
| 4 — Assistant Core | Completato (verificato, già presente) | — | gate 1145 | identità/contesto in `hub.py` (`compose_identity`), conferme in `permissions.py`/`gate.py` (on/chiede/off), autonomia in `governor_control.py` (`GovernorMode`), missioni delimitate in `mission.py` (`Limits`) |
| 5 — Capability Broker | Completato (verificato, già presente) | — | gate 1137 | `capability_registry.py`+`tool_catalog.py`+`permissions.py`+`gate.py`+`sandbox.py`+`security_controls.py` |
| 6 — Governor/Uffici | Completato (verificato, già presente) | — | gate 1137 | `governor.py`+`governor_control.py`+`governor_plan.py`+`offices.py`+`collaboration.py` |
| 7 — Voce | Completato | 71ddaa3 | 8 test nuovi; gate 1145 | `voice.py` (VoiceSession: stati idle/listening/thinking/speaking/paused/silent, barge-in, stop, pause/resume, dedup senza duplicare tool call) su `stt.py`/`tts.py` esistenti |
| 8 — Frontend | Completato (verificato, già presente) | — | gate 1145 | voce (`micBtn`+parla+`POST /api/stt`+`stt/tts.available()`), modelli (`modelsPanel`), uffici (`ufficiPanel`), governor, missioni, memoria (`/api/memory/*`), audit (`registro`), rollback (`dogfooding`) |
| 9 — Gate finale | Completato | cd5f525, 1dcb702 | gate 1157 | runbook + accettazione + ledger; saluto configurabile + runtime vocale continuo |

## Registro decisioni

| Data | Decisione | Motivazione | Impatto |
|---|---|---|---|

## Problemi aperti

| Priorità | Problema | Evidenza | Prossima azione | Proprietario |
|---|---|---|---|---|

## Ultimo punto sicuro di ripresa

- Ultimo task completato:
- Task corrente:
- Ultimo comando riuscito:
- Primo passo successivo:
- File modificati non ancora verificati:
