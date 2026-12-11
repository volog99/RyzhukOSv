# Registro contratti — Ryzhuk OS

Registro autorevole dei contratti di Ryzhuk OS. Stato al 2026-09-27.
Ricavato **solo leggendo il codice** (nessun valore inventato), incarico T-004.

Fonti e verifica:

- **Data/Event Contract**: le entry effettive di `register_contract` in
  `ryzhuk_os/contracts/**`, lette dal registro runtime
  `ryzhuk_os.contracts.codec._REGISTRY` con l'interprete del progetto (`.venv`,
  Python 3.14.7): **49 entry, tutte a `1.0`** (28/09: T-018c2 `+1` in
  `ryzhuk_os/contracts/failure_memory.py`, RFC-009 §3.7 (`failure-entry`); T-030 `+1` in
  `ryzhuk_os/contracts/division_bundle.py`, RFC-010 §4.1; 27/09: T-006 `+3` in
  `ryzhuk_os/contracts/costs.py`; T-009 `+2` in `contracts/code_memory.py`; T-007 `+2`
  in `contracts/schedule.py`; T-008 `+3` in `contracts/behavior.py`).
- **API Contract**: le rotte HTTP realmente montate da `ryzhuk_os/server.py`,
  estratte dal decoratore `@route("<METODO>", "<pattern>")`: **323 decoratori,
  281 path distinti** al 2026-09-30 dopo T-044a (conteggio riallineato in T-045a).
  Storico: 296/256 al 2026-09-28 dopo T-041a (pannello «Modelli locali»:
  `/api/local-model-profiles*`, `/api/ollama-server-settings*`, riservate al
  proprietario), T-041b (profili dei modelli locali esposti all'Assistant
  tramite l'Adapter: `/api/assistant-adapter/v1/local-models/profiles*`),
  T-018c1 (`/api/evaluations/promote`, `/api/observability/events`) e T-018c2
  (`/api/failures*`); prima ancora 272/239 dopo la sync
  permessi RFC-008 §5, 271/238 dopo T-BUNDLE-UI-OS, 270/236 dopo T-018b3a,
  268/234 dopo T-018b2, 265/231 dopo T-018b1, 262/229 dopo T-018a1, 254/222
  dopo T-017.
  T-043a (30/09): +3 rotte `/api/local-model-profiles/*/role-eval*` (valutazione per
  ruolo e promozione a `stable`, solo proprietario); il report di valutazione ha lo
  schema `schemas/contracts/role-eval-report.schema.json` (`rz.data.role_eval_report`
  1.0, solo schema come `local-model-profile`, non una entry di `register_contract`).
  T-043c: il report ha in piu' (additivi) `appliedParameters`, `errors`, status `incomplete`.
  T-044a (30/09): +9 rotte `/api/team-dev/*` (auto-sviluppo della squadra di modelli
  locali, solo proprietario) e tre contratti dati solo-schema, come `role-eval-report`
  (nessuna entry di `register_contract`, quindi nessuna riga nella sezione 2):
  `rz.data.team_dev_settings` 1.0 (`schemas/contracts/team-dev-settings.schema.json`),
  `rz.data.team_proposal` 1.0 (`team-proposal.schema.json`), `rz.data.team_observation`
  1.0 (`team-observation.schema.json`). Path distinti registro/server dopo T-044a: 281/281
  (output di `scripts.verify_contract_registry`).
  S03 «Plancia della squadra» (09/12/2026): `+1` `rz.data.squad` (`contracts/squad.py`,
  schema `schemas/contracts/squad.schema.json`; `SquadMember` e' annidato, non registrato;
  il listino servizi/modelli si controlla in `ryzhuk_os/squads.py` alla creazione o modifica,
  non nella lettura);
  `rz.data.handoff` resta 1.0 con due campi additivi `fromAgent`/`toAgent` e la regola
  «cambia ruolo o agente» (campi agente facoltativi nello schema), schema nuovo `schemas/contracts/handoff.schema.json`.
  S05 «Plancia della squadra» (09/12/2026): `+2` `rz.data.bridge_request` e
  `rz.data.bridge_response` (`contracts/bridge.py`, contratto comune dei ponti P verso i
  programmi esterni; schema unico `schemas/contracts/bridge-message.schema.json`;
  `BridgeError` e' annidato, non registrato; non esportato da `contracts/__init__.py`).
  S10b «Plancia della squadra» (11/12/2026): `+2` `rz.data.weave_error` e
  `rz.data.weave_response` (`contracts/weave.py`, busta delle API locali di Weave; schema
  `schemas/contracts/weave-response.schema.json`; non esportato da `contracts/__init__.py`).
  S12 «Plancia della squadra» (09/12/2026): `+1` `rz.data.board_post` (`contracts/channel.py`,
  schema `schemas/contracts/board-post.schema.json`; `Channel`, `PostKind`, `PostState` sono enum
  di supporto, non registrati; `visible_to` e' la regola della tabella privacy, applicata solo da
  `context_builder.board_block`; non esportato da `contracts/__init__.py`).
  S13 «Plancia della squadra» (09/12/2026): contratto evento solo-schema `rz.event.squad_event` 1.0
  (`schemas/contracts/squad-event.schema.json`, `oneOf` per `kind`: `squad.chat`, `squad.board`,
  `squad.agentMessage`, `squad.agentStatus`, `squad.turnCost`, `edit.live`, `edit.proposal`, `gate.ask`,
  `squad.checkpoint`); nessuna entry di `register_contract`, quindi nessuna riga nella sezione 2. Lo applica
  `event_buffer.SquadEventGate` dentro `publish` (`server.py`): schema, un invio per `event_id`, mai una
  chiave del vault. Test: `tests/contracts/test_squad_events.py`. Tolte 2 delle 4 rotte mai chiamate
  (decisione del capo 09/12, `docs/riuso/potatura-giro-2.md` sez. 3): `POST /api/events/hooks` e
  `POST /api/events/emit`. Anche `GET`/`DELETE /api/events/hooks` e `events.py` sono stati tolti (G1, 10/12/2026,
  domanda 12.1): la tabella `event_hooks` resta nei DB vecchi, non letta; la sua colonna `secret` si svuota
  una volta con la pulizia `segreti-ganci` di `pulizie.py`, marcatore nella tabella `pulizie` (decisione 18.1,
  11/12/2026).
  S14b «Plancia della squadra» (09/12/2026): `+6` rotte `/api/squads/<id>/*` (chat del capo-squadra,
  approvazione del piano, conversazioni tra agenti in sola lettura, bacheche, copie dei passaggi, pausa
  per agente). L'approvazione del piano (e la ripresa di un agente fermato) vuole anche il cookie del
  pannello (`squad_panel.PanelToken`, in memoria, nuovo a ogni avvio), che i client MCP non hanno;
  `POST /api/cognitive/inbox/squad-plan-*/approve` lo vuole a sua volta. Nessuna rotta tolta.
  S15b «Plancia della squadra» (11/12/2026): nessuna rotta o `register_contract` nuovi (le rotte sono della
  parte B2). Interfacce piccole: `edit_proposals.ProposalDesk` (`propose_write`, `propose_replace`, `revise`,
  `reject`, `apply`, `rollback`, `get`, `proposals`; ogni azione passa da `Gate` e lascia una riga `codice` nel
  registro, anche il rifiuto di un alias come `ENV~1:x`) e `worktree_observer` (`WorktreeObserver.poll/tick/run`,
  `LiveEditFeed.native/watcher/intent/attach`; i file cloud solo online si firmano ma non si leggono). Le proposte
  persistono in `.ryzhuk-native-edits/proposals.store` (JSON `version` 1, sotto il lock di `NativeEditor`, mai
  proposte su file di segreti; dell'agente solo id e nome, i permessi si rileggono dallo `Store`; archivio
  illeggibile: `ProposalError`; riga guasta: messa da parte sul disco e motivo in `ProposalDesk.problems`; al
  caricamento lo stato si riallinea ai journal di `native_edit`). Evento
  `rz.event.squad_event` 1.0: `edit.proposal.state` aggiunge `rolled_back` (pubblicato dal ripristino); gli stati
  vecchi restano validi. Test: `tests/test_proposals.py`, `tests/test_worktree_observer.py`,
  `tests/contracts/test_squad_events.py`.
  I conteggi storici sono fermi alle date indicate: il controllo vero e' lo script.
  `scripts.verify_contract_registry` confronta il codice, non questo testo. Il
  numero di righe API della tabella (sezione 1.1) deve restare uguale ai path distinti (308 dopo S14b).

Convenzioni:

- `ID` nel formato `rz.<tipo>.<nome>`:
  - contratti dati/evento → `rz.data.<CONTRACT_TYPE>` oppure `rz.event.<CONTRACT_TYPE>`
    secondo che il tipo descriva un dato o un evento;
  - rotte → `rz.api.<path in snake_case>` (`/api/compute/kill-switch` →
    `rz.api.compute_kill_switch`); per i path con parametro `id`, il verbo `DELETE`
    aggiunge il suffisso `_delete` quando il path coincide con quello di `GET`/`PATCH`.
- `Auth` (API): `token/sessione` = `_authenticated()` in `Handler._dispatch`, che
  risponde 403 senza token (header `X-Hub-Token`, sessione o chiave API); le chiavi API
  prive dello scope `all` sono di sola lettura. `+ solo-proprietario` = la funzione
  chiama `owns(...)` oppure `_require_admin()`; `+ solo-admin` = chiama `is_admin()`.
- `Stato`: `implemented` = la rotta è montata e raggiungibile, o il contratto è
  registrato con `to_dict`/`from_dict` usabili. Nessuna voce `draft` o `proposed` in
  questo registro: le voci ancora non implementate dell'ecosistema vivono nel registro
  cross-repository `docs/contracts/registry.md` di `ryzhukai.net`.
- Il registro cross-repository dell'ecosistema resta `docs/contracts/registry.md` nel
  repository `ryzhukai.net`.

---

## 1. API Contract — rotte Fastify del sito (`apps/api/src/routes/**`)

Le rotte Fastify vivono nel repository del sito (`ryzhukai.net`), non in questo
repository: `apps/api` non esiste qui (verificato con
`Get-ChildItem -Recurse -Directory -Filter api`: solo `tests/api` e `.venv`).
Non essendoci `node_modules` né checkout del sito, **il conteggio delle rotte Fastify
non è stato eseguito** e non viene dichiarato.

Voci esterne già registrate nel registro dell'ecosistema (non verificate qui sul
codice): `rz.api.intake_guest`, `rz.api.quotes`, `rz.api.admin_quote_validate`,
`rz.api.pricing`, `rz.api.wallet`, `rz.api.divisions`.

### 1.1 Rotte locali di `ryzhuk_os/server.py` — 281 righe, 323 decoratori
(titolo non aggiornato da T-017 fino a T-018b1: la tabella stessa era gia'
a 229 righe prima di questo incarico, verificato contando le righe)

Righe non-`/api` montate prima di `_dispatch` (nessuna riga nella tabella perché non
sono rotte `/api`): `/`, `/index.html` (pagina), `/events` (SSE, token in query),
`/terminal` (websocket, token in query), `/vendor/*` (statici). Tutte richiedono Host
loopback.

`/terminal` (T-101b): senza `session` apre un PTY nuovo che muore con la connessione
(comportamento storico). Con `?session=<id>&cursor=<n>` si aggancia a una sessione
persistente di `TerminalSessionManager`: frame di testo JSON `attached` (id, profile,
replayed, cursor, alive), un frame binario col trascritto redatto dal cursore, poi
output in diretta come frame binari UTF-8 gia' redatti (il cursore = caratteri
ricevuti); binario in ingresso = `write`, JSON `{type:'resize',cols,rows}` = `resize`;
`exit` (exitCode) a processo finito; sessione sconosciuta = JSON `error` + close. Piu'
WebSocket sulla stessa sessione sono consentiti (ognuno riceve tutto l'output).
Chiudere il WebSocket NON chiude la sessione: solo `DELETE`. Solo token del proprietario.

`GET /api/assistant-adapter/v1/events` (T-017) è anch'essa intercettata in `do_GET`
prima di `_dispatch`, come le due SSE sopra — ma qui il chiamante è un servizio (il
Ryzhuk Assistant .NET), non un browser: l'autenticazione resta quella di tutte le
altre rotte dell'adattatore (token peer, `Authorization: Bearer`, mai un token in
query). Nessun decoratore `@route` per questo path: non è mai raggiunto da
`_dispatch`, quindi non compare né qui né nel conteggio sopra (coerente con
`scripts.verify_contract_registry`, che confronta solo i path decorati con `@route`).

Uniche rotte esenti dal token in `_dispatch`: `POST /api/login` e tutte le `/api/sso/*`
(porta d'ingresso; restano comunque legate a Host loopback). Hanno una riga nella
tabella come tutte le altre, ma la loro autenticazione effettiva è «nessun token
richiesto, solo loopback». Le rotte `/api/assistant-adapter/v1/*` (T-017) hanno
anch'esse una riga nella tabella, con autenticazione «token peer (Bearer)»: non è né
il token/sessione del pannello né «nessun token» — è la terza forma di
autenticazione che questo server riconosce, riservata al Ryzhuk Assistant Service
(`assistant_adapter.py`, confronto a tempo costante).

| ID | Metodo | Path | Auth | Stato |
|---|---|---|---|---|
| rz.api.a2a_cards | GET | /api/a2a/cards | token/sessione | implemented |
| rz.api.a2a_rpc | POST | /api/a2a/rpc | token/sessione | implemented |
| rz.api.external_agent_rpc | POST | /api/agenti-esterni/rpc | gettone della corsa X-Ryzhuk-Run (solo loopback) | implemented |
| rz.api.agents | GET, POST | /api/agents | token/sessione | implemented |
| rz.api.agents_item | PATCH, DELETE | /api/agents/([a-f0-9]+) | token/sessione + solo-proprietario | implemented |
| rz.api.agents_say_item | POST | /api/agents/([a-f0-9]+)/say | token/sessione + solo-proprietario | implemented |
| rz.api.alerts | GET | /api/alerts | token/sessione | implemented |
| rz.api.alerts_clear | POST | /api/alerts/clear | token/sessione | implemented |
| rz.api.approvals_item | POST | /api/approvals/([a-f0-9]+) | token/sessione | implemented |
| rz.api.arena | GET | /api/arena | token/sessione | implemented |
| rz.api.assistant_adapter_identity | GET | /api/assistant-adapter/v1/identity | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_state | GET | /api/assistant-adapter/v1/state | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_graph | GET | /api/assistant-adapter/v1/graph | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_tasks | POST | /api/assistant-adapter/v1/tasks | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_proposals | POST | /api/assistant-adapter/v1/proposals | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_audit | POST | /api/assistant-adapter/v1/audit | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_models_route | POST | /api/assistant-adapter/v1/models/route | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_models_chat | POST | /api/assistant-adapter/v1/models/chat | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_context_build | POST | /api/assistant-adapter/v1/context/build | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_memory_search | GET | /api/assistant-adapter/v1/memory/search | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_memory_propose | POST | /api/assistant-adapter/v1/memory/propose | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_permissions | GET, PUT | /api/assistant-adapter/v1/permissions | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_local_models_profiles | GET | /api/assistant-adapter/v1/local-models/profiles | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_local_model_profile_item | GET, PUT | /api/assistant-adapter/v1/local-models/profiles/([^/]+) | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_local_model_profile_diff | POST | /api/assistant-adapter/v1/local-models/profiles/([^/]+)/diff | token peer (Bearer) | implemented |
| rz.api.assistant_adapter_local_model_profile_rollback | POST | /api/assistant-adapter/v1/local-models/profiles/([^/]+)/rollback | token peer (Bearer) | implemented |
| rz.api.assistant_proxy | GET, POST, PATCH, DELETE | /api/assistant/v1/(.+) | token/sessione + solo-admin | implemented |
| rz.api.audit | GET | /api/audit | token/sessione | implemented |
| rz.api.catalog | GET | /api/catalog | token/sessione | implemented |
| rz.api.channels_status | GET | /api/channels/status | token/sessione | implemented |
| rz.api.code_definitions | GET | /api/code/definitions | token/sessione | implemented |
| rz.api.code_memory_adapters | GET | /api/code-memory/adapters | token/sessione | implemented |
| rz.api.code_memory_components | GET | /api/code-memory/components | token/sessione | implemented |
| rz.api.code_memory_customer_safe | GET | /api/code-memory/customer-safe | token/sessione | implemented |
| rz.api.code_memory_error_fixes | GET | /api/code-memory/error-fixes | token/sessione | implemented |
| rz.api.code_memory_feature_packs | GET | /api/code-memory/feature-packs | token/sessione | implemented |
| rz.api.code_memory_pieces | GET | /api/code-memory/pieces | token/sessione | implemented |
| rz.api.code_memory_pieces_item | GET | /api/code-memory/pieces/([^/]+) | token/sessione | implemented |
| rz.api.code_memory_pieces_transition | POST | /api/code-memory/pieces/([^/]+)/transition | token/sessione | implemented |
| rz.api.code_memory_pieces_usage | POST | /api/code-memory/pieces/([^/]+)/usage | token/sessione | implemented |
| rz.api.code_memory_reindex | POST | /api/code-memory/reindex | token/sessione | implemented |
| rz.api.code_memory_test_templates | GET | /api/code-memory/test-templates | token/sessione | implemented |
| rz.api.code_search | GET | /api/code/search | token/sessione | implemented |
| rz.api.code_symbols | GET | /api/code/symbols | token/sessione | implemented |
| rz.api.cognitive_command | POST | /api/cognitive/command | token/sessione | implemented |
| rz.api.cognitive_inbox_item | POST | /api/cognitive/inbox/([a-zA-Z0-9_-]+)/{approve,deny,postpone} | token/sessione | implemented |
| rz.api.cognitive_layout | POST | /api/cognitive/layout | token/sessione | implemented |
| rz.api.cognitive_state | GET | /api/cognitive/state | token/sessione | implemented |
| rz.api.comparisons | GET, POST | /api/comparisons | token/sessione | implemented |
| rz.api.comparisons_choose_item | POST | /api/comparisons/([a-f0-9]+)/choose | token/sessione | implemented |
| rz.api.complete | POST | /api/complete | token/sessione | implemented |
| rz.api.compute_control_state | GET | /api/compute/control-state | token/sessione | implemented |
| rz.api.compute_inventory | GET | /api/compute/inventory | token/sessione | implemented |
| rz.api.compute_kill_switch | POST | /api/compute/kill-switch | token/sessione | implemented |
| rz.api.compute_kill_switch_release | POST | /api/compute/kill-switch/release | token/sessione | implemented |
| rz.api.compute_leases | GET, POST | /api/compute/leases | token/sessione | implemented |
| rz.api.compute_profiles | GET | /api/compute/profiles | token/sessione | implemented |
| rz.api.compute_recovery | GET | /api/compute/recovery | token/sessione | implemented |
| rz.api.compute_watchdog | GET | /api/compute/watchdog | token/sessione | implemented |
| rz.api.compute_watchdog_tick | POST | /api/compute/watchdog/tick | token/sessione | implemented |
| rz.api.contracts_item | GET | /api/contracts/([a-z-]+) | token/sessione | implemented |
| rz.api.contracts__item | GET | /api/contracts/([a-z-]+)/([^/]+) | token/sessione | implemented |
| rz.api.control_center | GET | /api/control-center | token/sessione | implemented |
| rz.api.costs | GET | /api/costs | token/sessione | implemented |
| rz.api.costs_report | GET | /api/costs/report | token/sessione | implemented |
| rz.api.credentials | POST | /api/credentials | token/sessione | implemented |
| rz.api.credentials_item_delete | DELETE | /api/credentials/([a-f0-9]+) | token/sessione | implemented |
| rz.api.data_capture | POST | /api/data/capture | token/sessione | implemented |
| rz.api.data_feedback | POST | /api/data/feedback | token/sessione | implemented |
| rz.api.data_recommend | POST | /api/data/recommend | token/sessione | implemented |
| rz.api.data_revoke | POST | /api/data/revoke | token/sessione | implemented |
| rz.api.data_score | POST | /api/data/score | token/sessione | implemented |
| rz.api.data_state | GET | /api/data/state | token/sessione | implemented |
| rz.api.dataset | GET | /api/dataset | token/sessione | implemented |
| rz.api.dataset_export | POST | /api/dataset/export | token/sessione | implemented |
| rz.api.design_tokens | GET | /api/design-tokens | token/sessione | implemented |
| rz.api.division_bundles_export | POST | /api/division-bundles/([^/]+)/export | token/sessione + solo-admin | implemented |
| rz.api.division_bundles_preview | POST | /api/division-bundles/([^/]+)/preview | token/sessione + solo-admin | implemented |
| rz.api.dogfood | GET | /api/dogfood | token/sessione | implemented |
| rz.api.dogfood_create | POST | /api/dogfood/create | token/sessione | implemented |
| rz.api.dogfood_step | POST | /api/dogfood/step | token/sessione | implemented |
| rz.api.eval_datasets | GET, POST | /api/eval-datasets | token/sessione | implemented |
| rz.api.eval_datasets_item_delete | DELETE | /api/eval-datasets/([a-f0-9]+) | token/sessione + solo-proprietario | implemented |
| rz.api.evaluations | GET, POST | /api/evaluations | token/sessione | implemented |
| rz.api.evaluations_item | GET | /api/evaluations/([a-f0-9]+) | token/sessione | implemented |
| rz.api.evaluations_annotate_item | POST | /api/evaluations/([a-f0-9]+)/annotate | token/sessione | implemented |
| rz.api.evaluations_promote | POST | /api/evaluations/promote | token/sessione + solo-admin | implemented |
| rz.api.export | POST | /api/export | token/sessione | implemented |
| rz.api.errors | GET | /api/errors | token/sessione | implemented |
| rz.api.failures | GET, POST | /api/failures | token/sessione + memoria-scrittura per scrivere | implemented |
| rz.api.failures_item | GET, PATCH | /api/failures/([A-Za-z0-9_-]+) | token/sessione + memoria-scrittura per scrivere | implemented |
| rz.api.failures_occurrence_item | POST | /api/failures/([A-Za-z0-9_-]+)/occurrence | token/sessione + memoria-scrittura | implemented |
| rz.api.failures_lookup_before_fix | POST | /api/failures/lookup-before-fix | token/sessione | implemented |
| rz.api.features | GET | /api/features | token/sessione | implemented |
| rz.api.features_item | POST | /api/features/([a-z_]+) | token/sessione + solo-admin | implemented |
| rz.api.features_reset_item | POST | /api/features/([a-z_]+)/reset | token/sessione + solo-admin | implemented |
| rz.api.files | GET, POST | /api/files | token/sessione | implemented |
| rz.api.files_tree | GET | /api/files/tree | token/sessione | implemented |
| rz.api.fs_check | GET | /api/fs/check | token/sessione + solo-admin | implemented |
| rz.api.fs_list | GET | /api/fs/list | token/sessione + solo-admin | implemented |
| rz.api.fs_mkdir | POST | /api/fs/mkdir | token/sessione + solo-admin | implemented |
| rz.api.fs_places | GET | /api/fs/places | token/sessione + solo-admin | implemented |
| rz.api.governor_diagnose | POST | /api/governor/diagnose | token/sessione | implemented |
| rz.api.governor_propose | POST | /api/governor/propose | token/sessione | implemented |
| rz.api.health | GET | /api/health | token/sessione | implemented |
| rz.api.greeting | POST | /api/greeting | token/sessione + solo-admin | implemented |
| rz.api.guardrails_check | POST | /api/guardrails/check | token/sessione | implemented |
| rz.api.guardrails_redact | POST | /api/guardrails/redact | token/sessione | implemented |
| rz.api.intake | POST | /api/intake | token/sessione | implemented |
| rz.api.jobs_stop_item | POST | /api/jobs/([a-f0-9]+)/stop | token/sessione | implemented |
| rz.api.keys | GET, POST | /api/keys | token/sessione | implemented |
| rz.api.keys_item_delete | DELETE | /api/keys/([a-f0-9]+) | token/sessione | implemented |
| rz.api.knowledge | GET, POST | /api/knowledge | token/sessione | implemented |
| rz.api.knowledge_graph | GET | /api/knowledge-graph | token/sessione | implemented |
| rz.api.knowledge_item_delete | DELETE | /api/knowledge/([a-f0-9]+) | token/sessione | implemented |
| rz.api.knowledge_context | POST | /api/knowledge/context | token/sessione | implemented |
| rz.api.context_build | POST | /api/context/build | token/sessione | implemented |
| rz.api.context_preview | POST | /api/context/preview | token/sessione | implemented |
| rz.api.context_runs_item | GET | /api/context/runs/([a-f0-9]+) | token/sessione | implemented |
| rz.api.knowledge_import | POST | /api/knowledge/import | token/sessione | implemented |
| rz.api.knowledge_ingest | POST | /api/knowledge/ingest | token/sessione | implemented |
| rz.api.knowledge_parsers | GET | /api/knowledge/parsers | token/sessione | implemented |
| rz.api.knowledge_search | POST | /api/knowledge/search | token/sessione | implemented |
| rz.api.knowledge_reindex | POST | /api/knowledge/reindex | token/sessione | implemented |
| rz.api.embeddings_status | GET | /api/embeddings/status | token/sessione | implemented |
| rz.api.labels | GET, POST | /api/labels | token/sessione | implemented |
| rz.api.ledger | GET | /api/ledger | token/sessione | implemented |
| rz.api.ledger_verify | GET | /api/ledger/verify | token/sessione | implemented |
| rz.api.login | POST | /api/login | senza token (solo loopback) | implemented |
| rz.api.logout | POST | /api/logout | token/sessione | implemented |
| rz.api.lsp_change | POST | /api/lsp/change | token/sessione | implemented |
| rz.api.lsp_definition | POST | /api/lsp/definition | token/sessione | implemented |
| rz.api.lsp_hover | POST | /api/lsp/hover | token/sessione | implemented |
| rz.api.lsp_open | POST | /api/lsp/open | token/sessione | implemented |
| rz.api.lsp_status | GET | /api/lsp/status | token/sessione | implemented |
| rz.api.mcp_rpc | POST | /api/mcp/rpc | token/sessione | implemented |
| rz.api.mcp_status | GET | /api/mcp/status | token/sessione | implemented |
| rz.api.memories | GET, POST | /api/memories | token/sessione | implemented |
| rz.api.memories_forget | POST | /api/memories/forget | token/sessione | implemented |
| rz.api.memory_item | GET, POST | /api/memory/([a-z]+)/(.+) | token/sessione | implemented |
| rz.api.memory_item_by_id | PATCH, DELETE | /api/memory/([a-z]+)/([^/]+)/([^/]+) | token/sessione | implemented |
| rz.api.memory_search | GET | /api/memory/search | token/sessione | implemented |
| rz.api.memory_curate | POST | /api/memory/curate | token/sessione + solo-admin | implemented |
| rz.api.memory_review_queue | GET | /api/memory/review-queue | token/sessione + solo-admin | implemented |
| rz.api.memory_review_queue_decide | POST | /api/memory/review-queue/([^/]+)/decide | token/sessione + solo-admin | implemented |
| rz.api.mentions | GET | /api/mentions | token/sessione | implemented |
| rz.api.messages | GET | /api/messages | token/sessione | implemented |
| rz.api.metrics | GET | /api/metrics | token/sessione | implemented |
| rz.api.missions | POST | /api/missions | token/sessione | implemented |
| rz.api.missions_resume_item | POST | /api/missions/([a-f0-9]+)/resume | token/sessione | implemented |
| rz.api.missions_stop_item | POST | /api/missions/([a-f0-9]+)/stop | token/sessione | implemented |
| rz.api.model_lab_state | GET | /api/model-lab/state | token/sessione | implemented |
| rz.api.model_lab_recipe | POST | /api/model-lab/recipe | token/sessione + solo-admin | implemented |
| rz.api.model_lab_dataset | POST | /api/model-lab/dataset | token/sessione + solo-admin | implemented |
| rz.api.model_lab_run | POST | /api/model-lab/run | token/sessione + solo-admin | implemented |
| rz.api.model_lab_export_ollama | POST | /api/model-lab/export-ollama | token/sessione + solo-admin | implemented |
| rz.api.model_lab_export_base_ollama | POST | /api/model-lab/export-base-ollama | token/sessione + solo-admin | implemented |
| rz.api.model_lab_evaluate | POST | /api/model-lab/evaluate | token/sessione + solo-admin | implemented |
| rz.api.model_candidate | POST | /api/model/candidate | token/sessione + solo-admin | implemented |
| rz.api.model_promote | POST | /api/model/promote | token/sessione + solo-admin | implemented |
| rz.api.model_rollback | POST | /api/model/rollback | token/sessione + solo-admin | implemented |
| rz.api.model_state | GET | /api/model/state | token/sessione | implemented |
| rz.api.models | GET | /api/models | token/sessione | implemented |
| rz.api.models_active | GET | /api/models/active | token/sessione | implemented |
| rz.api.behavior_owner | GET | /api/behavior/owner | token/sessione | implemented |
| rz.api.behavior_profiles | GET | /api/behavior/profiles | token/sessione | implemented |
| rz.api.behavior_profiles_item | GET, PUT | /api/behavior/profiles/([a-z0-9_]+) | token/sessione + solo-admin (PUT) | implemented |
| rz.api.behavior_resolve | POST | /api/behavior/resolve | token/sessione | implemented |
| rz.api.models_roster | GET | /api/models/roster | token/sessione | implemented |
| rz.api.models_local_refresh | POST | /api/models/local/refresh | token/sessione | implemented |
| rz.api.models_table | GET | /api/models/table | token/sessione | implemented |
| rz.api.models_route | POST | /api/models/route | token/sessione | implemented |
| rz.api.models_compare | POST | /api/models/compare | token/sessione | implemented |
| rz.api.models_team_route | POST | /api/models/team/route | token/sessione | implemented |
| rz.api.models_team_ensure_vram | POST | /api/models/team/ensure-vram | token/sessione | implemented |
| rz.api.local_model_profiles | GET, POST | /api/local-model-profiles | token/sessione + solo-admin | implemented |
| rz.api.local_model_profiles_item | GET, PUT | /api/local-model-profiles/([^/]+) | token/sessione + solo-admin | implemented |
| rz.api.local_model_profiles_diff | POST | /api/local-model-profiles/([^/]+)/diff | token/sessione + solo-admin | implemented |
| rz.api.local_model_profiles_rollback | POST | /api/local-model-profiles/([^/]+)/rollback | token/sessione + solo-admin | implemented |
| rz.api.local_model_profiles_quick_test | POST | /api/local-model-profiles/([^/]+)/quick-test | token/sessione + solo-admin | implemented |
| rz.api.local_model_profiles_role_eval | POST | /api/local-model-profiles/([^/]+)/role-eval | token/sessione + solo-admin | implemented |
| rz.api.local_model_profiles_role_eval_item | GET | /api/local-model-profiles/([^/]+)/role-eval/([a-z_]+) | token/sessione + solo-admin | implemented |
| rz.api.local_model_profiles_role_eval_promote | POST | /api/local-model-profiles/([^/]+)/role-eval/([a-z_]+)/promote | token/sessione + solo-admin | implemented |
| rz.api.team_dev_observation | GET | /api/team-dev/observation | token/sessione + solo-admin | implemented |
| rz.api.team_dev_settings | GET, PUT | /api/team-dev/settings | token/sessione + solo-admin | implemented |
| rz.api.team_dev_propose | POST | /api/team-dev/propose | token/sessione + solo-admin | implemented |
| rz.api.team_dev_proposals | GET | /api/team-dev/proposals | token/sessione + solo-admin | implemented |
| rz.api.team_dev_proposal_item | GET | /api/team-dev/proposals/([^/]+) | token/sessione + solo-admin | implemented |
| rz.api.team_dev_proposal_experiment | POST | /api/team-dev/proposals/([^/]+)/experiment | token/sessione + solo-admin | implemented |
| rz.api.team_dev_proposal_apply | POST | /api/team-dev/proposals/([^/]+)/apply | token/sessione + solo-admin | implemented |
| rz.api.team_dev_proposal_undo | POST | /api/team-dev/proposals/([^/]+)/undo | token/sessione + solo-admin | implemented |
| rz.api.team_dev_proposal_reject | POST | /api/team-dev/proposals/([^/]+)/reject | token/sessione + solo-admin | implemented |
| rz.api.ollama_server_settings | GET, PUT | /api/ollama-server-settings | token/sessione + solo-admin | implemented |
| rz.api.ollama_server_settings_apply | POST | /api/ollama-server-settings/apply | token/sessione + solo-admin | implemented |
| rz.api.observability | GET | /api/observability | token/sessione | implemented |
| rz.api.observability_events | GET | /api/observability/events | token/sessione | implemented |
| rz.api.offices | GET | /api/offices | token/sessione | implemented |
| rz.api.offices_generate | POST | /api/offices/generate | token/sessione | implemented |
| rz.api.offices_staff | POST | /api/offices/staff | token/sessione | implemented |
| rz.api.offices_staffing | GET | /api/offices/staffing | token/sessione | implemented |
| rz.api.openapi_discover | POST | /api/openapi/discover | token/sessione | implemented |
| rz.api.openrouter_sync | POST | /api/openrouter/sync | token/sessione | implemented |
| rz.api.options | GET | /api/options | token/sessione | implemented |
| rz.api.otel_export | POST | /api/otel/export | token/sessione | implemented |
| rz.api.otel_traces | GET | /api/otel/traces | token/sessione | implemented |
| rz.api.panel | GET | /api/panel | token/sessione + solo-admin | implemented |
| rz.api.permissions | POST | /api/permissions | token/sessione | implemented |
| rz.api.playground | POST | /api/playground | token/sessione | implemented |
| rz.api.pricing_calendar | GET | /api/pricing/calendar | token/sessione | implemented |
| rz.api.pricing_calendar_verify | POST | /api/pricing/calendar/verify | token/sessione | implemented |
| rz.api.pricing_refresh | POST | /api/pricing/refresh | token/sessione | implemented |
| rz.api.project_intelligence_connect | POST | /api/project-intelligence/connect | token/sessione + solo-admin | implemented |
| rz.api.project_intelligence_context | POST | /api/project-intelligence/context | token/sessione + solo-admin | implemented |
| rz.api.project_intelligence_scan | POST | /api/project-intelligence/scan | token/sessione + solo-admin | implemented |
| rz.api.project_intelligence_state | GET | /api/project-intelligence/state | token/sessione + solo-admin | implemented |
| rz.api.projects_list | GET | /api/projects | token/sessione + solo-admin | implemented |
| rz.api.projects_local | POST | /api/projects/local | token/sessione + solo-admin | implemented |
| rz.api.projects_resume_item | POST | /api/projects/([A-Za-z0-9_-]+)/resume | token/sessione + solo-admin | implemented |
| rz.api.projects_archive_item | POST | /api/projects/([A-Za-z0-9_-]+)/archive | token/sessione + solo-admin | implemented |
| rz.api.projects_create | POST | /api/projects | token/sessione + solo-admin | implemented |
| rz.api.projects_timeline_item | GET | /api/projects/([A-Za-z0-9_-]+)/timeline | token/sessione + solo-admin | implemented |
| rz.api.projects_documents_item | POST | /api/projects/([A-Za-z0-9_-]+)/documents | token/sessione + solo-admin | implemented |
| rz.api.projects_advance_item | POST | /api/projects/([A-Za-z0-9_-]+)/advance | token/sessione + solo-admin | implemented |
| rz.api.projects_fail_item | POST | /api/projects/([A-Za-z0-9_-]+)/fail | token/sessione + solo-admin | implemented |
| rz.api.projects_approve_item | POST | /api/projects/([A-Za-z0-9_-]+)/approve | token/sessione + solo-admin + cookie del pannello | implemented |
| rz.api.prompt_templates | GET | /api/prompt-templates | token/sessione | implemented |
| rz.api.prompt_templates_render_item | POST | /api/prompt-templates/([a-z]+)/render | token/sessione | implemented |
| rz.api.prompts | GET, POST | /api/prompts | token/sessione | implemented |
| rz.api.prompts_item_delete | DELETE | /api/prompts/([a-f0-9]+) | token/sessione + solo-proprietario | implemented |
| rz.api.prompts_deploy_item | POST | /api/prompts/([a-f0-9]+)/deploy | token/sessione + solo-proprietario | implemented |
| rz.api.prompts_metrics_item | GET | /api/prompts/([a-f0-9]+)/metrics | token/sessione + solo-proprietario | implemented |
| rz.api.prompts_versions_item | GET, POST | /api/prompts/([a-f0-9]+)/versions | token/sessione + solo-proprietario | implemented |
| rz.api.proposals | GET | /api/proposals | token/sessione | implemented |
| rz.api.proposals_apply_item | POST | /api/proposals/([a-f0-9]+)/apply | token/sessione | implemented |
| rz.api.proposals_apply_hunks_item | POST | /api/proposals/([a-f0-9]+)/apply-hunks | token/sessione | implemented |
| rz.api.proposals_hunks_item | GET | /api/proposals/([a-f0-9]+)/hunks | token/sessione | implemented |
| rz.api.proposals_rollback_item | POST | /api/proposals/([a-f0-9]+)/rollback | token/sessione | implemented |
| rz.api.remote_agency_state | GET | /api/remote-agency/state | token/sessione | implemented |
| rz.api.rooms | POST | /api/rooms | token/sessione | implemented |
| rz.api.rooms_item | PATCH, DELETE | /api/rooms/([a-f0-9]+) | token/sessione + solo-proprietario | implemented |
| rz.api.rooms_say_item | POST | /api/rooms/([a-f0-9]+)/say | token/sessione + solo-proprietario | implemented |
| rz.api.rooms_stop_item | POST | /api/rooms/([a-f0-9]+)/stop | token/sessione | implemented |
| rz.api.rooms_turn_item | POST | /api/rooms/([a-f0-9]+)/turn | token/sessione + solo-proprietario | implemented |
| rz.api.route | POST | /api/route | token/sessione | implemented |
| rz.api.schedules | GET, POST | /api/schedules | token/sessione | implemented |
| rz.api.schedules_item | PATCH, DELETE | /api/schedules/([a-f0-9]+) | token/sessione | implemented |
| rz.api.schedules_now_item | POST | /api/schedules/([a-f0-9]+)/now | token/sessione | implemented |
| rz.api.search | GET | /api/search | token/sessione | implemented |
| rz.api.security | GET | /api/security | token/sessione | implemented |
| rz.api.security_dlp | POST | /api/security/dlp | token/sessione | implemented |
| rz.api.security_killswitch | POST | /api/security/killswitch | token/sessione | implemented |
| rz.api.servers | GET, POST | /api/servers | token/sessione | implemented |
| rz.api.servers_item | PATCH, DELETE | /api/servers/([a-f0-9]+) | token/sessione | implemented |
| rz.api.servers_probe_item | POST | /api/servers/([a-f0-9]+)/probe | token/sessione | implemented |
| rz.api.session | GET | /api/session | token/sessione | implemented |
| rz.api.settings | POST | /api/settings | token/sessione | implemented |
| rz.api.shell | GET | /api/shell | token/sessione + solo-proprietario (sessioni lettura) | implemented |
| rz.api.skills | GET, POST | /api/skills | token/sessione | implemented |
| rz.api.skills__item_delete | DELETE | /api/skills/([^/]+) | token/sessione | implemented |
| rz.api.squads_chat_item | GET | /api/squads/([a-f0-9]+)/chat | token/sessione + solo-proprietario | implemented |
| rz.api.squads_plan_approve_item | POST | /api/squads/([a-f0-9]+)/plan/approve | token/sessione + cookie del pannello + solo-proprietario | implemented |
| rz.api.squads_conversations_item | GET | /api/squads/([a-f0-9]+)/conversations | token/sessione + solo-proprietario | implemented |
| rz.api.squads_boards_item | GET | /api/squads/([a-f0-9]+)/boards | token/sessione + solo-proprietario | implemented |
| rz.api.squads_handoffs_item | GET | /api/squads/([a-f0-9]+)/handoffs | token/sessione + solo-proprietario | implemented |
| rz.api.squads_agent_pause_item | POST | /api/squads/([a-f0-9]+)/agents/([a-f0-9]+)/pause | token/sessione + solo-proprietario (riprendere + cookie del pannello) | implemented |
| rz.api.sso_authorize | GET | /api/sso/authorize | senza token (solo loopback) | implemented |
| rz.api.sso_callback | GET | /api/sso/callback | senza token (solo loopback) | implemented |
| rz.api.sso_status | GET | /api/sso/status | senza token (solo loopback) | implemented |
| rz.api.state | GET | /api/state | token/sessione | implemented |
| rz.api.stt | POST | /api/stt | token/sessione | implemented |
| rz.api.surfaces | GET | /api/surfaces | token/sessione | implemented |
| rz.api.tasks | GET, POST | /api/tasks | token/sessione | implemented |
| rz.api.tasks_item | PATCH, DELETE | /api/tasks/([a-f0-9]+) | token/sessione | implemented |
| rz.api.tasks_clear | POST | /api/tasks/clear | token/sessione | implemented |
| rz.api.terminal_sessions | GET, POST | /api/terminal-sessions | token/sessione + solo-proprietario | implemented |
| rz.api.terminal_sessions_item_delete | DELETE | /api/terminal-sessions/([a-f0-9]+) | token/sessione + solo-proprietario | implemented |
| rz.api.terminal_sessions_reconnect_item | GET | /api/terminal-sessions/([a-f0-9]+)/reconnect | token/sessione + solo-proprietario | implemented |
| rz.api.threads_clear | POST | /api/threads/clear | token/sessione | implemented |
| rz.api.tools | GET | /api/tools | token/sessione | implemented |
| rz.api.tools_breaker | POST | /api/tools/breaker | token/sessione | implemented |
| rz.api.tools_breaker_reset | POST | /api/tools/breaker-reset | token/sessione | implemented |
| rz.api.tools_class | POST | /api/tools/class | token/sessione | implemented |
| rz.api.tools_register | POST | /api/tools/register | token/sessione | implemented |
| rz.api.traces | GET | /api/traces | token/sessione | implemented |
| rz.api.traces_item | GET | /api/traces/([a-f0-9]+) | token/sessione | implemented |
| rz.api.tts | POST | /api/tts | token/sessione | implemented |
| rz.api.users | GET, POST | /api/users | token/sessione + solo-admin | implemented |
| rz.api.users_item | PATCH, DELETE | /api/users/([a-f0-9]+) | token/sessione + solo-admin | implemented |
| rz.api.workflow_state | GET | /api/workflow/state | token/sessione | implemented |
| rz.api.workflows | GET, POST | /api/workflows | token/sessione | implemented |
| rz.api.workflows_item | PATCH, DELETE | /api/workflows/([a-f0-9]+) | token/sessione + solo-proprietario | implemented |
| rz.api.workflows_presets | GET | /api/workflows/presets | token/sessione | implemented |
| rz.api.workflows_run_item | POST | /api/workflows/([a-f0-9]+)/run | token/sessione + solo-proprietario | implemented |
| rz.api.workflows_trigger_item | POST | /api/workflows/([a-f0-9]+)/trigger | token/sessione + solo-proprietario | implemented |
| rz.api.workflows_runs_approve_item | POST | /api/workflows/runs/([a-f0-9]+)/approve | token/sessione | implemented |
| rz.api.workflows_runs_stop_item | POST | /api/workflows/runs/([a-f0-9]+)/stop | token/sessione | implemented |

## 2. Data/Event Contract — tipi registrati in `ryzhuk_os/contracts/**`

Tutti i contratti sono registrati a runtime con
`register_contract(<CONTRACT_TYPE>, "1.0", <classe>)` e viaggiano su filo come
`{"contractType": ..., "schemaVersion": ..., "data": {...}}`
(`ryzhuk_os/contracts/codec.py`).

| ID | Tipo | Classe | Modulo | Versione schema | Stato | Dipendenze |
|---|---|---|---|---|---|---|
| rz.data.artifact | artifact | Artifact | ryzhuk_os/contracts/artifacts.py | 1.0 | implemented | codec |
| rz.data.code_piece | code-piece | CodePiece | ryzhuk_os/contracts/code_memory.py | 1.0 | implemented | codec |
| rz.data.code_piece_usage | code-piece-usage | CodePieceUsage | ryzhuk_os/contracts/code_memory.py | 1.0 | implemented | codec |
| rz.data.evidence | evidence | Evidence | ryzhuk_os/contracts/artifacts.py | 1.0 | implemented | codec |
| rz.data.evidence_reference | evidence-reference | EvidenceReference | ryzhuk_os/contracts/cognitive.py | 1.0 | implemented | codec |
| rz.data.verification | verification | Verification | ryzhuk_os/contracts/cognitive.py | 1.0 | implemented | codec |
| rz.data.decision_record | decision-record | DecisionRecord | ryzhuk_os/contracts/cognitive.py | 1.0 | implemented | codec |
| rz.data.pricing_calendar | pricing-calendar | PricingCalendarRow | ryzhuk_os/contracts/costs.py | 1.0 | implemented | codec |
| rz.data.cost_ledger_entry | cost-ledger-entry | CostLedgerEntry | ryzhuk_os/contracts/costs.py | 1.0 | implemented | codec |
| rz.data.cost_estimate | cost-estimate | CostEstimate | ryzhuk_os/contracts/costs.py | 1.0 | implemented | codec |
| rz.data.cost_reservation | cost-reservation | Reservation | ryzhuk_os/contracts/costs.py | 1.0 | implemented | codec |
| rz.data.cost_settlement | cost-settlement | Settlement | ryzhuk_os/contracts/costs.py | 1.0 | implemented | codec |
| rz.data.division_bundle | division-bundle | DivisionBundleRecord | ryzhuk_os/contracts/division_bundle.py | 1.0 | implemented | codec |
| rz.data.behavior_profile | behavior-profile | BehaviorProfileRecord | ryzhuk_os/contracts/behavior.py | 1.0 | implemented | codec |
| rz.data.resolved_profile | resolved-profile | ResolvedProfile | ryzhuk_os/contracts/behavior.py | 1.0 | implemented | codec |
| rz.data.behavior_audit | behavior-audit | BehaviorAuditEntry | ryzhuk_os/contracts/behavior.py | 1.0 | implemented | codec |
| rz.data.compute_request | compute-request | ComputeRequest | ryzhuk_os/contracts/compute.py | 1.0 | implemented | codec, work_order (RiskLevel) |
| rz.data.compute_offer | compute-offer | ComputeOffer | ryzhuk_os/contracts/compute.py | 1.0 | implemented | codec |
| rz.data.compute_lease | compute-lease | ComputeLease | ryzhuk_os/contracts/compute.py | 1.0 | implemented | codec |
| rz.data.approval_receipt | approval-receipt | ApprovalReceipt | ryzhuk_os/contracts/compute.py | 1.0 | implemented | codec |
| rz.data.desktop_action | desktop-action | DesktopAction | ryzhuk_os/contracts/desktop_actions.py | 1.0 | implemented | codec, work_order (RiskLevel) |
| rz.data.dogfood_change | dogfood-change | DogfoodChangeRecord | ryzhuk_os/contracts/dogfood.py | 1.0 | implemented | codec |
| rz.event.domain_event | domain-event | EventEnvelope | ryzhuk_os/contracts/events.py | 1.0 | implemented | codec |
| rz.data.experiment_record | experiment-record | ExperimentRecord | ryzhuk_os/contracts/improvement.py | 1.0 | implemented | codec |
| rz.event.experience_event | experience-event | ExperienceEvent | ryzhuk_os/contracts/event_envelope.py | 1.0 | implemented | codec |
| rz.data.failure_entry | failure-entry | FailureEntry | ryzhuk_os/contracts/failure_memory.py | 1.0 | implemented | codec |
| rz.data.knowledge_node | knowledge-node | KnowledgeNode | ryzhuk_os/contracts/graph.py | 1.0 | implemented | codec, research (TrustLevel) |
| rz.data.knowledge_edge | knowledge-edge | KnowledgeEdge | ryzhuk_os/contracts/graph.py | 1.0 | implemented | codec |
| rz.data.handoff | handoff | Handoff | ryzhuk_os/contracts/handoff.py | 1.0 | implemented | codec, work_order (Office) |
| rz.data.improvement_proposal | improvement-proposal | ImprovementProposal | ryzhuk_os/contracts/improvement.py | 1.0 | implemented | codec |
| rz.data.model_artifact | model-artifact | ModelArtifact | ryzhuk_os/contracts/model_management.py | 1.0 | implemented | codec |
| rz.data.model_slot | model-slot | ModelSlot | ryzhuk_os/contracts/model_management.py | 1.0 | implemented | codec |
| rz.data.dataset_manifest | dataset-manifest | DatasetManifest | ryzhuk_os/contracts/model_management.py | 1.0 | implemented | codec |
| rz.data.remote_compute_lease | remote-compute-lease | RemoteComputeLease | ryzhuk_os/contracts/model_management.py | 1.0 | implemented | codec |
| rz.data.model_transition_event | model-transition-event | ModelTransitionEvent | ryzhuk_os/contracts/model_management.py | 1.0 | implemented | codec |
| rz.data.capability_profile | capability-profile | CapabilityProfile | ryzhuk_os/contracts/model_management.py | 1.0 | implemented | codec |
| rz.data.model_descriptor | model-descriptor | ModelDescriptor | ryzhuk_os/contracts/models.py | 1.0 | implemented | codec |
| rz.data.desktop_observation | desktop-observation | ObservationResult | ryzhuk_os/contracts/observation.py | 1.0 | implemented | codec |
| rz.data.research_candidate | research-candidate | ResearchCandidate | ryzhuk_os/contracts/research.py | 1.0 | implemented | codec |
| rz.data.routing_decision | routing-decision | RoutingDecisionRecord | ryzhuk_os/contracts/routing.py | 1.0 | implemented | codec |
| rz.data.capability_lease | capability-lease | CapabilityLease | ryzhuk_os/contracts/security.py | 1.0 | implemented | codec |
| rz.data.policy_decision | policy-decision | PolicyDecision | ryzhuk_os/contracts/security.py | 1.0 | implemented | codec |
| rz.data.kill_switch_state | kill-switch-state | KillSwitchState | ryzhuk_os/contracts/security.py | 1.0 | implemented | codec |
| rz.data.bridge_request | bridge-request | BridgeRequest | ryzhuk_os/contracts/bridge.py | 1.0 | implemented | codec, weave_bridge (ponte P, S05) |
| rz.data.bridge_response | bridge-response | BridgeResponse | ryzhuk_os/contracts/bridge.py | 1.0 | implemented | codec, bridge_process (ponte P, S05) |
| rz.data.weave_error | weave-error | WeaveError | ryzhuk_os/contracts/weave.py | 1.0 | implemented | codec, weave_api (errore stabile SPEC 003 §8, S10b) |
| rz.data.weave_response | weave-response | WeaveResponse | ryzhuk_os/contracts/weave.py | 1.0 | implemented | codec, weave_api (busta di ogni risposta, S10b) |
| rz.data.board_post | board-post | BoardPost | ryzhuk_os/contracts/channel.py | 1.0 | implemented | codec, context_builder (unico filtro visible_to, S12) |
| rz.data.squad | squad | Squad | ryzhuk_os/contracts/squad.py | 1.0 | implemented | codec (listino controllato da ryzhuk_os/squads.py) |
| rz.data.tool_manifest | tool-manifest | ToolManifestRecord | ryzhuk_os/contracts/tools.py | 1.0 | implemented | codec |
| rz.data.breaker_state | breaker-state | BreakerStateRecord | ryzhuk_os/contracts/tools.py | 1.0 | implemented | codec |
| rz.data.work_order | work-order | WorkOrder | ryzhuk_os/contracts/work_order.py | 1.0 | implemented | codec |
| rz.data.workflow_transition | workflow-transition | WorkflowTransition | ryzhuk_os/contracts/workflow.py | 1.0 | implemented | codec |
| rz.data.workflow_checkpoint | workflow-checkpoint | WorkflowCheckpoint | ryzhuk_os/contracts/workflow.py | 1.0 | implemented | codec |
| rz.data.compensation_record | compensation-record | CompensationRecord | ryzhuk_os/contracts/workflow.py | 1.0 | implemented | codec |
| rz.data.scheduled_job | scheduled-job | ScheduledJob | ryzhuk_os/contracts/schedule.py | 1.0 | implemented | codec |
| rz.event.scheduled_job_rescheduled | scheduled-job-rescheduled | ScheduledJobRescheduled | ryzhuk_os/contracts/schedule.py | 1.0 | implemented | codec |
| rz.data.motore_fase | motore-fase | Fase | ryzhuk_os/contracts/motore.py | 1 | implemented | codec, work_order (WorkOrderStatus); fuori da `contracts/__init__.py` (MZ0a) |
| rz.data.motore_tappa | motore-tappa | Tappa | ryzhuk_os/contracts/motore.py | 1 | implemented | codec, work_order (WorkOrderStatus) |
| rz.data.motore_piano | motore-piano | Piano | ryzhuk_os/contracts/motore.py | 1 | implemented | codec, motore-tappa |
| rz.data.motore_domanda | motore-domanda | Domanda | ryzhuk_os/contracts/motore.py | 1 | implemented | codec |
| rz.data.motore_preferenza | motore-preferenza | Preferenza | ryzhuk_os/contracts/motore.py | 1 | implemented | codec |
| rz.data.motore_decisione_automatica | motore-decisione-automatica | DecisioneAutomatica | ryzhuk_os/contracts/motore.py | 1 | implemented | codec |
| rz.data.motore_stato_pr | motore-stato-pr | StatoPR | ryzhuk_os/contracts/motore.py | 1 | implemented | codec |
| rz.data.motore_esito_ci | motore-esito-ci | EsitoCI | ryzhuk_os/contracts/motore.py | 1 | implemented | codec |
| rz.data.motore_revisione | motore-revisione | Revisione | ryzhuk_os/contracts/motore.py | 1 | implemented | codec |
| rz.data.motore_proposta_miglioramento | motore-proposta-miglioramento | PropostaMiglioramento | ryzhuk_os/contracts/motore.py | 1 | implemented | codec |
| rz.data.motore_dichiarazione | motore-dichiarazione | Dichiarazione | ryzhuk_os/contracts/motore.py | 1 | implemented | codec (plugin del motore, `motore/protocollo.py`) |
| rz.data.motore_esito | motore-esito | Esito | ryzhuk_os/contracts/motore.py | 1 | implemented | codec (plugin del motore, `motore/protocollo.py`) |
| rz.data.project_phase | project-phase | ProjectPhaseState | ryzhuk_os/contracts/project.py | 1 | implemented | codec, `campi`; fasi in ordine (`check_phase_step`), tre ok del capo legati all'impronta (`approval_digest`); nel payload dei checkpoint della radice; fuori da `contracts/__init__.py` (S19) |
| rz.data.environment | environment | Environment | ryzhuk_os/contracts/environment.py | 1 | implemented | codec, `campi` (tabella `ENV_TRANSITIONS`, `check_transition`); fuori da `contracts/__init__.py` (AS0) |
| rz.data.agent_session | agent-session | AgentSession | ryzhuk_os/contracts/agent_session.py | 1 | implemented | codec, `campi` (tabella `SESSION_TRANSITIONS`); costo in euro (AS0) |
| rz.data.manager_decision | manager-decision | ManagerDecision | ryzhuk_os/contracts/manager_decision.py | 1 | implemented | codec, `campi`; regole R1-R8 del gestore (AS0) |
| rz.data.external_agent_run | external-agent-run | ExternalAgentRun | ryzhuk_os/contracts/external_agent.py | 1 | implemented | codec, `campi`; regole dell'abbonamento, del contatore e della riserva in cloud; `secret_variable`, `is_excluded` per il driver S16b; fuori da `contracts/__init__.py` (S16a) |
| rz.data.project_card | project-card | ProjectCard | ryzhuk_os/contracts/project_card.py | 1 | implemented | codec, `campi`, `project_rules`; `remoteUrl` solo `https://github.com/...`, `workBranch` diverso da `defaultBranch`, `argv` lista; `ProjectRecipe` annidato; fuori da `contracts/__init__.py` (PG1) |
| rz.data.project_rules_choice | project-rules-choice | ProjectRulesChoice | ryzhuk_os/contracts/project_rules.py | 1 | implemented | codec, `campi`; somma dei byte ≤ 32 KiB, percorsi relativi senza `..`, `keptItems` solo con `partial`; `RuleSource` annidato; fuori da `contracts/__init__.py` (PG1) |
| rz.data.localization_candidate | localization-candidate | LocalizationCandidate | ryzhuk_os/contracts/localization.py | 1 | implemented | codec, `campi`; percorso relativo, `lineStart ≤ lineEnd` (0/0 = file intero); fuori da `contracts/__init__.py` (PG1) |
| rz.data.localization_result | localization-result | LocalizationResult | ryzhuk_os/contracts/localization.py | 1 | implemented | codec, `campi`; livello 0-3, ≤ 10 candidati, `costUsd` (valuta del Governor) assente al livello 0; fuori da `contracts/__init__.py` (PG1) |
| rz.data.github_action_request | github-action-request | GitHubActionRequest | ryzhuk_os/contracts/github_action.py | 1 | implemented | codec, `campi`, `approval_digest` (`stateHash` = `sha256_jcs` degli altri campi); niente `force`; fuori da `contracts/__init__.py` (PG1) |
| rz.data.connection_node | connection-node | ConnectionNode | ryzhuk_os/contracts/connection_map.py | 1 | implemented | codec, `campi`; `domain` (eTLD+1) solo per `unknown-<n>`; schema `connection-map.schema.json`; fuori da `contracts/__init__.py` (MC0) |
| rz.data.connection_edge | connection-edge | ConnectionEdge | ryzhuk_os/contracts/connection_map.py | 1 | implemented | codec, `campi`; solo numeri e id; finestra di 15 min; schema `connection-map.schema.json`; fuori da `contracts/__init__.py` (MC0) |
| rz.data.connection_chain | connection-chain | ConnectionChain | ryzhuk_os/contracts/connection_map.py | 1 | implemented | codec, `campi`; legame reale fra due nodi; schema `connection-map.schema.json`; fuori da `contracts/__init__.py` (MC0) |
| rz.data.connection_graph | connection-graph | ConnectionGraph | ryzhuk_os/contracts/connection_map.py | 1 | implemented | codec, `campi`; risposta di `GET /api/connessioni` (MC5); schema `connection-map.schema.json`; fuori da `contracts/__init__.py` (MC0) |
| rz.data.connection_detail | connection-detail | ConnectionDetail | ryzhuk_os/contracts/connection_map.py | 1 | implemented | codec, `campi`; descrizioni fisse, `errors` per `ERROR_KINDS`, mai testo libero; schema `connection-map.schema.json`; fuori da `contracts/__init__.py` (MC0) |
| rz.data.connection_series | connection-series | ConnectionSeries | ryzhuk_os/contracts/connection_map.py | 1 | implemented | codec, `campi`; secchi `minute`/`hour`; `ConnectionPoint` annidato; schema `connection-map.schema.json`; fuori da `contracts/__init__.py` (MC0) |
| rz.data.connection_tick | connection-tick | ConnectionTick | ryzhuk_os/contracts/connection_map.py | 1 | implemented | codec, `campi`; evento `connections.tick`: solo numeri e id, chiavi in più rifiutate anche in lettura; schema `connection-map.schema.json`; fuori da `contracts/__init__.py` (MC0) |

Totale: **49 contratti** — 49 entry in `_REGISTRY`, 49 ID distinti (46 chiamate
`register_contract` esplicite su `ryzhuk_os/contracts/` più i 3 tipi registrati dal
ciclo `for _cls in (...)` di `model_management.py`: `capability-profile`,
`model-descriptor`, `model-transition-event`). Nuovi del 27/09: `pricing-calendar`,
`cost-ledger-entry`, `cost-estimate` (T-006, `contracts/costs.py`); `code-piece`,
`code-piece-usage` (T-009, `contracts/code_memory.py`); `scheduled-job`,
`scheduled-job-rescheduled` (T-007, `contracts/schedule.py`); `behavior-profile`,
`resolved-profile`, `behavior-audit` (T-008, `contracts/behavior.py`); `routing-decision`
(T-012, `contracts/routing.py`). Nuovi del 09/12: `cost-reservation`, `cost-settlement`
(S01 «Plancia della squadra», porta unica dei costi, `contracts/costs.py`); `squad`
(S03, `contracts/squad.py`); `bridge-request`, `bridge-response` (S05, `contracts/bridge.py`);
`board-post` (S12, `contracts/channel.py`). Nuovi dell'11/12: i 12 tipi `motore-*`
(MZ0a, `contracts/motore.py`, versione intera `1`; il modulo non entra in `contracts/__init__.py`
e si carica con `scripts/verify_contract_registry.py`); `environment`, `agent-session`,
`manager-decision` (AS0, ambienti e sessioni, versione intera `1`, anch'essi fuori da `contracts/__init__.py`).
Il totale sopra e' storico: al 09/12, con S12, `python -m scripts.verify_contract_registry`
conta 69/69 contratti fra registro e runtime (il numero vero lo da' sempre lo script).

Nota sugli eventi: in questo repository gli envelope evento registrati sono
`rz.event.domain_event`, `rz.event.experience_event` e, da T-007,
`rz.event.scheduled_job_rescheduled` (un evento di dominio specifico, non un
envelope generico); il registro dell'ecosistema usa `rz.event.envelope` per lo
stesso `EventEnvelope`. La riconciliazione dei due nomi è una decisione del
Director e non viene presa qui.
Produttore di `rz.event.scheduled_job_rescheduled` (G1b): `schedule.py`, ramo di
riprogrammazione in `_recompute_one`, sul bus interno della plancia (nessuna uscita di rete).

## 3. Componenti non registrate come contratto

Presenti nel codice ma **fuori** dal registro `register_contract` (nessuna riga nella
sezione 2, per non inventare contratti inesistenti):

| Componente | File | Ruolo |
|---|---|---|
| `ContractRepository` | ryzhuk_os/contract_store.py | persistenza (`contract_records`) con concorrenza ottimistica |
| `CapabilityRegistry` | ryzhuk_os/capability_registry.py | registro capability sugli schemi di `schemas/` |
| `UnknownContractType`, `UnsupportedSchemaVersion` | ryzhuk_os/contracts/codec.py | errori di codifica, non contratti |
| `ContractError`, `ContractValidationError`, `ContractConflict` | ryzhuk_os/contracts/common.py | errori di validazione, non contratti |
| `Budget`, `RiskLevel`, `Office`, `ComputeResources`, `DesktopTarget`, `WindowNode`, `ScopedFrame`, `RiskDecision` | contracts/work_order.py, compute.py, desktop_actions.py, observation.py | dataclass di supporto (nidificate nei contratti), non registrate |
| `SquadEventGate` | ryzhuk_os/event_buffer.py | controllo degli eventi della squadra in `publish` sullo schema solo-schema `rz.event.squad_event` (S13) |
| `LayoutProfile` | ryzhuk_os/cognitive_shell.py | usa `register_contract` **fuori** da `ryzhuk_os/contracts/`: perimetro escluso dal criterio T-004 |

## 4. Riproduzione della verifica

```powershell
# controllo di completezza: esce 1 se manca una rotta o un tipo, o se un ID è fuori formato
.\.venv\Scripts\python.exe -m scripts.verify_contract_registry

# 36 entry del registro runtime
.\.venv\Scripts\python.exe -c "import importlib; from ryzhuk_os.contracts import codec; \
[importlib.import_module('ryzhuk_os.contracts.'+m) for m in ('artifacts','cognitive','compute',\
'desktop_actions','dogfood','event_envelope','events','graph','handoff','improvement',\
'model_management','models','observation','research','security','tools','work_order','workflow')]; \
print(len(codec._REGISTRY))"

# 218 decoratori @route, 190 path distinti
Select-String -Path ryzhuk_os\server.py -Pattern '@route\("([A-Z]+)",\s*"(/api/[^"]*)"'
```

## Allineamento inventario dopo integrazione backup — 2026-12-07

Le righe attestano presenza nel codice e registrazione, non utilizzo end-to-end degli adapter.

| rz.data.access_grant | ryzhuk.access.grant | AccessGrant | ryzhuk_os/contracts/control_plane.py | 1.0 | implemented | inventario |
| rz.event.agent_event | ryzhuk.agent.event | AgentEvent | ryzhuk_os/contracts/control_plane.py | 1.0 | implemented | inventario |
| rz.data.agent_identity | ryzhuk.agent.identity | AgentIdentity | ryzhuk_os/contracts/control_plane.py | 1.0 | implemented | inventario |
| rz.data.capability_request | ryzhuk.capability.request | CapabilityRequest | ryzhuk_os/contracts/control_plane.py | 1.0 | implemented | inventario |
| rz.data.correction_request | ryzhuk.correction.request | CorrectionRequest | ryzhuk_os/contracts/control_plane.py | 1.0 | implemented | inventario |
| rz.data.development_evidence | ryzhuk.development.evidence | EvidenceRef | ryzhuk_os/contracts/development.py | 1.0 | implemented | inventario |
| rz.data.development_failure | ryzhuk.development.failure | StructuredFailure | ryzhuk_os/contracts/development.py | 1.0 | implemented | inventario |
| rz.data.development_result | ryzhuk.development.result | DevelopmentResult | ryzhuk_os/contracts/development.py | 1.0 | implemented | inventario |
| rz.data.peer_capability | ryzhuk.peer.capability | PeerCapability | ryzhuk_os/contracts/peer.py | 1.0 | implemented | inventario |
| rz.data.peer_card | ryzhuk.peer.card | PeerCard | ryzhuk_os/contracts/peer.py | 1.0 | implemented | inventario |
| rz.data.peer_envelope | ryzhuk.peer.envelope | PeerEnvelope | ryzhuk_os/contracts/transport.py | 1.0 | implemented | inventario |
| rz.data.peer_identity | ryzhuk.peer.identity | PeerIdentity | ryzhuk_os/contracts/peer.py | 1.0 | implemented | inventario |
| rz.data.peer_pairing | ryzhuk.peer.pairing | PairingRecord | ryzhuk_os/contracts/transport.py | 1.0 | implemented | inventario |
| rz.data.verification_outcome | ryzhuk.verification.outcome | VerificationOutcome | ryzhuk_os/contracts/control_plane.py | 1.0 | implemented | inventario |
| rz.api.director_messages | GET | /api/director/messages | owner/internal | implemented | inventario |
| rz.api.director_say | POST | /api/director/say | owner/internal | implemented | inventario |
| rz.api.integrations | GET | /api/integrations | owner/internal | implemented | inventario |
| rz.api.marketplace_approve | POST | /api/marketplace/approve | owner/internal | implemented | inventario |
| rz.api.marketplace_check_updates | GET | /api/marketplace/check-updates | owner/internal | implemented | inventario |
| rz.api.marketplace_disable | POST | /api/marketplace/disable | owner/internal | implemented | inventario |
| rz.api.marketplace_discover | POST | /api/marketplace/discover | owner/internal | implemented | inventario |
| rz.api.marketplace_discover_online | GET | /api/marketplace/discover-online | owner/internal | implemented | inventario |
| rz.api.marketplace_install | POST | /api/marketplace/install | owner/internal | implemented | inventario |
| rz.api.marketplace_packages | GET | /api/marketplace/packages | owner/internal | implemented | inventario |
| rz.api.marketplace_preflight | POST | /api/marketplace/preflight | owner/internal | implemented | inventario |
| rz.api.marketplace_update | POST | /api/marketplace/update | owner/internal | implemented | inventario |
| rz.api.marketplace_verify | POST | /api/marketplace/verify | owner/internal | implemented | inventario |
| rz.api.model_lab_compute_plan | POST | /api/model-lab/compute-plan | owner/internal | implemented | inventario |
| rz.api.model_lab_release_candidate | POST | /api/model-lab/release-candidate | owner/internal | implemented | inventario |
| rz.api.operating_execute | POST | /api/operating/execute | owner/internal | implemented | inventario |
| rz.api.operating_health | GET | /api/operating/health | owner/internal | implemented | inventario |
| rz.api.operating_observability | GET | /api/operating/observability | owner/internal | implemented | inventario |
| rz.api.operating_work_orders_prepare | POST | /api/operating/work-orders/([^/]+)/prepare | owner/internal | implemented | inventario |
| rz.api.organization | GET | /api/organization | owner/internal | implemented | inventario |
| rz.api.organization_director | PATCH | /api/organization/director | owner/internal | implemented | inventario |
| rz.api.rooms_a_f0_9_leader | PATCH | /api/rooms/([a-f0-9]+)/leader | owner/internal | implemented | inventario |
