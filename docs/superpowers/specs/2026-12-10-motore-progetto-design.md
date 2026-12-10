# Motore del progetto dalla A alla Z — spec madre di design (10/12/2026)

Stato: **approvata dal capo il 10/12/2026 con le risposte della sezione 8** (fase 3 del flusso, solo documenti). Spec madre: le funzioni grosse diventano spec
figli (sezione 9), ognuno con le sue domande e il suo ok.
Costruito sopra due spec, che qui si citano e non si ripetono:
- Progetti, approvato il 09/12/2026: `docs/superpowers/specs/2026-12-09-progetti-design.md` (PG0…PG10, `gh` in PG10);
- Ambienti e sessioni, PR #50 in correzione (`origin/spec-ambienti-sessioni`, tappe AS0…AS8): ambienti, sessioni,
  pausa e Gestore automatico sono suoi.
Riuso: `docs/riuso/motore-progetto.md`. Codice letto a `main` = `282aa98`; ogni `file:riga` è stato cercato con grep su
quel commit. Ciò che non ho potuto verificare è scritto «non verificato».

## 1. Scopo

Richieste del capo (10/12/2026, verbatim):
- «Carlo secondo te che funzionalità mancano per riuscire a fare eseguire e gestire ogni fase del lavoro di un progetto
  dalla A alla Z. Senza interruzioni se non per domande di preferenza o per mancanza di informazioni»
- «Progetta ogni funzione necessaria per avere un software all'avanguardia. Ricorda che RyzhukOS sarà continuamente in
  aggiornamento per migliorarsi sempre quindi lavora in modo che sia comodo da implementare e fare modifiche»

**Cosa esiste.** Il processo di oggi (sei fasi di `AGENTS.md`, `docs/ottimizzazione/processo-di-lavoro.md`, `regia.md`)
è eseguito da una sessione di Claude Code con script bash (`scripts/commit.sh`, `unisci-tappa.sh`, `attendi-ci.sh`,
`controlli_pr.py`) e hook (`.claude/hooks/bash_guard.py`, `ask_guard.py`, `stop_guard.py`). Il prodotto ha già i mattoni
(stati, coda durevole, gate, registro, catalogo errori: sezione 3) ma nessun pezzo li lega in un progetto.

**Cosa manca (in una riga).** Un nucleo che porti un progetto da «idea» a «chiuso» da solo, fermandosi solo per due
tipi di domanda, e che si possa ampliare una funzione alla volta.

**Vale la pena?** Sì per l'uso personale, con un'avvertenza onesta: esistono prodotti simili (spec-kit per la catena
spec-piano-task, OpenHands per l'esecuzione, Vibe Kanban per task e worktree: `docs/riuso/motore-progetto.md`), ma nessuno
ha il triage delle domande, il profilo che impara, né i nostri permessi, vault e registro. Il valore vero è quel
triage; il resto è collegare cose che esistono. Rischio principale: costruire tutto prima di provarlo su un progetto
vero. Per questo l'MVP (sezione 6) è il percorso più corto.

**Ordine di lettura.** Sezione 2 architettura, 3 catalogo, 4 permessi, 5 test, 6 tappe, 7 criteri, 8 domande.

## 2. Architettura per l'aggiornamento continuo

### 2.1 Nucleo piccolo e stabile

Il nucleo è l'unica parte che si cambia di rado: una macchina a stati del progetto sopra `durable.py` e
`WorkOrderStatus`, **senza stati nuovi ma con transizioni nuove** (sotto, «Ritorni»).
- Un **Progetto-run** è un `WorkOrder` (`work_orders.py:145`) che percorre la catena normativa (primi 16 valori di
  `WorkOrderStatus`, `contracts/work_order.py:41`; transizioni `durable.py:92`). Le **tappe** sono `WorkOrder` figli.
- Le fasi sono **dato**, non codice: `schemas/motore/fasi.json` (versionato) associa ogni fase a uno stato del progetto,
  alle uscite obbligatorie (artefatti) e al plugin che la esegue.

| Fase | Stato del Progetto-run | Uscita obbligatoria |
|---|---|---|
| idea e domande | `draft`, `clarified` (`waiting_input` se c'è una domanda al capo) | brief con domande chiuse |
| riuso | `scoped` | `docs/riuso/<nome>.md` (tabella con licenze) |
| spec | `risk_assessed` | spec con ok del capo |
| piano a tappe | `planned`, poi `approved` | piano con registro |
| esecuzione | `queued`, `running` (una per tappa figlia) | PR aperta per tappa |
| verifica e unione | `self_checked`, `independent_review`, `integration_review`, `release_candidate` | CI verde e revisione |
| rilascio | `human_approval`, `released` | `main` aggiornato |
| collaudo nel browser | `verified` | prove (tracce, schermate) |
| chiusura | `closed` | documenti, errori, retrospettiva |

Il passaggio avanti dallo stato `S` allo stato successivo lo permette solo `TRANSITIONS`; salti e ritorni fuori tabella
alzano errore (già così oggi). Se la tabella cambia, il test «fasi.json coerente con `TRANSITIONS`» (criterio 1) si
rompe prima del danno.

**Ritorni e riavvolgimento (scelta di Carlo).** Oggi `TRANSITIONS` non ha strade di ritorno: `waiting_input` si raggiunge
solo da `draft/clarified/scoped` (`durable.py:93-95`) ed esce solo verso `clarified/scoped` (`:122`); `risk_assessed` e
`planned` non hanno `rolled_back` (`:96-99`); `rolled_back` va solo a `planned/cancelled` (`:126`); `independent_review`
non può tornare a `running` (`:111`). Nessuno stato nuovo. Gli archi da aggiungere sono questi (con test), e ogni ritorno è
un dato in `fasi.json` (campo `ritorni`: da, a, condizione, tetto):
1. **Domanda a metà lavoro.** Archi di entrata nuovi: `risk_assessed|planned|running|independent_review → waiting_input`.
   Archi di ritorno, **uno per ogni stato da cui si può entrare**: `waiting_input → draft|clarified|scoped|risk_assessed|
   planned|running|independent_review`, più `waiting_input → cancelled`. `:122` diventa quindi
   `{draft, clarified, scoped, risk_assessed, planned, running, independent_review, cancelled}`. All'entrata il run salva
   `return_to`, lo stato da cui è entrato (campo opzionale di `WorkOrder`, `contracts/work_order.py:106`, scritto dentro la
   transizione da `WorkflowEngine.apply`, `durable.py:1004`; la classe è `WorkflowEngine`, `:980`, non `WorkflowStore`).
   **Guardia nel contratto** (`contracts/work_order.py`, funzione `uscita_waiting_input_ammessa(return_to, target)`),
   chiamata da `apply` prima di `can_transition` **e da `replay` (`:951`)**, che ricostruisce `return_to` dallo stato
   precedente all'entrata in `waiting_input`: da `waiting_input` si esce solo verso `return_to` o `cancelled`; la tabella
   da sola ammette sette uscite, la guardia ne lascia una. Punti aperti del giro 2, chiusi con grep su `main`: l'arco
   `waiting_input → draft` serve per le entrate da `draft`; nessun chiamante passa da `apply` verso `→ clarified/scoped`
   (solo `durable.py:122` li nomina), quindi restano in tabella soltanto come ritorni a `return_to`.
   **Chi scrive `waiting_input` oggi.** `update_from_mission_result` (`mission_contracts.py:47-53`) salva lo stato con
   `repository.save`, senza `apply`: niente `return_to` e nessun controllo di tabella. **A MZ0b lo si fa passare da
   `apply`** (anche il ramo `closed`), con un test che lo dimostra (`test_mission_result_passa_da_apply`: un risultato
   «waiting» salva `return_to`, e dopo di esso un'uscita diversa da `return_to` è rifiutata). A MZ0b si cambia anche
   `tests/test_durable.py:86`, che oggi afferma `running → waiting_input` vietato e diventa ammesso. Test di contratto:
   una pausa da `risk_assessed` seguita da `→ running` è rifiutata (criterio 1b).
2. **Revisione con difetti.** Arco nuovo `independent_review → running`, al massimo N giri (`motore.giri_revisione_max`, di
   base 2); poi decide il capo (domanda in `OwnerInbox`, la tappa resta ferma).
3. **Riavvolgimento** (cambio di una decisione, rifiuto di spec o di piano). `risk_assessed` e `planned` non hanno
   un'uscita verso un passo precedente, e `rejected` è terminale (`durable.py:96-99`, `:126`): serve un'estensione minima,
   **che non passa da `record_transition`** (`:586`, non controlla nulla). Si aggiunge in `durable.py`, accanto a
   `TRANSITIONS`, una tabella `RIAVVOLGIMENTI` (da uno stato fra `risk_assessed` e `release_candidate` a uno stato
   **precedente** della catena: `scoped`, `risk_assessed`, `planned`) e il metodo
   `WorkflowEngine.riavvolgi(order, a_stato, motivo, attore)`. Il metodo scrive un **evento dedicato** `rewound` (passo di
   destinazione e passi invalidati), dentro `atomic_step` e con la revisione controllata come `apply`. `apply` (`:1033`) e
   `replay` (`:951`) sono **estesi** per gestirlo: `replay` accetta `rewound` solo se la destinazione è in `RIAVVOLGIMENTI`
   per lo stato corrente, altrimenti «replay diverged»; così la ripresa di MZ4d ricostruisce lo stato giusto. Nello stesso
   passo i risultati dei passi successivi sono **invalidati** (checkpoint e `stage_runs` marcati `invalidato`, non
   cancellati) e il riavvolgimento scrive **una riga nel ledger** (`ledger.py:134`) con l'elenco dei passi invalidati in
   `evidence`. La forma esatta dell'evento nel registro delle transizioni si fissa a MZ0b (non verificata qui). Usi: spec
   rifiutata `risk_assessed → scoped` (si riscrive); piano rifiutato `planned → risk_assessed`; cambio di decisione →
   `risk_assessed`, e serve l'ok del capo prima di ripartire. Le tappe figlie già in corso non si riavvolgono: usano archi
   che esistono (`running → compensating → rolled_back → planned`, `durable.py:105,125-126`; `approved/queued → cancelled`).
   `rejected` resta per lo stop definitivo.
Un test per ciascun ritorno e per il riavvolgimento (criteri 1b e 1c).

**Chi muove l'approvazione.** Per una tappa figlia `human_approval -> released` lo muove la regia, solo con la decisione
`decidi_unione` verde, la revisione e il permesso `unione` (le tappe che toccano file protetti, sez. 3.6: ok del capo).
Per il Progetto-run, il capo approva il prodotto con le prove allegate: la regia tiene il run in `release_candidate`
finché le prove non ci sono, poi il capo muove `human_approval`; `verified` registra la conferma. Nell'MVP la prova è la CI
del progetto finto e l'allegato si fa a mano (il collaudo nel browser, MZ8, è fuori dall'MVP: sez. 6).

Persistenza: `WorkflowStore` (`durable.py:307`) tiene transizioni, coda, idempotenza (`transition_by_idempotency`:646),
compensazioni (`save_compensation`:664). Il nucleo aggiunge solo due tabelle nello `Store` (`projects_runs`,
`stage_runs`), con migrazione numerata (sezione 2.5).

### 2.2 Fasi e funzioni come plugin: registro interno

Scelta (decisa dal capo il 10/12/2026, domanda 1): **registro interno esplicito più plugin esterni subito, come librerie
Python scoperte con `importlib.metadata.entry_points`** (sez. 3.7).
- Interfaccia: un `typing.Protocol` `MotorePlugin` in `ryzhuk_os/motore/protocollo.py` (come `AgentExecutor` in
  `execution_engine.py:32`, stesso stile del progetto).
- Registro: `ryzhuk_os/motore/registro.py`, un dizionario `nome -> plugin` con `register()`, ordine e dipendenze dichiarate.
  Segue il modello già usato in `ToolCatalog.register` (`tool_catalog.py:422`) e `ConnectorRuntime.register_adapter`
  (`connector_runtime.py:48`).
- Plugin esterni: ogni pacchetto trovato dall'`entry_points` è codice eseguito; in un prodotto che tratta codice altrui
  come non fidato (Progetti, sez. 7) per questo (sicurezza, non licenza) un plugin nuovo resta «scoperto» finché il capo non
  lo approva. Non è usato oggi in `ryzhuk_os/` (grep: solo `importlib.metadata` per la versione, `cli.py:183`, `server.py:3019`).
- Perché non pluggy: sarebbe una dipendenza nuova per ciò che il registro fa in ~80 righe.
- `entry_points(group="ryzhuk_os.motore")` (con `group=` valido da Python 3.10) è **acceso** (decisione del capo,
  domanda 1): flag `motore_plugin_esterni` acceso di base, e ok del capo per ogni plugin nuovo (`skill_plugin_manager.py:56`
  ha già gli stati discover, verify, approve, install: si riusa quel percorso, adattato: `license_ok` non blocca, vedi 3.7). Dettagli e catalogo: sez. 3.7.

```
class MotorePlugin(Protocol):
    nome: str               # identificatore stabile, es. "fase.spec"
    versione_contratto: int # versione del contratto che il plugin parla
    ruolo: str              # "fase" | "controllo" | "adattatore" | "regola"
    def dichiara(self) -> Dichiarazione: ...   # ingressi, uscite, permessi, flag
    def esegui(self, ctx: Contesto) -> Esito: ...  # puro rispetto al nucleo: legge e scrive solo via ctx
```
`Contesto` è l'unica porta verso il resto, e ha **porte strette**, non lo `store` grezzo: `leggi_soglia`, `scrivi_esito`,
`chiedi_segreto` (via `StoreSecretBroker`), `gate`, `ledger` (solo scrittura), `inbox`, `clock`, `run_program`, `egress`.
Un plugin non può quindi chiamare `set_flag`, scrivere `setting` né leggere credenziali. Non importa i moduli autorevoli
(test: un plugin finto che usa `ctx.store` o `set_flag` fallisce, criterio 3). Così si aggiunge una funzione senza toccare gli interni degli altri (regola di
`AGENTS.md`) e nei test si sostituisce il `Contesto` con uno finto.

### 2.3 Contratti versionati

- Tipi in `ryzhuk_os/contracts/motore.py` (con test in `tests/contracts/`): `Fase`, `Tappa`, `Piano`, `Domanda`,
  `Preferenza`, `DecisioneAutomatica`, `StatoPR`, `EsitoCI`, `Revisione`, `PropostaMiglioramento`.
- Schemi JSON in `schemas/contracts/motore-*.schema.json` e dati in `schemas/motore/` (fasi, soglie, principi). Registro in
  `.cline/memory/contract-registry.md`, verificato da `scripts/verify_contract_registry.py`.
- Ogni tipo ha `schema_version` (intero). Regola di compatibilità: **si aggiungono campi opzionali, non si tolgono né si
  cambiano di significato**; chi legge ignora i campi che non conosce; un cambio incompatibile è un `schema_version`
  nuovo con una migrazione. Test di contratto per ogni plugin (criterio 3): dichiarazione valida, esito valido, nessun
  accesso fuori dal `Contesto`.

### 2.4 Configurazione: soglie e regole

Soglie e regole stanno fuori dal codice: valori predefiniti in `schemas/motore/soglie.default.json`, override del capo con
`permissions.setting` (`permissions.py:722`), come già fa il Governor (`cost_governor.py:217`, chiave
`governor.monthly_cap_eur`). Chiavi nuove con prefisso `motore.` (es. `motore.ora_decisione_minuti`,
`motore.giri_critica_max`, `motore.rossi_uguali_max`, `motore.minuti_senza_progresso`, `motore.turni_max_tappa` (L2, L4; la catena di ripiego non ha chiave `motore.`: si legge `provider.catena_ripiego` dello spec Provider-cloud, fonte unica), `motore.tetto_tappa_eur` = 1 per il tetto di 1 € per tappa, domanda 6). Le soglie sono del capo: nessun plugin le cambia da solo.

### 2.5 Flag, migrazioni, compatibilità

- **Flag.** `feature_flags.py` (`DEFAULTS` riga 15, `enabled`:36, `set_flag`:44, `reset`:52) ha già default spento,
  flag sconosciuto = spento, rollback con `reset`. Si aggiungono `motore_progetto` (nucleo) e un flag per funzione
  (`motore_triage`, `motore_git`, …). Ogni plugin dichiara il proprio flag; spento, il registro non lo esegue.
- **Migrazioni.** `Store._migrate` (`store.py:694`) sa solo aggiungere colonne, senza numero di versione (lo dice il suo
  docstring). Per il nucleo serve di più: nuovo `ryzhuk_os/migrazioni.py` (~100 righe), migrazioni numerate con `su()` e
  `giu()`, versione in `PRAGMA user_version`, ogni migrazione provata in avanti, indietro e di nuovo avanti (criterio 5).
  Nessuna libreria (né Alembic né altra): domanda 4, decisa; vedi 3.9.
- **Compatibilità tra versioni.** Il registro rifiuta un plugin con `versione_contratto` maggiore di quella del nucleo
  e avvisa per una minore (la legge se può). Un dato con `schema_version` più nuovo del programma si apre in sola
  lettura. Il ritorno indietro di una versione del programma è sicuro se le migrazioni hanno `giu()` e il flag della
  funzione si spegne (`reset`).

### 2.6 Come si aggiunge una funzione

Caso tipico: un nuovo controllo prima dell'unione (es. «nessun file sopra 1 MB»).

| Passo | File | Quanti |
|---|---|---|
| 1. Il plugin che implementa `MotorePlugin` | `ryzhuk_os/motore/plugin/<nome>.py` | 1 nuovo |
| 2. Una riga nel registro predefinito | `ryzhuk_os/motore/registro.py` (lista `PREDEFINITI`) | 1 modificato |
| 3. Il flag | `ryzhuk_os/feature_flags.py` (`DEFAULTS`) | 1 modificato |
| 4. Soglie, se servono | `schemas/motore/soglie.default.json` | 1 modificato |
| 5. Test di contratto e test del comportamento | `tests/motore/test_<nome>.py` | 1 nuovo |
| 6. Se cambia un tipo: contratto, schema, registro | `contracts/motore.py`, schema, `contract-registry.md` | 3 (solo in quel caso) |

Il criterio 6 controlla il **diff**: l'elenco ammesso di percorsi per «aggiunta plugin» è i file della tabella (5 senza
cambi di contratto; con un tipo nuovo anche contratto, schema e `contract-registry.md`). Se un'aggiunta richiede di toccare il nucleo o un altro plugin, è un difetto
del disegno e si apre una nota in `docs/ottimizzazione/errori.md`. Una funzione rimossa si spegne col flag e si cancella
da `PREDEFINITI` più il file: nessun altro modulo la nomina.

## 3. Catalogo delle funzioni

Priorità: **P0** = senza, il flusso non gira; **P1** = serve per «senza interruzioni» ma il flusso gira anche senza;
**P2** = migliora il motore stesso. Tutti i file:riga sono su `main` = `282aa98`. «Spec figlio»: sigla in sezione 9.

| ID | Funzione | Esiste già (file:riga) | Manca | Pri | Figlio |
|---|---|---|---|---|---|
| F1 | Nucleo: Progetto-run e tappe sugli stati | `WorkOrderStatus` `contracts/work_order.py:41`; `TRANSITIONS` `durable.py:92`; `WorkOrderEngine` `work_orders.py:145`; `WorkflowStore` `durable.py:307` | `fasi.json`, tabelle `projects_runs` e `stage_runs`, legame tappa-branch-PR-spec | P0 | MZ0a, MZ0b (qui) |
| F2 | Registro dei plugin, contratti, flag, migrazioni | `feature_flags.py:15`; `ToolCatalog.register` `tool_catalog.py:422`; `store.py:694` | `motore/protocollo.py`, `registro.py`, `migrazioni.py` | P0 | MZ0a, MZ0b (qui) |
| F3 | Fase idea e domande | `intake_from_request` `intake.py:54`; `waiting_input` `durable.py:122` | brief con domande chiuse e marcatori `[DA CHIARIRE]` (idea Spec Kit) | P0 | MZ1 |
| F4 | Triage: preferenza, tecnica, informazione mancante | `OwnerInbox` `owner_inbox.py:39`; nessun classificatore (grep) | classificatore e regola «chi risponde» (sez. 3.1) | P0 | MZ1 |
| F5 | Profilo delle preferenze che impara | `HierarchicalMemory` `hierarchical_memory.py:119`; `curate_candidates` `memory_curator.py:398`; nessun archivio delle preferenze (grep) | fatti datati con `valido_da`/`valido_fino`, previsione e misura (sez. 3.2) | P1 | MZ2 |
| F6 | Regola dell'ora: «deciso, da confermare» | `ScheduledJob` `contracts/schedule.py:35`; `InboxItem.expires_at` `owner_inbox.py:26`; regola scritta in `quaderno.md` (10/12) | scadenza, scelta della consigliata, etichetta e conferma (sez. 3.3) | P0 | MZ1 |
| F7 | Fase riuso | agente `.claude/agents/ricercatore-riuso.md`; `scripts/verifica_riuso.py`; `ProjectIntelligenceService` (spec Progetti) | uscita tipizzata (tabella con licenza), controllo automatico | P1 | MZ3 |
| F8 | Fase spec con principi fissi | `templates.render` `templates.py:37`; principi in `AGENTS.md` | `schemas/motore/principi.json`, sezioni obbligatorie, coerenza spec-piano, criteri nella forma «quando X, il sistema Y» | P0 | MZ3 |
| F9 | Piano a tappe con registro | `DependencyScheduler` `scheduler.py:40`; `DynamicWorkflow` `dynamic_workflow.py:48`; piani in `docs/superpowers/plans/` | modello `Piano`/`Tappa` (id, dipendenze, file toccati, stato, PR), registro generato | P0 | MZ3 |
| F10 | Forge unica (git, GitHub, locale, Gitea, Forgejo, GitLab, Bitbucket) senza shell, con lettura della CI | `run_program` `bridge_process.py:163`; `Worktree` `worktree.py:38` (solo cartella); `egress.outbound` `egress.py:559`; nessun `git`/`gh` nel codice (grep, spec Progetti PG4/PG10) | `motore/forge.py`: `Protocol Forge` unico e un adattatore per provider (sez. 3.8; GitHub e locale nell'MVP, gli altri dopo), `git worktree`, branch, commit, push, PR, lettura dei check | P0 | MZ4a-c |
| F11 | Esecuzione della tappa in ambiente e sessione | `ExecutionEngine` `execution_engine.py:61`; `LeadAgent.dispatch` `lead_agent.py:148`; ambienti e sessioni: spec AS | solo il collegamento: una tappa chiede un ambiente e una sessione e li riceve (porta `AmbienteSessioni`) | P0 | MZ5, AS4a-b |
| F12 | Ciclo di correzione con stop dopo 2 rossi uguali | `StructuredFailure` `contracts/development.py:90` (letto da inventario, non riaperto); regola `AGENTS.md` «Stop e prove» | impronta del rosso, contatore, stop e rapporto (sez. 3.4) | P0 | MZ5 |
| F13 | Verifica: CI, decisione di unione | `scripts/controlli_pr.py` (`esito`:56, `runs`:80, `expected`:25); `ReleaseGate.evaluate` `release_gate.py:33`; `quality_gate.evaluate` `quality_gate.py:31` | `decidi_unione(checks)` puro nel prodotto, N controlli attesi da configurazione | P0 | MZ4a-c |
| F14 | Revisore indipendente e critico fresco, con limite di giri | `assert_distinct_roles` `governor.py:100`; `requires_independent_review` `governor.py:95`; agenti `revisore-pr.md`, `critico-spec`; `MAX_GIRI = 3` in `agent_guard.py:43` (fuori repo) | `Revisione` tipizzata, sessione nuova a ogni giro, tetto 3, escalation al capo (sez. 3.5) | P1 | MZ6 |
| F15 | Unione | `scripts/unisci-tappa.sh`, `bash_guard.py` (regole d'oggi) | strumento `unisci` che non espone `--no-verify` né unione libera; permesso `unione` | P0 | MZ4a-c |
| F16 | Rilascio | `ReleasePlane.candidate`/`promote` `release_plane.py:66,85` | collegamento a `main`/tag del progetto e «fine pulita» (main = origin/main, nessun worktree) | P1 | MZ7 |
| F17 | Collaudo nel browser (Playwright) | `playwright` in `pyproject.toml:28` (extra `browser`), `THIRD_PARTY_NOTICES.md:53`; `scripts/run_browser_suite.py`; nessun uso in `ryzhuk_os/` (grep: solo `catalog.py:148`, `agent_orchestrator.py:367`) | scenari salvati, tracce e schermate come prove, confronto visivo, riparazione di test rotti | P1 | MZ8 |
| F18 | Chiusura: documenti, roadmap, errori, retrospettiva | `FailureCatalog` `failure_memory.py:231` (`parse_catalog`:155, `render_catalog`:208); `scripts/riunisci_errori.py`, `controlla_errori.py` | generatore dei documenti dallo store, registro errori con regola e controllo | P1 | MZ7 |
| F19 | Recupero delle missioni e ripresa dopo il riavvio | `DurableExecutionCoordinator.recover` `durable_execution.py:287`; `mission.resume` (funzione di modulo, `mission.py:878`); `ResumePacket` `long_running_runtime.py:97`; STATO: prove di ripresa che falliscono | ripresa del Progetto-run e delle tappe, nota di passaggio, test di riavvio | P0 | MZ4d, MZ5 |
| F20 | Spesa e limiti d'uso | `monthly_cap_eur` `cost_governor.py:217`; `Gate.over_budget` `gate.py:82`; `Store.spent_month` `store.py:1092`; `alerts.Budget` `alerts.py:163`; `limiti.py` (fuori repo) | tetto per progetto e per tappa, finestre d'uso, stop e ripresa al rientro | P0 | MZ5 |
| F21 | Osservabilità per il capo | `ControlTower` `control_tower.py:20`; `LeadAgent.tower` `lead_agent.py:230`; `snapshot` `server.py:429` | vista «dove siamo», domande aperte, spesa, decisioni automatiche | P1 | MZ9 |
| F22 | Guardie dei comandi vietati nel prodotto | hook `bash_guard.py`, `stop_guard.py` (solo Claude Code); `Gate.check` `gate.py:115` | stesso elenco come regole del catalogo strumenti, non come hook | P0 | MZ4e |
| F23 | Auto-miglioramento: retrospettive in regole e controlli, ADR | `ImprovementLoop` `improvement_loop.py:36`; `Governor.propose` `governor.py:146`; flag `self_improvement` `feature_flags.py` | retrospettiva a campi, «errore → regola → controllo», ADR (modello MADR riscritto), metriche | P2 | MZ10 |
| F24 | Ryzhuk OS sviluppa se stesso | tutto sopra; `Gate`, `permissions.py` | lista dei moduli autorevoli protetti, tappa «su se stesso» con ok del capo (sez. 3.6) | P2 | MZ11 |
| F25 | Plugin esterni e catalogo consigliato | `skill_plugin_manager.py:56`; `importlib.metadata` | `motore/plugin_esterni.py`, `motore/catalogo.py`, `schemas/motore/catalogo_plugin.json` (sez. 3.7) | P1 | MZ12 |
| F26 | Interfaccia Forge unica e adattatori per provider | `run_program` `bridge_process.py:163`; `StoreSecretBroker` | `motore/forge.py`, `motore/forge_adattatori/*.py` (sez. 3.8) | P0 (GitHub, locale), P2 (altri) | MZ4a-b, MZ4f-h |
| F27 | Esempi per DSPy e runner di migrazioni | `guardrails.redact`; `PRAGMA user_version` | `motore/esempi.py`, `schemas/motore/esempio.schema.json` (sez. 3.9) | P1 | MZ1, MZ5, MZ13 |

### 3.1 Triage delle domande (F4)

Ogni domanda nasce con un `tipo`:
- **preferenza** (scelta fra opzioni valide che dipende dal gusto del capo): al capo, con opzioni e una consigliata;
- **informazione mancante** (un dato che solo il capo ha: un nome, un account, una soglia): al capo;
- **tecnica** (si risolve con codice, ricerca o prova): **mai al capo**; la risolve un agente, o la regia decide e scrive
  perché in una riga di registro.

Ordine di decisione, tutto prima di accodare in `OwnerInbox`:
1. cerca nel profilo (F5) e nel quaderno: risposta già data = non si chiede, si cita la data;
2. se tecnica: assegna all'agente e annota nel ledger (`ledger.py:134`);
3. se preferenza e la previsione è abbastanza sicura (sez. 3.2): decide e segna «deciso, da confermare» (F6);
4. altrimenti accoda con opzioni numerate, la consigliata, il perché e la scadenza.

Il tipo lo propone un plugin (regole prima, modello dopo); un tipo incerto va trattato come informazione mancante
(il caso prudente). I test del triage usano un insieme fisso di domande vere del quaderno con il tipo atteso
(criterio 7). Nessuna fonte esterna lo fa già: è il pezzo più originale (`docs/riuso/motore-progetto.md`, sez. 3).

### 3.2 Profilo delle preferenze (F5) e previsione

- Un fatto = `Preferenza` (`chiave`, `scelta`, `perche`, `fonte`, `valido_da`, `valido_fino`, `sostituita_da`). Un fatto
  nuovo chiude il vecchio (`valido_fino`), non lo cancella (idea Graphiti, riscritta). Sta sopra `HierarchicalMemory`;
  le voci del quaderno si importano come fatti con fonte `quaderno.md` e data.
- Previsione: copia adattata di `~/.claude/skills/carlo/previsioni.py` (strumento del capo; annotare in
  `THIRD_PARTY_NOTICES.md` come «strumento del capo, copia interna»). La regola è quella che ha già: **decide da solo
  solo se p ≥ 0,8 e, su almeno 10 previsioni risolte con p ≥ 0,8, il limite basso di Wilson al 95 % del tasso di
  colpi è ≥ 0,7**; altrimenti chiede. Costanti `HIGH`, `MIN_N`, `MIN_LOWER` diventano soglie (`motore.previsione_*`).
- Mai decise da sole, qualunque sia la previsione: approvazioni di idea, spec e prodotto, tutto ciò che il capo si è
  riservato, e ogni cosa irreversibile o a pagamento (come dice il file stesso).
- Misura: ogni risposta del capo aggiorna colpi e punteggio di Brier; la vista del capo (F21) mostra quante domande
  gli sono state risparmiate e quante previsioni erano giuste. Se il tasso cala, il motore torna a chiedere (la soglia
  si ricalcola da sola).

### 3.3 Regola dell'ora, «deciso, da confermare» (F6)

Nata dalla regola del 10/12 nel quaderno (domanda senza risposta per 1 ora). Nel prodotto è un campo, non un hook:
`Domanda.scade_il`, `Domanda.consigliata`, `Domanda.decisione_automatica`.
- Alla scadenza (`ScheduledJob`, orologio iniettabile: criterio 9) il motore sceglie **la consigliata**, scrive la
  decisione nel ledger con etichetta «deciso, da confermare», e prosegue sul lavoro che non ne dipende.
- Vale solo per le preferenze e le informazioni con un'opzione sicura. **Non scadono mai** (insieme chiuso di
  `Domanda.categoria`, dalla regola del quaderno `docs/idee/quaderno.md:9` e dalla memoria «Domande a scelta»): idee,
  spec, dipendenze, regole (e cambi di regole); segreti, riscrittura della storia, cancellazioni, spesa; azioni esterne
  irreversibili; approvazioni riservate (sez. 3.2) e informazioni senza opzione (un nome, una chiave). Su quel ramo il
  lavoro **si ferma** e va avanti sugli altri.
- Il capo conferma o cambia dalla plancia: se cambia, il motore torna alla fase spec con l'elenco delle tappe toccate e
  chiede l'ok (ritorno 3, sez. 2.1). Una decisione automatica mai confermata dopo
  7 giorni resta visibile e non si cancella.
- Orari: ogni domanda mostra inizio e scadenza (memoria «orari di inizio e fine»).

### 3.4 Ciclo di correzione (F12)

Il rosso ha un'**impronta**: (controllo, primo messaggio d'errore normalizzato, file). Due rossi con la stessa impronta
dopo correzioni diverse dalla prima = **stop** (regola di `AGENTS.md`). Lo stop produce un rapporto con le due prove e
chiede una delle due vie: debug sistematico (causa prima della correzione) o decisione del capo. Due giri senza un test
verde in più o un commit = stop con cambio di approccio. Il contatore sta in `stage_runs`, sopravvive al riavvio.
Soglie: `motore.rossi_uguali_max` = 2, `motore.giri_senza_progresso_max` = 2.

### 3.5 Revisore indipendente e critico fresco (F14)

- Il revisore è un'**altra sessione** di un altro ruolo (`assert_distinct_roles`, `governor.py:100`), senza la
  conversazione dell'autore: riceve solo diff, spec e criteri. Prompt e formato d'esito dalla revisione di PR-Agent (MIT,
  idea riscritta). Esito = `Revisione`: difetti con gravità, `file:riga`, scenario; niente lode.
- Il critico delle spec è lo stesso schema (agente `critico-spec`). Un giro di critica applicato = un giro; **tetto 3
  giri** (`motore.giri_critica_max`, da `MAX_GIRI = 3` di `agent_guard.py:43`); al terzo con difetti aperti si ferma e
  si scrive al capo l'elenco di cosa resta.
- Si fa su ogni diff che tocca `ryzhuk_os/` (regola attuale); per i soli documenti è facoltativa.

### 3.6 Ryzhuk OS sviluppa se stesso (F24) e auto-miglioramento (F23)

- Limite di sicurezza non aggirabile: il motore non modifica da solo `permissions.py`, `gate.py`, `ledger.py`,
  `vault.py`, la sigillatura di `store.py`, `Store`, `WorkflowStore`, `ToolCatalog`, `Governor` (moduli autorevoli di
  `AGENTS.md`), né `egress.py`, `store_secret_broker.py`, `bridge_process.py`, `sandbox.py`, `feature_flags.py`,
  `motore/registro.py`. **Elenco esteso** dei percorsi protetti: la **modifica o la cancellazione di file esistenti** sotto
  `tests/` e `schemas/` (i file nuovi sono ammessi, ogni tappa ne aggiunge, e passano dal controllo anti «verde ad arte»,
  criterio 31); `.github/workflows/`, `.githooks/`, `.claude/hooks/`, `scripts/controlli_pr.py`,
  `scripts/unisci-tappa.sh`, `pyproject.toml`, `AGENTS.md`, `.clinerules/`; i moduli del controllo di unione e del motore
  `ryzhuk_os/durable.py` (con un arco `release_candidate → released` si salterebbe `human_approval`),
  `ryzhuk_os/contracts/work_order.py` e `ryzhuk_os/motore/{protetti,unisci,forge}.py`, `ryzhuk_os/motore/forge_adattatori/`; più i moduli autorevoli di
  `AGENTS.md`, tradotti da classe a file: `Store` e sigillatura → `ryzhuk_os/store.py`; `WorkflowStore` →
  `ryzhuk_os/durable.py`; `ToolCatalog` → `ryzhuk_os/tool_catalog.py`; `Governor` → `ryzhuk_os/governor.py`;
  `permissions.py`, `gate.py`, `ledger.py`, `vault.py` come sono. L'elenco è una costante in un modulo anch'esso protetto
  (`motore/protetti.py`) ed è applicato dentro `unisci` ai percorsi del diff, non nel plugin di fase.
- **Diff che li tocca:** niente unione automatica; revisione indipendente e ok del capo, sempre, con il diff.
- **Controllo anti CI «verde ad arte»** (dentro `unisci`, sul diff contro `main`): blocca l'unione automatica se ci sono
  test cancellati, il conteggio dei test cala, compaiono nuovi `skip`/`xfail`, o una soglia (copertura, limiti nei
  controlli) si abbassa. Un criterio e un test (criterio 31).
- Il progetto «Ryzhuk OS» è un progetto come gli altri: stesso nucleo, ambiente in worktree, tappe con PR; la plancia in
  esecuzione non si riavvia da sola su codice nuovo (il capo la riavvia).
- Retrospettiva (F23): a fine blocco il motore compila i campi (consumo, sprechi, errori, ottimizzazioni); ogni errore
  produce una proposta «errore → regola → controllo automatico» (`failure_memory.py`, `ImprovementLoop.propose`,
  `improvement_loop.py:57`). Una regola senza controllo resta «proposta». Misure: domande risparmiate, giri di critica
  medi, rossi ripetuti, costo per tappa.
- ADR: le decisioni di disegno diventano file `docs/adr/NNNN-titolo.md` col modello MADR riscritto (contesto, opzioni,
  esito); la licenza di MADR non è rilevata da GitHub (NOASSERTION): si annota la provenienza in `THIRD_PARTY_NOTICES.md` e si dice al capo di contattare l'autore.

### 3.7 Plugin esterni e catalogo consigliato (F25)

Decisione del capo (domanda 1): i plugin esterni funzionano subito, come **librerie Python** scoperte con
`importlib.metadata.entry_points(group="ryzhuk_os.motore")` (sez. 2.2), e c'è un **catalogo di plugin consigliati**.
- Scoperta: un pacchetto installato con pip che dichiara l'entry point è trovato dal registro; resta «scoperto» finché il
  capo non lo approva (percorso `skill_plugin_manager.py:56`, adattato come sotto); poi gira col solo `Contesto` a porte strette e con la
  `versione_contratto` controllata (sez. 2.5).
- Catalogo: `schemas/motore/catalogo_plugin.json` (versionato). Ogni voce: nome del pacchetto, descrizione, **utilità** (a
  cosa serve al capo), `versione_contratto`, fonte, data dell'ultima verifica. Il catalogo **non installa nulla**:
  l'installazione e l'approvazione restano del capo. Per le licenze: solo la provenienza in `THIRD_PARTY_NOTICES.md`;
  se una licenza è restrittiva, il motore dice al capo di contattare l'autore.
- Adattamento del codice riusato (regola del capo «licenze mai un limite», `AGENTS.md` «Riuso», 10/12/2026): su main `SkillPluginManager.verify` mette REJECTED se `license_ok` è falso (`skill_plugin_manager.py:79-82`) e `approve` lo pretende (`:88-89`). Nella copia del motore `license_ok` non blocca: diventa un'annotazione di provenienza in `THIRD_PARTY_NOTICES.md` e un avviso «contatta l'autore di X», e il plugin si installa comunque (`verify` si chiama con `license_ok=True`). Solo `security_ok` può fermare un plugin. Il manager tiene i pacchetti in memoria (`self._packages`, `:58`): nel motore lo stato discover/approve si salva nello Store (migrazione numerata), così l'approvazione sopravvive al riavvio.
- Aggiornamento periodico: ogni `motore.catalogo_giorni` (30 di base) il motore crea una tappa di documento «aggiorna il
  catalogo» per il ricercatore (testi di rete via `egress.outbound`), con il diff del catalogo da far approvare.
- File: `ryzhuk_os/motore/plugin_esterni.py`, `ryzhuk_os/motore/catalogo.py`, `schemas/motore/catalogo_plugin.json`,
  `tests/motore/test_plugin_esterni.py`, `tests/motore/test_catalogo.py`. Tappa MZ12. Criteri 36 e 37.

### 3.8 Forge: un'interfaccia, un adattatore per provider (F26)

Decisione del capo (domanda 5): tutte le forge, dietro un unico `Protocol Forge` in `ryzhuk_os/motore/forge.py`
(operazioni: `capacita`, worktree, branch, commit, push, apri PR, aggiorna PR, leggi check, unisci). Un adattatore per
provider in `ryzhuk_os/motore/forge_adattatori/`: `github.py` (con `gh`), `locale.py` (repo git senza forge: niente PR
né CI remota, lo dichiara in `capacita()`), `gitea.py`, `forgejo.py` (Forgejo e Codeberg), `gitlab.py`, `bitbucket.py`.
Senza shell (`run_program`), token solo via `StoreSecretBroker`, ogni testo verso fuori da `egress.outbound`, permessi come
in sez. 4. Il provider si sceglie per progetto; un'operazione non supportata è dichiarata, mai simulata.
- Tappe: GitHub e locale in MZ4a-b (MVP); gli altri dopo l'MVP: MZ4f (Gitea, Forgejo), MZ4g (GitLab), MZ4h (Bitbucket).
- File: `forge.py`, `forge_adattatori/*.py`, `tests/motore/test_forge_contratto.py`, `tests/fakes/fake_forge_transport.py`. Criterio 38.

### 3.9 Esempi per DSPy e migrazioni senza librerie (F27)

Decisione del capo (domanda 4): **nessuna libreria ora**. DSPy entra dopo l'MVP con una metrica (domande risparmiate al capo
senza correzioni da parte sua; tappa MZ13); nel frattempo il piano **raccoglie gli esempi da subito**.
- Raccolta: tabella `esempi_motore` (migrazione numerata) con tipo (`domanda` o `esito`), input redatto
  (`guardrails.redact`), scelta o uscita, esito (risposta del capo, rossi, giri), fase, data. Locale, mai in uscita.
  Scritta dal triage (MZ1) e dagli esiti di tappa (MZ5) tramite la porta `registra_esempio` del `Contesto`.
- Migrazioni: il runner piccolo di `ryzhuk_os/migrazioni.py` su `PRAGMA user_version` (sez. 2.5); niente Alembic, niente
  SQLAlchemy.
- File: `ryzhuk_os/motore/esempi.py`, `schemas/motore/esempio.schema.json`, `ryzhuk_os/migrazioni.py`,
  `tests/motore/test_esempi.py`. Criteri 39 e 40.

### 3.10 Lacune fine a fine (aggiunta del 10/12/2026, L1-L10)

Il capo ha chiesto che ogni «manca» diventi progetto. Le dieci lacune emerse dal confronto del ciclo di vita
(idea → consegna) sono qui chiuse; L1, L2 e L4 stanno anche nello spec Ambienti-sessioni (sezione 8: R8, ripresa all'avvio, R7).
Tutte le soglie sono voci di `motore.*` (sezione 2.4), modificabili dal capo.

| # | Lacuna | Soluzione (modulo e comportamento) | Limiti | Tappa |
|---|---|---|---|---|
| L1 | Quota o limite d'uso del provider esaurito (abbonamento, 429, «usage limit»): nessuna rilevazione né ripiego | `provider_quota.py` e `provider_fallback.py` (spec Provider-cloud, 3.2): `QUOTA_EXHAUSTED` in `retry_policy.py`; il profilo dell'agente in `agent_profiles/` porta `segnale_quota` (regex dell'uscita, codice d'uscita, errore ACP); stato di sessione `quota_esaurita` con `riprendi_dopo` (orario letto o attesa 5, 15, 60 min); la tappa passa alla coppia agente-provider successiva della `provider.catena_ripiego` già approvata al piano (consenso A10 chiesto una volta sola); il gestore riprende la prima coppia all'orario | senza catena: una sola domanda al capo; nessuna pausa e ripresa a raffica (isteresi di 5 min) | PC2 + AS4b + MZ5a |
| L2 | Dopo il riavvio del PC niente riparte | `motore.recover()` all'avvio: chiama `DurableExecutionCoordinator.recover` (`durable_execution.py:287`) e rimette in coda le sessioni `resumable` delle tappe `running`; R3 resta il limite e il freno generale è rispettato; `Avvia.cmd` può creare, **con ok del capo una sola volta**, una voce nell'Utilità di pianificazione di Windows (attivazione all'accesso) | non rifà le tappe `closed`; senza ok la voce non si crea | MZ4d |
| L3 | Branch indietro e conflitti tra tappe parallele | `Forge.aggiorna_branch(tappa)`: merge di `main` nel branch (mai `push --force`) prima di `decidi_unione`; con un conflitto nasce una tappa figlia «risolvi conflitto» assegnata all'agente autore, con CI e revisione di nuovo; dopo 2 tentativi domanda **tecnica alla regia**, mai al capo; controllo «file toccati ⊆ file dichiarati» sul diff, che riusa `IbctBook.classify` e `API_OVERLAP` (`weave_ibct.py`) | un file non dichiarato blocca l'unione automatica | MZ4c |
| L4 | Agente bloccato o in un ciclo senza progresso | regola R7 del gestore (Ambienti-sessioni 8): senza commit, test verdi in più o file cambiati per `motore.minuti_senza_progresso` (30), o oltre `motore.turni_max_tappa` turni → Pausa, nuova sessione col riassunto di consegna e cambio di approccio; al secondo blocco agente o modello diverso dalla catena di L1; al terzo, rapporto al capo | una sessione in pausa R1 non resta `paused` per sempre: è ripresa o sostituita | AS7 |
| L5 | Dipendenze non installabili con registri chiusi | ogni tappa dichiara `dipendenze_nuove` (ok del capo una sola volta, al piano, categoria «dipendenze»); un errore di rete verso un registro crea **una** `Domanda` «informazione mancante» con pacchetto e host; un pacchetto che non si installa (versione o sistema operativo) → decisione tecnica: alternativa dal riuso (F7), riga nel ledger | ferma solo quel ramo | MZ3 + MZ5 |
| L6 | Segreti e servizi scoperti a metà lavoro | il piano elenca `risorse_esterne` (segreti, account, servizi, Docker acceso, `gh` autenticato); `motore/preflight.py` le controlla prima di `approved`; tutte le domande «informazione mancante» vanno al capo in un solo gruppo, all'inizio | un piano con un segreto assente dal vault non passa a `approved`; nessuna tappa parte per poi fermarsi su quel segreto | MZ3b |
| L7 | Nessuna regola di assegnazione agente-modello | `motore/assegnazione.py` (plugin di fase, F11): sceglie la coppia da rischio e tipo (regola della sezione 6: Sonnet di base, Opus per sicurezza, segreti e contratti), filtrata dai consensi A10 e dalla quota di L1; fornisce al gestore la sostituzione di L4 | una coppia senza consenso non è mai scelta | MZ5a |
| L8 | CI rossa per cause esterne | in `decidi_unione`: classe `rosso_infrastruttura` (job annullato o in timeout, «runner lost», «rate limit», nessun log di test) → fino a 2 ripetizioni con attesa crescente, **non** contate in `rossi_uguali_max`; poi prova con la CI locale (`pre-push`) con etichetta «prova locale» | l'unione automatica resta bloccata sulla sola prova locale (serve la CI) | MZ4c |
| L9 | Tetto di 1 € per tappa: cosa succede | al 100 % la tappa va in pausa e nasce una domanda «spesa» (non scade mai) con due opzioni, alzare il tetto della tappa o dividerla; le altre tappe continuano | l'abbonamento (costo 0) usa il segnale di L4, non gli euro | MZ5 |
| L10 | L'MVP si ferma a `human_approval` | MZ7 entra **nell'MVP** (documenti dallo store e «fine pulita» costano poco); il collaudo (MZ8) e il critico delle spec (MZ6) restano dopo | nell'MVP la critica delle spec resta a mano | MZ7 |

### 3.11 Pause volute

Le undici pause volute (non difetti) restano pause e **non** si automatizzano:
1. ok del capo su idea, spec e prodotto (sezione 3.2); 2. domande di categoria che non scadono mai (idee, spec,
dipendenze, regole, segreti, storia, cancellazioni, spesa, irreversibili, informazioni senza opzione: si ferma solo
quel ramo, sezione 3.3); 3. preferenze senza risposta per 1 ora: decide la consigliata «da confermare»; 4. tetto di
spesa (10 € al mese, 1 € per tappa, più il tetto cloud a 0 € dello spec Provider-cloud); 5. unione fuori dalle quattro
condizioni o su file protetti; 6. revisione o critica con difetti dopo 3 giri; 7. due rossi uguali; 8. consenso per
coppia agente-provider prima della prima sessione CLI (criterio 35); 9. registri npm/pip e git remoto chiusi salvo ok
per ambiente; 10. R6 orfani solo come proposta, freno generale e pausa per agente; 11. CLI che ignora il proxy:
`fuori_recinto` con ok esplicito.

## 4. Attori, permessi e privacy

Attori: **capo** (approva idea, spec, prodotto; risponde alle domande), **regia** (il motore: decide le fasi), **gestore**
(Gestore automatico dello spec Ambienti: sessioni, RAM, spesa), **agenti** (esecutore, revisore, ricercatore, critico).
Tutti passano da `permissions.py` (`CAPABILITIES`:69, `state`:706), `gate.py` (`check`:115) e `ledger.py` (`write`:134).
Nessun plugin ha un canale proprio.

| Azione | Capo | Regia | Gestore | Agenti | Stato predefinito |
|---|---|---|---|---|---|
| Approvare idea, spec, prodotto | sì | no | no | no | solo capo |
| Approvare il piano | sì | proposta (decide Carlo o capo, quaderno 08/12) | no | no | chiedi |
| Creare ambiente e sessione | sì | sì | sì (propone) | no | come spec AS |
| Commit, push su un branch di tappa | sì | sì, solo con il permesso `github_scrittura` | no | solo nel proprio ambiente | `ON` sui soli `tappa/*` (domanda 9, decisa; emendamento di Progetti 5.3); ASK sugli altri branch |
| Aprire e aggiornare PR | sì | sì, solo con `github_scrittura` | no | no | `ON` sui soli `tappa/*`, testi via `egress.outbound` (domanda 9, decisa); ASK altrove |
| Unire una PR | sì | sì, solo con `decidi_unione` verde, revisione senza difetti ALTA, diff senza file protetti e tetto di spesa rispettato | no | no | `unione` (nuovo permesso) a `ON` sui soli `tappa/*`, alle quattro condizioni, altrimenti chiede (domanda 9, decisa); chiedi altrove |
| Scrivere fuori dal progetto, toccare moduli autorevoli | sì, con ok per ogni volta | no | no | no | vietato |
| Spesa oltre il tetto | solo il capo lo alza | no | ferma tutto | no | blocco |
| Lasciare una decisione «da confermare» | conferma | sì | no | no | consentito, etichettata |

**Push, PR e unione contro Progetti.** Lo spec Progetti dice tre cose: `github_scrittura` ha default `ASK` con
tetto `max_state=ASK` (`progetti-design.md:347-362`, «5.3 Push e PR: ogni volta con il sì del capo»); «mai unione di PR dalla
plancia» (`:359`); «Unire PR» è fuori scopo (`:665`). Il capo ha deciso il 10/12/2026 (domanda 9) un allentamento sui soli
branch `tappa/*`, con **emendamenti di Progetti 5.3, `:359` e `:665` già scritti in quel file** (stesso commit di questo
aggiornamento). Su ogni altro branch e su `main` resta tutto ASK/chiedi e mai `push --force`.

**Privacy (come nello spec Progetti, sez. 7.4): dato → percorsi nel codice → controllo.**
| Dato | Percorsi nel codice | Controllo (e test) |
|---|---|---|
| Testo verso i modelli (prompt con estratti di codice e preferenze) | **Stato vero su main.** `execution_engine.py` non chiama il modello (usa il `Protocol AgentExecutor`, `:32`). `providers.run` (`providers.py:1183`) filtra con `egress.outbound` (`:1198-1199`, `:1262` per ollama) prima di `_anthropic` (`:1215`) e `_openai_compat` (`:1220`). `ProviderExecutor._post` (`provider_executor.py:203`, urlopen `:212`, raggiunto dalle chiamate a `_post` in `provider_executor.py:245` e `:269`) **non** passa da `egress.outbound`: è esente solo perché senza chiamanti (voce D in `tests/uscite_approvate.json`, come `cloud_bridge.py:183`) | `files.is_sensitive` (`files.py:58`) prima di prendere un estratto; l'`AgentExecutor` del motore (MZ5) manda i prompt **solo** via `providers.run`, mai via `ProviderExecutor`; `guardrails.redact` (`guardrails.py:49`); nei prompt solo il fatto che serve (criteri 17 e 34). Usare `ProviderExecutor` richiede prima una tappa che cucia `_post` su `egress.outbound` e toglie le sue voci D da `uscite_approvate.json` (non è nell'MVP) |
| Codice del worktree letto dalla CLI → provider (sessioni di MZ5) | la CLI stessa (Claude Code, Codex, ...) legge i file del worktree e li manda al suo provider, fuori da `providers.run`; i prompt del motore passano dallo stdin/ACP di `agent_sessions.py` (AS4a/AS4b). Dettaglio, limite TLS e consenso: `ambienti-sessioni-design.md` sez. 5.1 e domanda 10 (non si ripetono qui; spec su `origin/spec-ambienti-sessioni`) | **limite dichiarato** (nessun filtro sul contenuto che la CLI manda da sola). Controllo del motore: **non avvia una sessione CLI su un progetto senza il consenso del capo per quell'agente e quel provider**; senza consenso la sessione non parte e il motore crea la domanda (informazione mancante, non scade mai: sez. 3.3). Criterio 35 |
| Codice di progetti altrui | solo lettura nell'ambiente | non fidato, mai eseguito fuori recinto (Progetti 7.1) |
| `git push`, messaggi di commit, titolo e corpo delle PR | `run_program` (`bridge_process.py:163`) per `git` e `gh`; non passano da `egress.outbound` da soli | `is_sensitive` sui file in stage prima del commit; `egress.outbound` su messaggio, titolo e corpo; permesso `github_scrittura`: ASK, `ON` sui soli `tappa/*` (domanda 9) (criterio 17 e 32) |
| Segreti (token GitHub, chiavi API) | `StoreSecretBroker.issue`/`redeem` (`store_secret_broker.py:46,75`); `vault.py`, `store.add_credential` (`store.py:798`) | mai nei prompt, log, diff; il plugin riceve un riferimento (`chiedi_segreto`), mai il valore; `redact_credentials` (`guardrails.py:57`) (criterio 30) |
| Profilo delle preferenze e risposte del capo | `Store` locale | **resta locale**: non esce; nei prompt solo il fatto necessario alla domanda (criterio 33) |
| Log, ledger, tracce e schermate del collaudo | `ledger.py:134`; cartella `data/` (non si committa mai) | `redact` prima di scrivere e prima di salvare le prove; nessun segreto nel ledger (criteri 29, 30) |
| Tabella `esempi_motore` (input redatto di domande ed esiti, per DSPy dopo l'MVP) | `motore/esempi.py`, porta `registra_esempio` del `Contesto`; `guardrails.redact` (`guardrails.py:49`) | **solo locale, mai in uscita**; redatto prima di scrivere (criterio 39) |
| `Contesto` dato ai plugin esterni di terzi (librerie Python da `entry_points`) | `motore/plugin_esterni.py`; il plugin vede solo le porte strette del `Contesto` | scoperto e fermo finché il capo non approva; nessun `store`, `set_flag` né credenziali (criteri 3 e 36) |
| Testi di rete del catalogo plugin (aggiornamento periodico) | `motore/catalogo.py` → `egress.outbound` (`egress.py:559`) | ogni testo verso fuori filtrato; il catalogo non installa nulla (criterio 37) |
| Token e codice verso Gitea, Forgejo, GitLab, Bitbucket | `motore/forge_adattatori/*.py` → `StoreSecretBroker` (`store_secret_broker.py:36`) → intestazione `Authorization` | intestazione solo verso l'host del provider configurato, nessun redirect verso altri host (come Progetti 7.4:527 per GitHub); mai in URL, log, ledger (criterio 38) |

## 5. Test e prove senza rete e senza token

I test del motore usano: `Forge` finto (git in cartelle temporanee, `gh` sostituito da un trasporto finto), CI finta (elenco
di check programmabile), orologio iniettato (niente `sleep`), modelli finti (`AgentExecutor` finto), browser finto per i
test del plugin e un solo test marcato `browser` che usa Playwright vero in locale (fuori dalla CI, extra `browser`).
Nessun test consuma rete o token (regola di `AGENTS.md`). Il percorso A-Z dell'MVP si prova con tutti questi finti.

## 6. Ordine di costruzione

Una PR per tappa, CI verde (8 controlli `quality`), revisione indipendente del diff se tocca `ryzhuk_os/`. Modello:
Sonnet di base; Opus per sicurezza, segreti e contratti. Dipendenze dagli altri spec: **PG** = tappe del piano Progetti,
**AS** = tappe di Ambienti-sessioni, **S** = tappe del piano plancia squadra (`2026-12-08-plancia-squadra.md`).

| Tappa | Contenuto | Funzioni | Dipende da | Rischio | Modello |
|---|---|---|---|---|---|
| MZ0a | Contratti `motore.py`, schemi, `fasi.json` (con i ritorni), registro e protocollo dei plugin, flag, soglie, test di contratto | F1, F2 | spec approvato | medio | Opus |
| MZ0b | `migrazioni.py`, tabelle `projects_runs` e `stage_runs`, archi nuovi in `TRANSITIONS` (con i ritorni da `waiting_input`), guardia `waiting_input` (`return_to`) in `apply` e `replay`, `update_from_mission_result` fatto passare da `apply`, modifica di `tests/test_durable.py:86`, `RIAVVOLGIMENTI`, evento `rewound` e `WorkflowEngine.riavvolgi` | F1, F2 | MZ0a | medio | Opus |
| MZ1 | Domande: `Domanda`, triage, regola dell'ora, accodamento in `OwnerInbox` (reso durevole: oggi è in memoria, verificato, `owner_inbox.py:42`), raccolta degli esempi (sez. 3.9) | F3, F4, F6, F27 | MZ0b | medio | Sonnet |
| MZ2 | Profilo preferenze: fatti datati, importazione dal quaderno, previsione e misura | F5 | MZ1 | basso | Sonnet |
| MZ3 | Fasi di documento: riuso, spec con principi fissi, piano a tappe con registro, generatori da `templates.render` | F7, F8, F9 | MZ0a | basso | Sonnet |
| MZ4a | Forge senza shell, parte git: worktree, branch, commit, push (`Protocol Forge` unico, `forge_adattatori/locale.py`, F26; `Forge` come adattatore proprio; il collegamento a `project_intelligence/github.py` di PG10 è in MZ4b) | F10, F26 | MZ0a, PG0b (fatto: #44-#47), PG4 (`run_text_program`) | alto | Opus |
| MZ4b | `gh` (PR) e lettura della CI, `forge_adattatori/github.py`, F26 | F10, F13, F26 | MZ4a, PG10 (`gh`, PG5) | alto | Opus |
| MZ4c | `decidi_unione`, strumento `unisci`, elenco protetto e controllo anti «verde ad arte» | F13, F15 | MZ4b | alto | Opus |
| MZ4e | Guardie dei comandi vietati come regole del catalogo strumenti | F22 | MZ4c | medio | Opus |
| MZ4d | Ripresa dopo riavvio verde (oggi le prove di ripresa falliscono, STATO-SVILUPPO) | F19 | MZ0b | medio | Opus |
| MZ5 | Esecuzione di una tappa: porta `AmbienteSessioni`, `AgentExecutor` su `providers.run` (prompt filtrati da `egress.outbound`, criterio 34), consenso del capo per ogni sessione CLI (criterio 35), ciclo di correzione, tetti di spesa, scrittura degli esiti in `esempi_motore` (sez. 3.9), F27 | F11, F12, F20, F27 | MZ4c, MZ4d, MZ4e, AS4a, AS4b (AS4a: AS1, AS3, AS3b, S16b) | alto | Opus |
| MZ3b | Controllo preventivo `motore/preflight.py`: `risorse_esterne` e `dipendenze_nuove` del piano, domande in un solo gruppo (L5, L6) | F9, F4 | MZ1, MZ3 | medio | Sonnet |
| MZ5a | `motore/assegnazione.py`: scelta agente-modello per tappa e sostituzione (L7, L1, L4) | F11 | MZ5, PC2 (spec Provider-cloud) | medio | Sonnet |
| MZ6a | Revisione minima del diff (revisore indipendente, tetto giri 2 della scelta 1) | F14 | MZ5 | medio | Sonnet |
| MZ6 | Critico fresco delle spec, `Revisione` tipizzata, tetto 3 | F14 | MZ6a | medio | Sonnet |
| MZ7 | Rilascio e chiusura: «fine pulita», documenti dallo store, registro errori | F16, F18 | MZ5 | medio | Sonnet |
| MZ8 | Collaudo nel browser: scenari salvati, prove, confronto visivo | F17 | MZ7 | medio | Sonnet |
| MZ9 | Vista del capo e rotte `/api/motore`, eventi, domande in plancia | F21 | MZ1, MZ5, S15b | medio (file caldi `server.py`, `index.html`) | Sonnet |
| MZ10 | Auto-miglioramento: retrospettiva, regola e controllo, ADR | F23 | MZ7 | basso | Sonnet |
| MZ11 | Sviluppo di sé: elenco dei moduli protetti, tappa «su se stesso» | F24 | MZ6, MZ10 | alto | Opus |
| MZ12 | Plugin esterni (`entry_points`) e catalogo consigliato con aggiornamento periodico (sez. 3.7) | F25 | MZ0a, MZ7 | medio | Sonnet |
| MZ4f | Adattatori Forge Gitea e Forgejo/Codeberg (sez. 3.8), dopo l'MVP | F26 | MZ4b | medio | Sonnet |
| MZ4g | Adattatore Forge GitLab, dopo l'MVP | F26 | MZ4b | medio | Sonnet |
| MZ4h | Adattatore Forge Bitbucket, dopo l'MVP | F26 | MZ4b | medio | Sonnet |
| MZ13 | DSPy dopo l'MVP: esportazione degli esempi, metrica, ottimizzazione dei prompt (sez. 3.9) | F27 | MZ5, MZ9 | medio | Opus |

**MVP:** MZ0a → MZ0b → MZ1 → MZ3 → MZ3b → MZ4a → MZ4b → MZ4c → MZ4e → MZ4d → MZ5 → MZ5a → MZ6a → MZ7 (con AS4a, AS4b, AS6 e AS7 dallo spec Ambienti, PC0 → PC1 → PC2 dallo spec Provider-cloud, e PG10). MZ7 è nell'MVP dal 10/12/2026 (lacuna L10, sezione 3.10); le tappe MZ4c (L3, L8), MZ4d (L2) e MZ5 (L5, L9) assorbono i comportamenti della sezione 3.10 senza una PR a parte.
La catena è più lunga di quanto sembrava: MZ4 è una famiglia di cinque PR e la revisione minima MZ6a è dentro l'MVP,
altrimenti ogni tappa su `ryzhuk_os/` aspetterebbe una revisione a mano. Con questo il capo dà un'idea, risponde solo
alle domande di preferenza o di dato mancante (più un ok solo per le unioni che non soddisfano le quattro condizioni, domanda 9 decisa), e il motore produce spec, piano, tappe con PR, CI letta e
unione decisa, riprendendo dopo un riavvio. Manca ancora (a mano come oggi) il collaudo reale (MZ8) e il critico delle spec (MZ6).
**L'MVP si chiude con i test e con una prova su un progetto finto in CI** (criterio 28, per l'MVP fino a `human_approval`:
la prova del collaudo è la CI e l'allegato si fa a mano; chiusura e collaudo reale sono fuori), senza prova reale
intermedia: il collaudo reale avviene solo a motore finito (decisione del capo 10/12/2026, `quaderno.md:8`, sez. 8
domanda 8). Le tappe MZ5 e MZ9
toccano `server.py`/`index.html` o l'esecuzione: in serie con le tappe PG e S che li toccano. MZ4a-c possono partire in
parallelo a MZ1-MZ3 (file disgiunti); gli adattatori Forge oltre GitHub e locale (MZ4f-h) sono dopo l'MVP (domanda 5).

## 7. Criteri verificabili

Ognuno ha il suo test (`tests/motore/` salvo dove indicato). Nessuno usa rete o token.

| # | Criterio | Test |
|---|---|---|
| 1 | Ogni fase di `fasi.json` ha uno stato di `WorkOrderStatus` e il passaggio tra fasi consecutive è ammesso da `TRANSITIONS` | `test_fasi_coerenti_con_transizioni` |
| 1b | Per ogni ritorno di `fasi.json` (domanda a metà lavoro, revisione con difetti entro N giri poi capo) esiste il cammino in `TRANSITIONS` verso lo stato di ripresa (un arco `waiting_input → X` per ogni stato di entrata); da `waiting_input` si esce solo verso `return_to` o `cancelled`, sia in `apply` sia in `replay` (una pausa da `risk_assessed` seguita da `→ running` è rifiutata); `update_from_mission_result` passa da `apply` e salva `return_to`; `test_durable.py:86` aggiornato | `test_ritorno_domanda`, `test_ritorno_revisione_giri`, `test_mission_result_passa_da_apply`, `tests/contracts/test_work_order_waiting_input.py::test_waiting_input_torna_solo_alla_provenienza` |
| 1c | Riavvolgimento (`WorkflowEngine.riavvolgi`, evento `rewound`, ledger per ogni riavvolgimento con `Ledger.verify` valido): (a) `replay` di un registro che contiene un riavvolgimento (spec rifiutata `risk_assessed → scoped`, piano rifiutato `planned → risk_assessed`, cambio di decisione da `running`) ricostruisce lo stato giusto e non solleva «replay diverged»; i risultati dei passi successivi sono marcati `invalidato` e il cambio di decisione compensa le tappe figlie in corso e chiede l'ok del capo; (b) un riavvolgimento verso un passo inesistente o futuro, o da `human_approval` in poi, è rifiutato | `test_replay_dopo_riavvolgimento`, `test_riavvolgimento_fuori_tabella_rifiutato`, `test_riavvolgimento_invalida_e_registra` |
| 2 | Un plugin si registra, si esegue solo con il flag acceso, e un plugin con `versione_contratto` maggiore è rifiutato | `test_registro_flag_e_versione` |
| 3 | Per ogni plugin del registro: dichiarazione e esito validi contro lo schema, nessun import dei moduli autorevoli; un plugin finto che usa `ctx.store` o `set_flag` fallisce | `tests/contracts/test_motore_plugin_contratto.py` (scansione AST) |
| 4 | I tipi di `contracts/motore.py` fanno andata e ritorno e rifiutano i campi non validi; un campo sconosciuto in lettura è ignorato | `tests/contracts/test_motore_contratti.py` |
| 5 | Ogni migrazione va su, giù, su, e la versione in `PRAGMA user_version` torna quella giusta; un dato con versione più nuova si apre in sola lettura | `test_migrazioni_su_giu_su` |
| 6 | «Come si aggiunge una funzione»: il diff di un plugin finto tocca solo i percorsi ammessi (1 file nuovo, 1 riga di registro, 1 di flag, soglie, test) e il plugin gira | `test_aggiunta_plugin_senza_toccare_il_nucleo` |
| 7 | Il triage classifica un insieme fisso di 20 domande del quaderno col tipo atteso; tipo incerto = informazione mancante | `test_triage_insieme_fisso` |
| 8 | Una domanda già risolta nel profilo o nel quaderno non arriva in `OwnerInbox` | `test_domanda_gia_decisa_non_si_accoda` |
| 9 | Con orologio finto, a scadenza la consigliata è scelta, la riga nel ledger porta «deciso, da confermare», e il lavoro indipendente prosegue | `test_regola_dell_ora` |
| 10 | Per ogni categoria che non scade mai (idee, spec, dipendenze, regole, segreti, storia, cancellazioni, spesa, irreversibili, approvazioni riservate, informazioni senza opzione) la scadenza ferma solo quel ramo: un caso per categoria | `test_scadenza_ramo_riservato_si_ferma` |
| 11 | Se il capo cambia una decisione automatica, il run torna alla fase spec con l'elenco delle tappe toccate e riparte solo con l'ok del capo | `test_conferma_che_cambia_riapre_i_dipendenti` |
| 12 | Previsione: sotto 10 previsioni risolte o con limite di Wilson < 0,7 il motore chiede sempre; sopra le soglie decide una preferenza ma mai un'approvazione | `test_previsione_soglie_e_riservati` |
| 13 | Un fatto nuovo chiude il vecchio con `valido_fino`; la ricerca restituisce solo i fatti validi alla data | `test_preferenze_fatti_datati` |
| 14 | La spec generata senza una sezione obbligatoria o con un criterio senza test è rifiutata | `test_spec_sezioni_obbligatorie` |
| 15 | Il piano rifiuta due tappe parallele che toccano lo stesso file e un ciclo di dipendenze | `test_piano_file_disgiunti_e_aciclico` |
| 16 | `Forge` finto: crea worktree, branch, commit, push e PR in cartelle temporanee; nessuna chiamata a `shell=True` né a `subprocess` fuori da `run_program` | `test_forge_senza_shell` (scansione AST) |
| 17 | Ogni testo verso GitHub passa da `egress.outbound`; il test AST di punto unico resta verde con il nuovo modulo | `tests/test_egress_choke.py` (esteso) |
| 18 | `decidi_unione`, stessi casi di `controlli_pr.esito` (`scripts/controlli_pr.py:56`): bozza = no; controlli in corso = attendi; N verdi attesi, ciascuna versione con push e pull_request = unisci; un solo rosso con gli altri verdi = rilancia; altri casi = no | `test_decidi_unione` |
| 19 | Lo strumento `unisci` non accetta `--no-verify` né merge senza `decidi_unione` verde e revisione; l'unione automatica (domanda 9, decisa) avviene solo con le quattro condizioni (CI verdi, nessun difetto ALTA, nessun file protetto, tetto di spesa rispettato), altrimenti chiede | `test_unisci_non_aggirabile`, `test_unione_automatica_quattro_condizioni` |
| 20 | Gli stessi comandi che oggi blocca `bash_guard.py` sono rifiutati dal catalogo strumenti | `test_guardie_comandi_vietati` |
| 21 | Due rossi con la stessa impronta e correzioni diverse = stop con rapporto; due giri senza progresso = stop | `test_ciclo_correzione_stop` |
| 22 | Dopo un riavvio simulato, un Progetto-run con una tappa a metà riprende dall'ultimo checkpoint senza rifare la tappa già `closed` | `test_ripresa_dopo_riavvio` |
| 23 | Superato il tetto di spesa del progetto, nessuna sessione nuova parte e quelle in corso si fermano con la riga nel ledger; superato 1 € (`motore.tetto_tappa_eur`) su una tappa, quella tappa si ferma con la riga nel ledger | `test_tetto_di_spesa` |
| 24 | Il revisore è un ruolo diverso dall'autore (`assert_distinct_roles`), non riceve la conversazione dell'autore, e al terzo giro con difetti aperti il motore si ferma | `test_revisore_indipendente_e_tetto_giri` |
| 25 | Un diff che tocca un modulo autorevole o un percorso protetto (modifica o cancellazione di file esistenti sotto `tests/` e `schemas/`, `.github/`, hook, `AGENTS.md`, `durable.py`, `contracts/work_order.py`, `motore/{protetti,unisci,forge}.py`, `motore/forge_adattatori/`, ...); i file nuovi sotto `tests/` e `schemas/` non lo fanno scattare produce sempre una domanda al capo, mai un'unione automatica | `test_moduli_autorevoli_chiedono_al_capo` |
| 26 | «Fine pulita»: con branch o worktree residui il progetto non passa a `closed` | `test_fine_pulita` |
| 27 | Retrospettiva: un errore senza controllo resta «proposta»; con controllo diventa regola | `test_errore_regola_controllo` |
| 28 | Percorso A-Z con tutti i finti: idea, domande, spec, piano, 2 tappe in parallelo, una con un rosso ripetuto, unione, fino a `human_approval` (nell'MVP; la chiusura è provata con MZ7) | `tests/motore/test_a_z_finto.py` |
| 29 | Ogni azione del motore lascia una riga nel ledger e `Ledger.verify` (`ledger.py:294`) resta valido | `test_ledger_verificabile` |
| 30 | Nessun segreto compare in ledger, log, prompt e diff dei test (vault finto con valore sentinella) | `test_nessun_segreto_in_uscita` |
| 31 | Il controllo anti «verde ad arte» blocca l'unione automatica se il diff cancella test, fa calare il conteggio dei test, aggiunge `skip`/`xfail` o abbassa una soglia | `test_anti_verde_ad_arte` |
| 32 | Push e PR senza il permesso `github_scrittura` sono rifiutati; con ASK ogni push chiede; **per decisione del capo (domanda 9; emendamenti di Progetti 5.3, `:359`, `:665` applicati)** l'allentamento vale sui branch `tappa/*`, e mai su altri branch né su `main` | `test_push_pr_permesso_ask` |
| 33 | Il profilo delle preferenze non compare in nessun testo verso modelli, git o GitHub oltre al fatto necessario | `test_profilo_resta_locale` |
| 34 | Un prompt del motore con un valore sentinella (segreto finto) esce redatto dal percorso `AgentExecutor` → `providers.run` → `egress.outbound` (trasporto finto); un test AST fallisce se il motore importa `ProviderExecutor` finché `_post` non passa da `egress.outbound` | `test_prompt_motore_esce_redatto`, `test_motore_non_usa_provider_executor` |
| 35 | Il motore non avvia una sessione CLI su un progetto senza il consenso del capo per quell'agente e quel provider: la sessione non parte e il motore crea la domanda in `OwnerInbox`; con il consenso parte. Il caso con valore sentinella nel prompt di sessione è coperto dal criterio 32 di AS | `test_sessione_cli_senza_consenso` |
| 36 | Plugin esterni: un plugin finto dichiarato in un `entry_points` finto del gruppo `ryzhuk_os.motore` è scoperto ma non eseguito finché il capo non lo approva; dopo l'ok esegue solo col `Contesto`; con `versione_contratto` maggiore è rifiutato; con il flag `motore_plugin_esterni` spento non è scoperto; un plugin con licenza restrittiva è approvabile e genera l'avviso «contatta l'autore»; dopo un riavvio simulato l'approvazione resta e un plugin non approvato resta fermo | `test_plugin_esterno_scoperto_e_approvato` |
| 37 | Catalogo: ogni voce ha nome, descrizione e utilità non vuote; con l'orologio finto avanzato di `motore.catalogo_giorni` il motore crea una sola tappa «aggiorna il catalogo»; nessuna installazione automatica | `test_catalogo_voci_e_aggiornamento` |
| 38 | Un solo test di contratto, parametrizzato sugli adattatori presenti (ogni tappa MZ4a/b/f/g/h aggiunge il proprio parametro; all'MVP: `github`, `locale`; a regime anche `gitea`, `forgejo`, `gitlab`, `bitbucket`) con trasporto finto: stesse operazioni e stessa forma d'esito; un'operazione non supportata (PR sul `locale`) è dichiarata da `capacita()`, mai simulata; nessun testo esce senza `egress.outbound`; nessun `shell=True` | `test_forge_contratto_tutti_gli_adattatori` |
| 39 | Ogni domanda del triage e ogni esito di tappa scrive un esempio in `esempi_motore`, redatto (valore sentinella assente) e valido contro lo schema | `test_esempi_raccolti_e_redatti` |
| 40 | `pyproject.toml` non elenca `alembic`, `sqlalchemy` né `dspy`; il runner porta `user_version` da N a N+1 | `test_nessuna_libreria_migrazioni_e_dspy` |
| 41 | (L1) Un agente finto stampa «usage limit reached, resets 15:00»: con l'orologio finto la tappa continua sulla seconda coppia della `provider.catena_ripiego` entro un ciclo del gestore e alle 15:00 la prima torna disponibile; senza catena una sola domanda al capo, nessuna pausa e ripresa a raffica | `tests/motore/test_quota_ripiego.py` |
| 42 | (L2) Con riavvio simulato (store su disco, processo nuovo) una tappa a metà torna `running` senza clic entro un ciclo del gestore e senza rifare le tappe `closed`; la voce di Windows non si crea senza l'ok del capo | `test_ripresa_all_avvio` |
| 43 | (L3) Due tappe finte che toccano righe vicine dello stesso file: la seconda viene aggiornata e unita senza clic; con un conflitto vero nasce una tappa di risoluzione e dopo 2 tentativi una domanda alla regia (non al capo); un file toccato e non dichiarato blocca l'unione automatica; nessun `push --force` | `test_aggiorna_branch_conflitti` |
| 44 | (L4) Un agente finto che ripete lo stesso output per 30 minuti (orologio finto) è fermato e sostituito; un agente in pausa R1 è ripreso o sostituito, non resta `paused`; al terzo blocco il rapporto va al capo | `tests/ambienti/test_r7_senza_progresso.py` |
| 45 | (L5) Un `pip install` finto rifiutato dal proxy produce **una** domanda con pacchetto e host e ferma solo quel ramo; un pacchetto che non si installa scrive l'alternativa nel ledger | `test_dipendenze_non_installabili` |
| 46 | (L6) Un piano con un segreto assente dal vault non passa a `approved` senza la domanda; le domande «informazione mancante» arrivano in un solo gruppo; nessuna tappa parte e poi si ferma per quel segreto | `test_preflight_risorse` |
| 47 | (L7) Le tappe a rischio alto ricevono Opus; una coppia senza consenso A10 o in quota esaurita non è mai scelta | `test_assegnazione` |
| 48 | (L8) Un check finto «runner lost» è rilanciato (massimo 2, attesa crescente) e non conta in `rossi_uguali_max`; due rossi di codice uguali si fermano come prima; la sola prova locale non basta all'unione automatica | `test_rosso_infrastruttura` |
| 49 | (L9) Al 100 % del tetto di 1 € la tappa va in pausa, nasce una domanda «spesa» non scadente con due opzioni e le altre tappe continuano | `tests/motore/test_tetto_tappa.py` |
| 50 | (L10) Il percorso A-Z del criterio 28 arriva a «fine pulita» con documenti dallo store (MZ7 dentro l'MVP) | `test_percorso_az_fine_pulita` |

## 8. Decisioni del capo (10/12/2026, tutte chiuse)

Nessuna domanda resta aperta; il corpo dello spec è allineato a queste scelte.

1. **Come si aggiungono i plugin.** Decisa (capo 10/12/2026): registro interno **e** plugin esterni subito, come librerie Python (`entry_points`), più un catalogo di plugin consigliati aggiornato periodicamente, con descrizione e utilità (sez. 2.2 e 3.7).
2. **Autonomia sulle decisioni.** Decisa (capo 10/12/2026): il motore decide da solo le tecniche e le preferenze con previsione sicura e chiede il resto; approvazioni di idea, spec e prodotto sempre al capo (sez. 3.2).
3. **Domanda senza risposta oltre la scadenza.** Decisa (capo 10/12/2026): 1 ora, poi la consigliata «da confermare»; restano escluse le categorie della sez. 3.3.
4. **Librerie.** Decisa (capo 10/12/2026): nessuna ora (né Alembic né DSPy). DSPy dopo l'MVP, con una metrica; il piano raccoglie gli esempi (domande ed esiti) da subito; migrazioni con un runner piccolo su `PRAGMA user_version` (sez. 2.5 e 3.9). Playwright resta un extra facoltativo (`browser`).
5. **Forge.** Decisa (capo 10/12/2026): tutte (GitHub, locale, Gitea, Forgejo/Codeberg, GitLab, Bitbucket) dietro un'unica interfaccia `Forge` con un adattatore per provider (sez. 3.8).
6. **Tetto di spesa.** Decisa (capo 10/12/2026): il mensile da 10 € già deciso più 1 € per tappa.
7. **Giri di critica.** Decisa (capo 10/12/2026): 3 (come oggi), poi scrive al capo.
8. **Quando si collauda.** Decisa (capo 10/12/2026): l'MVP si chiude con test e una prova su un progetto finto in CI; il collaudo reale solo a motore finito.
9. **Autonomia di push, PR e unione.** Decisa (capo 10/12/2026): allentamento sui soli branch `tappa/*`. Push e PR sono automatici; l'unione è automatica solo se i controlli CI sono verdi, la revisione indipendente non ha difetti ALTA, il diff non tocca file protetti e il tetto di spesa è rispettato; altrimenti chiede. Approvati gli emendamenti allo spec Progetti (5.3, `:359`, `:665`, ora applicati nel suo file) e l'allineamento delle righe `github_scrittura` e `unione` della tabella di sez. 4 di questo spec.
10. **Quarto giro di critica.** Decisa (capo 10/12/2026): un solo giro mirato (correzione delle risposte e critico fresco sul solo delta).

## 9. Spec figli e fuori scopo

Spec figli, ognuno con domande e ok propri prima della sua tappa:
| Sigla | Titolo | Funzioni |
|---|---|---|
| MZ1 | Domande, triage e regola dell'ora | F3, F4, F6 |
| MZ2 | Profilo delle preferenze e previsione | F5 |
| MZ3 | Fasi di documento: riuso, spec, piano | F7, F8, F9 |
| MZ4a-c, MZ4e | Forge senza shell (git, `gh`, CI), unione, guardie | F10, F13, F15, F22 |
| MZ4f-h | Adattatori Forge Gitea, Forgejo, GitLab, Bitbucket (dopo l'MVP) | F26 |
| MZ4d | Ripresa dopo riavvio | F19 |
| MZ5 | Esecuzione della tappa: correzione, spesa, prompt filtrati | F11, F12, F20 |
| MZ6a, MZ6 | Revisore indipendente (minimo) e critico | F14 |
| MZ8 | Collaudo nel browser | F17 |
| MZ9 | Vista del capo e rotte | F21 |
| MZ10 | Auto-miglioramento, retrospettive, ADR | F23 |
| MZ11 | Sviluppo di sé e moduli protetti | F24 |
| MZ12 | Plugin esterni e catalogo consigliato | F25 |
| MZ13 | DSPy dopo l'MVP (esempi, metrica, ottimizzazione) | F27 |
MZ0a e MZ0b sono in questo spec; MZ7 (rilascio e chiusura) è abbastanza piccola da non avere un figlio: la copre il piano.

Fuori scopo: uso da telefono, vendita, Temporal/DBOS/Hatchet (servizi da far girare; `durable.py` basta per uso
personale, da rivalutare solo con più macchine), scrittura di un nuovo agente di codice, un server Gitea installato e gestito da Ryzhuk come progetto a sé (l'adattatore Gitea invece c'è, sez. 3.8).
Rischi noti: (1) la ripresa dopo riavvio oggi ha prove che falliscono (STATO-SVILUPPO): la sistema la tappa MZ4d, prima di MZ5;
(2) manca una prova con modello vero fino alla fine di una missione (STATO): arriva solo con il collaudo reale a motore finito; (3) il collaudo con
Playwright ha costo di manutenzione dei test: gli scenari si salvano e girano senza modello dopo la prima volta;
(4) `server.py` e `index.html` sono file caldi: le tappe che li toccano vanno in serie.
Fonti non verificate: `soddisfazione.py`, `autocritica.py` e `limiti.py` (fuori repo) sono stati letti solo per l'elenco
delle funzioni; prima di copiarli si legge il corpo.
