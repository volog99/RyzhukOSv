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

## Fase 16 - Model Gateway multi-provider

- [x] ProviderSpec e PROVIDERS (OpenAI, Anthropic, Google, DeepSeek, OpenRouter + compatibili + Ollama locale) (70aa5bf).
- [x] Catalogo della rosa iniziale 9.2 con nomi concreti, lifecycle e fasce di costo (70aa5bf).
- [x] Gateway: chiavi opzionali, health check offline, selectable (preview solo con opt-in, deprecati fuori), fallback chain (70aa5bf).
- [x] Trasparenza 9.1: describe_run e missing_transparency_fields; niente etichette da sole (70aa5bf).
- [x] Guardia leaked_secrets per payload senza chiavi (3d3a5c8).
- Verifica: 20 test gateway OK, mypy pulito, ruff pulito.

## Fase 17 - Routing qualita/costo

- [x] RouteRequest/FreePolicy: free_only, prefer_free, paid_only, specific_free, free_router_low_risk (6aaf934).
- [x] route(): ordine economico, budget e tetto di prezzo senza spese silenziose, provider diversi per la review (6aaf934).
- [x] Allineamento delle capability del catalogo agli alias di review e sicurezza (f003434).
- Verifica: 17 test routing OK, mypy pulito, ruff pulito.

## Fase 18 - Capability Registry e tool sandbox

- [x] ToolManifest 10.2 con rete deny-by-default, side effect, timeout, rate limit, rischio (951d571).
- [x] Classi di tool 10.1 e quarantena di default; aggiornamento torna in quarantena (951d571).
- [x] Consenso per rete/segreti/side effect, dry-run e lease CapabilityLease per invocazione (951d571).
- Verifica: 16 test OK, mypy pulito, ruff pulito.

## Fase 19 - Pipeline Artifact/Evidence

- [x] checksum sha256, verify, fingerprint canonico (cafddd3).
- [x] record versionato con catena di provenienza; evidenza ancorata allo stesso checksum (cafddd3).
- [x] Flusso di approvazione draft->reviewed->approved e firma di release = checksum (cafddd3).
- Verifica: 11 test OK, mypy pulito, ruff pulito.

## Fase 20 - Control Center e osservabilita

- [x] HealthReport: indice di salute, missioni, errori, blocchi, revisioni, modelli, costi (1a987c9).
- [x] Lettura dello stato autorevole dal repository; audit trail dagli eventi di dominio (1a987c9).
- [x] from_store: la ripresa dopo crash e una lettura, non una ricostruzione (1a987c9).
- Verifica: 6 test OK (inclusa ripresa dopo riavvio su SQLite), mypy pulito, ruff pulito.

## Fase 21 - Sicurezza e privacy

- [x] KillSwitch multi-scope (global/project/agent/provider/tool) fail-closed (2f810c1).
- [x] Conferma umana per deploy/pagamento/dominio/cancellazione/privilegi (2f810c1).
- [x] DLP prima di invio ed export; autorizzazione fail-closed PolicyDecision (2f810c1).
- [x] Il Governor non puo toccare policy fondamentali, verifier, ledger o autonomia (2f810c1).
- Verifica: 12 test OK, mypy pulito, ruff pulito.

## Fase 22 - Integrazione strumenti utente

- [x] EditEngine: anteprima senza scrittura, backup, undo, confine al root del progetto (ac91d08).
- [x] Approvazione esplicita per cancellazioni ed esecuzioni rischiose (ac91d08).
- Verifica: 9 test OK, mypy pulito, ruff pulito.

## Fase 23 - Qualita web end-to-end

- [x] Gate deterministico: segreti, dipendenze, accessibilita, CWV, sicurezza, staging, rollback (a79538f).
- [x] Budget Core Web Vitals e rollback obbligatorio per rischio alto/critico (a79538f).
- Verifica: 9 test OK, mypy pulito, ruff pulito.

## Fase 24 - Documentazione e onboarding

- [x] onboarding.py: checklist provider, chiavi, uffici e troubleshooting (a231c1f).
- [x] docs/ONBOARDING.md: configurazione provider, chiavi locali, quattro uffici, risoluzione problemi, formazione (a231c1f).
- Verifica: 5 test OK, mypy pulito, ruff pulito.

## Fase 25 - Hardening e release

- [x] release_ready: checklist che lega gate di qualita, errori, kill switch, segreti e versione (e2cc5bf).
- [x] Scenari con e senza provider; migrazione e concorrenza gia coperti dai test del repository (e2cc5bf).
- Verifica: 8 test OK, mypy 81 file pulito, ruff pulito.

## Incremento 2 - Durable Workflow (specifica §5.3, §8, §14)

- [x] Contratti WorkflowTransition, WorkflowCheckpoint, CompensationRecord + CompensationState (6692efa).
- [x] Macchina a stati WorkOrderStatus, classificazione errori (transient/permanent) e RetryPolicy con backoff+jitter (e097d1f).
- [x] WorkflowStore SQLite (checkpoint, transizioni, compensazioni, coda con priorita', dead-letter) con optimistic concurrency e dedup idempotency key (53252e2).
- [x] WorkflowEngine (applica transizioni via eventi con policy/evidenze, compensazione, replay) e Store.workflow_store (53252e2).
- [x] Recupero da crash dimostrato: il workflow riprende dall'ultimo checkpoint dopo la riapertura dello store (53252e2).
- Verifica: 24 test test_durable OK; 70 test mirati (contratti+store+engine+collaboration+control_center) OK; ruff/mypy/format puliti.

### Note residue Incremento 2

- `Store.workflow_store` e il nuovo attributo; il metodo legacy `Store.workflows()` resta intatto per i flussi a grafo esistenti.
- Timeout/heartbeat: presenti come colonna `heartbeat_at` e `stale_items()`; il circuit breaker per provider/tool resta nel gateway/routing esistenti.

## Incremento 3 - Company Blueprint (§6)

- [x] Gia coperto da Fase 14-15: OfficeProfile con Direzione e quattro uffici (ruoli §6.1-6.5), GOVERNOR_ROLES (§6.6), specialists_for su richiesta e configurazione senza chiavi (Fase 16).
- Verifica: 32 test uffici+governor OK (fase 14-15 precedenti), nessuna lacuna rilevata.

## Incremento 4 - Model Gateway (§9, §14)

- [x] Gia coperto da Fase 16-17 (ProviderSpec/PROVIDERS, routing qualita/costo, trasparenza 9.1).
- [x] Circuit breaker per provider e tool: agenthub/resilience.py (CircuitBreaker + CircuitRegistry, closed/open/half-open) (2bcf946).
- Verifica: 7 test resilience OK; 37 test gateway+routing OK; ruff/mypy puliti.

## Incremento 5 - Secure Tool Runtime (§10, §13)

- [x] Gia coperto da Fase 18-19 (ToolManifest 10.2, quarantine, lease, sandbox, provenance).
- [x] Worktree per task: agenthub/worktree.py (confinamento percorso, capacita' minime, rete deny-by-default, destroy) (f7cff56).
- Verifica: 6 test worktree OK; 27 test capability+provenance OK; ruff/mypy puliti.

## Incremento 6 - Control Center (§15)

- [x] Gia coperto da Fase 20: HealthReport (indice di salute, missioni, errori, blocchi, revisioni, modelli, costi) e snapshot con audit trail.
- Verifica: 6 test control_center OK; nessuna lacuna rilevata.

## Incremento 7 - RyzhukOS Governor (§6.6, §8.1-8.2, §12)

- [x] Gia coperto da Fase 11-13: ImprovementProposal/ResearchCandidate/ExperimentRecord, ciclo a stadi e autonomia G0-G4.
- [x] System Knowledge Graph: agenthub/contracts/graph.py (KnowledgeNode/KnowledgeEdge) + agenthub/knowledge_graph.py (KnowledgeGraph SQLite) + Store.knowledge_graph (4643cb6).
- [x] Observer Mode / Adaptive Governance: agenthub/governor_control.py (GovernorMode, downgrade a OBSERVER senza telemetria/ledger/verifier) (4643cb6).
- [x] Outcome Monitor: assess_outcome (confirm/suspend/rollback sulle soglie) (4643cb6).
- Verifica: 15 test (graph+knowledge_graph+governor_control) OK; ruff/mypy puliti.

## Incremento 8 - Dogfooding RyzhukAI.net (§17, criterio 12)

- [x] Meccanismi offline (agenthub/dogfooding.py): branch dedicati (protetti main/master/production), reviewer indipendente, staging, metriche prima/dopo e approvazione distinta dall'autore (4c15aa1).
- Verifica: 8 test dogfooding OK; ruff/mypy puliti. L'accesso al repository remoto resta un adapter esterno (nessuna rete).

## Incremento 9 - Cloud Bridge (§13)

- [x] Interfacce opzionali local-first (agenthub/cloud_bridge.py): CloudBridgeConfig (disattivato per default), WorkloadIdentity con token brevi, protocolli CloudQueue/SecretStore, event_parity (d9b61d7).
- Verifica: 5 test cloud_bridge OK; ruff/mypy puliti. Nessuna dipendenza cloud/ORM/broker aggiunta.

## Cablaggio runtime (passo 2)

- [x] Circuit breaker -> Gateway: `Gateway(breakers=...)`, `available_providers()` esclude i provider col breaker aperto, `health()` riporta `breakerOpen` (e10c861).
- [x] Circuit breaker -> CapabilityRegistry: `record_tool_failure/success`, `breaker_open()` e `lease_for()` rifiuta (fail-closed) i tool col breaker aperto (e10c861).
- [x] Knowledge graph -> Governor: `Governor(knowledge_graph=...)` registra nodi proposal/work-order e l'arco `planned_by` nel System Knowledge Graph (e10c861).
- [x] Worktree -> EditEngine: `confined_path()` condiviso (fix del bug del prefisso ambiguo) usato da Worktree e dall'editor utente (e10c861).
- [x] Eventi: ogni transizione del workflow emette `ryzhukos.workflow.transitioned.v1` (EventEnvelope versionato) in `domain_events`, leggibili via `WorkflowStore.events()` (4750550).
- Verifica: 6 test test_runtime_integration + 25 test test_durable OK; 68 test mirati (gateway/capability/governor/user_tools/worktree) OK; ruff/mypy/format puliti (93 file).

## Colmatura gap §17 e problemi residui (passo 3)

- [x] Criterio 16 (ZDR): `CatalogEntry.zdr` + `RouteRequest.zdr_required` + filtro fail-closed in `route()`; `openrouter/free` non conforme rifiutato (fc5a413).
- [x] Criteri 17/20/21/27 (Governor): `detect_degradation`, `compare_baseline` (governor_control) + dedup proposte per objective (governor) (abb2702).
- [x] Criteri 4/14/24/25 (trasparenza/routing): `describe_run` con `actualModelId`, `route_review` (provider diverso), `ControlCenter.artifact_breakdown` (7709ad3).
- [x] Criterio 19 (sandbox): `wrap(..., strict=True)` fail-closed senza Docker (`SandboxUnavailable`) (47897fc).
- [x] Criterio 13 (catalogo): `catalog_sync.py` (entry_from_models_api/sync_catalog) senza rete (47897fc).
- [x] Problema: ResourceWarning su connectors — chiusura esplicita degli stream nel `stop()` (9dc4102).
- Verifica: 158 test mirati OK; ruff/mypy/format puliti (94 file).

### Note residue (non bloccanti)
- Criteri 12 e 13 end-to-end (rete/repo reale `ryzhukai.net`, sync HTTP OpenRouter) restano fuori scope per il vincolo "nessuna rete/credenziali": sono presenti le interfacce e i meccanismi offline.
- Regole ruff `B/UP/SIM` (94 violazioni, solo stile): rinviate di proposito per non introdurre diff non verificabili; il quality gate le seleziona solo E/F/W/I.

### Sessione plancia Organizzazione (2026-09-22, parte 2)

Difetti segnalati dall'utente e correzioni:

- **Pannelli che non si aprivano**: i pannelli nuovi erano finiti *dentro* `modelsPanel` (graffa di chiusura spostata) -> `ReferenceError: modelliAiPanel is not defined` in `montaPagina`. Corretto e verificato in browser su tutte le pagine (d29be80).
- **Uffici non rispecchiavano il progetto**: ora ogni ufficio mostra i **ruoli** e per ognuno la **tendina del modello AI** (48 ruoli). «salva» crea/aggiorna l'agente del ruolo, quindi l'ufficio diventa operativo. Backend: `dashboard.staffing()`, `GET /api/offices/staffing`, `POST /api/offices/staff` (d29be80).
- **Governor incomprensibile**: riscritto in 5 sezioni spiegate + `POST /api/governor/propose` (G1 auto-autorizza, G4 richiede un umano) (03754f9).
- **Terminale**: i gestori del WebSocket scrivevano su un xterm gia' distrutto e `montaPagina` svuotava `#sheet` senza smontarlo (pageerror `dimensions`/`write`). Corretto in `openModal`, `disposeTerminal`, `sgancia`, `pagehide` + 4 test di regressione (fa3a565).

Nuovi pannelli e collegamento dei moduli finora isolati (1c407aa):

- **Strumenti** (`org/strumenti`): `ToolCatalog` sopra `CapabilityRegistry` + contratti `tool-manifest`; 10 manifest di base seminati; promozione/quarantena, stato e reset del circuit breaker. Route: `GET /api/tools`, `POST /api/tools/register`, `POST /api/tools/class`, `POST /api/tools/breaker-reset`.
- **Sicurezza** (`org/sicurezza`): `SecurityState` sopra `KillSwitch` + contratto `kill-switch-state`, **persistente** (sopravvive al riavvio); DLP senza memoria. Route: `GET /api/security`, `POST /api/security/killswitch`, `POST /api/security/dlp`.
- **Dogfooding** (`org/dogfooding`): `DogfoodStore` sopra le regole di `dogfooding.py` + contratto `dogfood-change`; ciclo completo `proposed -> branched -> reviewed -> staged -> measured -> approved`, con rifiuto dei passi fuori ordine e del reviewer uguale all'autore. Route: `GET /api/dogfood`, `POST /api/dogfood/create`, `POST /api/dogfood/step`. Aggiunta `create_branch()`.
- Wiring: `store.tools/security/dogfood`; 41 pagine totali (erano 38).
- Verifica: **1016 test OK (1 skipped)**; ruff/format/mypy puliti; browser reale senza pageerror; kill switch verificato persistente anche riaprendo lo Store.

### Circuit breaker persistente (2026-09-22, parte 3)

Su richiesta: lo stato del breaker non si azzera piu' al riavvio.

- Nuovo contratto `breaker-state` (`BreakerStateRecord`): stato, fallimenti e **tempo che resta**, non un istante assoluto. Un valore di `time.monotonic` non significa piu' niente dopo un riavvio, un tempo che resta si': `CircuitRegistry.snapshot()`/`restore()` ancorano il residuo all'orologio attuale.
- `CapabilityRegistry.call(name, fn)` e `ToolCatalog.call/record_failure/record_success`: il percorso reale di esecuzione di un tool passa dal breaker e salva l'esito. Route `POST /api/tools/breaker`; il pannello mostra stato, fallimenti e secondi residui.
- Difetto trovato dai test e corretto: ripristinare lo stato salvato a **ogni** lettura ri-ancorava il tempo residuo a «adesso», quindi un breaker aperto non sarebbe mai scaduto. Ora il ripristino avviene una volta per processo (`_restored`), poi il tempo scorre in memoria.
- `CapabilityRegistry` accetta `clock`/`failure_threshold`/`recovery_timeout` iniettabili (test del tempo di recupero senza attese).
- Verifica: 21 test dedicati (inclusi riavvio con breaker aperto, stato half_open ripristinato, tentativo rifiutato senza eseguire il tool, successo che chiude e viene salvato); 71 test nel perimetro OK; browser reale: 5 fallimenti -> breaker aperto e mostrato, azzeramento dal pannello persistito, 0 pageerror.
