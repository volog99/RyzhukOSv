# Architettura di Ryzhuk OS

Mappa breve per orientarsi: cosa c'è, dove sta, quali moduli sono autorevoli. Lo stato di ciò che funziona davvero è
in `docs/STATO-SVILUPPO.md`; i confini di sicurezza in `docs/architecture/`.

## Avvio
- `Avvia.cmd` → `python -m ryzhuk_os.server`: server HTTP locale sulla porta 8801, plancia in `ryzhuk_os/web/index.html`
  (librerie in `ryzhuk_os/web/vendor/`).
- `ryzhuk_os/cli.py`: comandi da terminale. `ryzhuk_os/mcp_server.py`: server MCP. `ryzhuk_os/ws.py`: WebSocket.
- Dati in `data/` (database, credenziali sigillate, conversazioni): mai nel repository.

## Moduli autorevoli (si estendono, non si aggirano)
| Area | Moduli |
|---|---|
| Permessi e approvazioni | `permissions.py`, `gate.py`, `human_arbiter.py` |
| Registro delle azioni | `ledger.py`, `provenance.py`, `lineage.py` |
| Segreti | `vault.py`, `vault_key.py`, `secret_broker.py`, sigillatura in `store.py`, `local_vault/` |
| Archivio e flussi | `store.py` (`Store`; progetti noti in `project_store.py`, rotte in `project_archive_api.py`), `workflows.py` (`WorkflowStore`), `tool_catalog.py` (`ToolCatalog`), `governor.py` (`Governor`) |
| Contratti tra moduli | `contracts/` (anche `bridge.py`, ponti verso programmi esterni), `schemas/`, registro verificato da `scripts/verify_contract_registry.py` |
| Weave: transazioni e claim | `weave_ibct.py` (transazioni IBCT con approvazione, rebase e recovery), `weave_rules.py` (classificazione e protezioni di §12), `weave_feed.py` (diario append-only e feed causale), `weave_assign.py` (assegnazione manuale, automatica, mista), `weave_claims.py` (claim semantici con scadenza), `weave_live.py` con `weave_live_fs.py`, `weave_live_leases.py`, `weave_live_rules.py` e `weave_live_verify.py` (Live Workspace: testa unica con CAS e outbox, lease con fencing, vista isolata, esecutore dei controlli; permesso `weave_scrittura`; non collegato a rotte, S10b), sopra `weave_gateway.py` (scrittura con `expected_sha256`) |
| Weave: fusione semantica | `weave_fusion.py` (`fuse`, livelli 1–2: candidato, ticket, serie o rifiuto) con `weave_fusion_symbols.py` (simboli: `ast` per Python, Tree-sitter solo da cache per JS/TS); non collegata a rotte (S10b) |
| Motore del progetto | `motore/` (`protocollo.py`: `MotorePlugin` e porte; `registro.py`: `Registro`, `PREDEFINITI` vuoto; `controllo.py`: scansione AST, non è una sandbox; `dati.py`; `ripresa.py`: `recover(store, motore)` dopo il riavvio, porte governate in `durable_execution.GovernedRecovery`), `contracts/motore.py`, `schemas/motore/` (fasi, soglie, principi); flag `motore_progetto` spento |
| Migrazioni e ritorni del flusso | `migrazioni.py` (numerate, su `PRAGMA user_version`; database più nuovo del codice in sola lettura); `pulizie.py` (pulizie una tantum dei dati fuori dalla catena, marcatore nella tabella `pulizie`, un guasto non ferma l'avvio); `durable.py`: ritorni da `waiting_input`, `WorkflowEngine.riavvolgi` ed `esito_missione` |
| Ambienti e sessioni | `contracts/environment.py`, `contracts/agent_session.py`, `contracts/manager_decision.py` (aiuti in `contracts/campi.py`); in `permissions.py` capacità «Ambienti e sessioni», `Actor`, `authorize`, `ProposalRequired`, `manager_agent`; servizi ancora da fare |
| Shell | `shells.py` (`catalog`, `resolve`); rotta `GET /api/shell` in `server.py` (capacità `sessioni_lettura`) |
| Filtro d'uscita | `egress.py`: `outbound(text, dest)` (punto unico per ogni testo che esce dal processo), `configure` (chiamato da `server.py` all'avvio con radici e `Store`), `refresh` (richiamato da `Store` quando cambiano segreti o impostazioni), `secrets`, `is_sensitive_name` (condiviso con `hub.py`), `redazione_pii` (impostazione). Usa `guardrails.redact_credentials` (sempre) e `guardrails.redact_personal` (solo con `redazione_pii`). Test: `tests/test_egress_choke.py` con `tests/uscite_approvate.json` |
| Plancia della squadra | `squad_panel.py` (token del pannello, pause per agente, viste in lettura; niente HTTP, le rotte `/api/squads/*` stanno in `server.py`) |
| Eventi della squadra | `schemas/contracts/squad-event.schema.json` (`rz.event.squad_event`, 9 `kind`); `SquadEventGate` in `event_buffer.py` (schema, un invio per `event_id`, nessuna chiave del vault, dead-letter senza payload), chiamato da `publish` in `server.py`; `Store.credential_secrets()` |
| Bacheca e canali | `contracts/channel.py` (Channel, BoardPost, `visible_to`); un solo filtro in `context_builder.board_block` |
| Guardia di rete nei test | `tests/guardia_rete.py` + `conftest.py`: connessioni non locali vietate |
| Ponti verso programmi esterni | `bridge_process.py` (esecuzione senza shell, ambiente ridotto, uscita limitata), `weave_bridge.py` (Weave v0.7.1); finti in `tests/fakes/` |

## Gruppi di moduli (`ryzhuk_os/`, circa 250 file)
| Gruppo | Esempi |
|---|---|
| Agenti e coordinamento | `lead_agent.py` (un solo `LeadAgent`; la chat di stanza propone un piano approvato dalla rotta del capo), `agent_orchestrator.py`, `agent_daemon.py`, `agent_inbox.py`, `agent_message_bus.py`, `mission.py` |
| Esecuzione e ripresa | `durable.py`, `durable_execution.py`, `long_running_runtime.py`, `recovery_controller.py`, `scheduler.py`, `work_orders.py` |
| Modelli e instradamento | `providers.py`, `model_gateway.py`, `model_routing.py`, `router.py`, `cost_governor.py`, `model_lab/`, `compute/` |
| Memoria e conoscenza | `memory.py`, `memory_fabric.py`, `hierarchical_memory.py`, `knowledge*.py`, `code_index.py`, `repo_index.py` |
| Strumenti e workspace | `tools.py`, `terminal.py`, `terminal_sessions.py`, `files.py`, `fs_browser.py`, `native_edit.py`, `worktree.py`, `sandbox.py` |
| Skill, connettori, plugin | `skills.py`, `connectors.py`, `connector_runtime.py`, `marketplace_*.py` |
| Simulazione e valutazione | `simulation_world.py`, `agent_world_simulation.py`, `mirofish_*.py`, `evaluate.py`, `arena.py`, `eval_sets/` |
| Osservabilità e qualità | `telemetry.py`, `observability_fabric.py`, `health.py`, `alerts.py`, `quality_gate.py`, `release_gate.py` |
| Remoto e browser | `remote_hosts/`, `remote_executor.py`, `browser_agency/`, `perception_fabric/` |

## Test e controlli
- `tests/` (circa 240 file): unittest e pytest; suite del browser in `scripts/run_browser_suite.py`.
- `scripts/quality_gate.py`: ruff (check e format), mypy, registro dei contratti, unittest, suite del browser,
  pytest. Lo esegue la CI (`.github/workflows/tests.yml`, workflow `quality`, Python 3.10–3.13).

## Metodo di lavoro (file del flusso)
- Regole: `AGENTS.md`, `CLAUDE.md`, `.clinerules/`; processo e regia in `docs/ottimizzazione/`.
- Script del flusso in `scripts/`: `commit.sh`, `pr-stato.sh`, `attendi-ci.sh`, `rossi-ci.sh`, `unisci-tappa.sh`
  (con `controlli_pr.py`), `stato-lavori.sh`, `avvia-regia.sh`, `controlla_errori.py`, `riunisci_errori.py`.
- Hook: `.githooks/pre-push` (git) e `.claude/hooks/` (solo Claude Code). Agenti della regia in `.claude/agents/`.
