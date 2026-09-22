# AgentHub — funzionalità che cercano gli utenti esperti

Ricerca comparativa, 21 settembre 2026. Fonti: **Langfuse, LangSmith** (LLMOps),
**Open WebUI** (chat/agenti), **Dify, Langflow, n8n** (builder visivi/workflow),
**CrewAI, LangGraph** (framework multi-agente), **Claude Code** (agente di
codice), più lo stato del codice AgentHub (Fasi 0-13).

Legenda: ✅ presente · ⚠️ parziale · ❌ mancante.

---

## 1. LLMOps / Osservabilità

| Funzionalità | Stato | Note |
|---|---|---|
| Tracing di ogni chiamata (trace → span → albero) | ✅ | `spans`, scheda «tracce», export OTLP/JSON |
| Sessioni multi-turno | ✅ | thread e stanze |
| **Eval framework** (dataset, LLM-as-judge, annotazione umana, score) | ✅ | Fase 13 |
| Pairwise / preferenze come dati | ✅ | confronto affiancato → `preferenze.jsonl` |
| Prompt management con **versioning/deploy/metriche** | ✅ | `prompt_versions`, `prompt_runs` |
| **Playground** (provare prompt/modello senza creare un agente) | ✅ | `POST /api/playground` |
| **Dashboard aggregati** (costo/latenza/qualità nel tempo) | ✅ | `/api/metrics`, scheda «metrica» |
| **Alert su metriche** (soglie latenza) | ✅ | latenza + error-rate + tetto spesa |
| Export dati (JSON/CSV/blob) | ✅ | `POST /api/export` (json/csv) |

## 2. RAG / Conoscenza

| Funzionalità | Stato | Note |
|---|---|---|
| Ricerca per parola chiave + chunk | ✅ | `knowledge.py` |
| **Ricerca vettoriale** (embeddings) | ✅ | `embeddings.py` (deterministico, agganciabile) |
| **Hybrid search** (parole + vettore) + **rerank** | ✅ | `search(mode=...)`, `rerank` |
| Parser multipli / OCR | ✅ | `parsers.py`: PDF/DOCX/OCR (dipendenze opzionali) |
| Agentic retrieval / full-context mode | ✅ | `full_context()` |
| UI di **test del retrieval** | ✅ | modale «conoscenza» |

## 3. Chat / Agenti

| Funzionalità | Stato | Note |
|---|---|---|
| Multi-provider (api/terminal/browser) | ✅ | |
| Stanze con modalità (manuale/turno/auto, @nome, FINE) | ✅ | |
| Confronto affiancato | ✅ | |
| Allegati (file + immagini) | ✅ | |
| TTS (lettura ad alta voce) | ✅ | SAPI5 Windows |
| **STT** (input vocale) | ✅ | `stt.py` SAPI5 Windows |
| Memoria (appunti + archivio) | ✅ | |
| **Cartelle/tag/pin** conversazioni | ✅ | pin + tag (`conversation_labels`) |
| **Variabili dinamiche** nei prompt (`{{CURRENT_DATE}}`, `{{USER_NAME}}`) | ✅ | `templates.py` |

## 4. Estendibilità / Orchestrazione

| Funzionalità | Stato | Note |
|---|---|---|
| Connettori MCP + catalogo | ✅ | 21+ voci |
| **Interoperabilità A2A** (agent-to-agent) | ✅ | `a2a.py`, `/api/a2a/cards`, `/api/a2a/rpc` |
| Shell recintata + sandbox Docker | ✅ | |
| Desktop (schermo/mouse/tastiera) | ✅ | |
| Workflow visuali (agente/stanza/condizione/approvazione/fine) | ✅ | |
| **Trigger workflow** (webhook) + error handling | ✅ | `POST /api/workflows/<id>/trigger` con `{{INPUT}}` |
| **OpenAPI auto-discovery** dei tool | ✅ | `openapi.py` + `/api/openapi/discover` |
| **Structured output** (JSON schema) | ✅ | `structured.py` (schema + `parse_json`) |

## 5. Multi-agente (framework)

| Funzionalità | Stato | Note |
|---|---|---|
| Missioni (un capo crea il team) | ✅ | |
| Human-in-the-loop (permessi `ask`, approvazione) | ✅ | |
| Memoria a breve/lungo termine | ✅ | |
| Guardrail (gate dei permessi) | ✅ | |

## 6. Produttività / Team

| Funzionalità | Stato | Note |
|---|---|---|
| Multi-utente + RBAC (PBKDF2) | ✅ | |
| Isolamento per operatore | ✅ | |
| **API keys per utente** + scopes granulari | ✅ | `api_keys`, scope `read`/`all` |
| **SSO/OIDC/LDAP** | ✅ | OIDC (`sso.py`): Google/GitHub/Keycloak |
| Agenda (agenti su orario) | ✅ | |
| Coda compiti, avvisi, ricerca conversazioni | ✅ | |
| **Arena / A-B / ELO** | ✅ | rating Elo + classifica per agente e per modello (`arena.py`, `/api/arena`) |

---

## Roadmap (Fase 13 → 19)

- **Fase 13 — Evals** ✅ **FATTO**: dataset, LLM-as-judge, annotazione umana, voto medio.
- **Fase 14 — Tracing ad albero** ✅ **FATTO**: tabella `spans`, span per modello/strumento, scheda «tracce» con l'albero.
- **Fase 15 — Dashboard aggregati + alert su metriche** ✅ **FATTO**: `/api/metrics` (costo/latenza/qualità/errori), scheda «metrica», avviso di latenza.
- **Fase 16 — RAG vettoriale** ✅ **FATTO**: embeddings deterministici, hybrid search, rerank, full-context, test retrieval.
- **Fase 17 — Prompt versioning + playground** ✅ **FATTO**: versioni, deploy/rollback, metriche per versione, playground.
- **Fase 18 — Produttività & team** ✅ **FATTO**: pin/tag conversazioni, API keys per utente con scope, export JSON/CSV, STT.
- **Fase 19 — Estendibilità** ✅ **FATTO**: variabili dinamiche, structured output, webhook workflow, OpenAPI discovery.
- **Fase 20 — Arena & ELO** ✅ **FATTO**: rating Elo per agente e per modello (`arena.py`, tabella `ratings`), classifica `GET /api/arena?kind=agent|model` e `python -m agenthub.cli arena [--modelli]`, rating e classifica nell'interfaccia.
- **Fase 21 — Osservabilità OTel GenAI** ✅ **FATTO**: `telemetry.py` converte gli `spans` in OTLP/JSON (`gen_ai.*`), rotte `/api/otel/traces` e `/api/otel/export`, comando `otel-export`.
- **Fase 22 — SSO/OIDC** ✅ **FATTO**: `sso.py` (discovery, authorize, code exchange, verifica id_token HS256/RS256), rotte `/api/sso/*`, utente locale creato dai claim.
- **Fase 23 — RAG: parser & OCR** ✅ **FATTO**: `parsers.py` (PDF/DOCX/OCR con dipendenze opzionali), `POST /api/knowledge/import`, comando `knowledge-add`.
- **Quick win — alert error-rate** ✅ **FATTO**: manopola «Avvisa se il tasso di errori supera (%)» e `ErrorRateGuard`.
- **Fase 24 — Interoperabilità A2A** ✅ **FATTO**: `a2a.py` (AgentCard + `message/send`), rotte `/api/a2a/cards` e `/api/a2a/rpc`, comandi `a2a-cards`/`a2a-send`.
