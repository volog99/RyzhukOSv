# Motore del progetto dalla A alla Z — spec madre di design (10/12/2026)

Stato: **da approvare dal capo** (fase 3 del flusso, solo documenti). Spec madre: le funzioni grosse diventano spec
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
`WorkOrderStatus`, **senza stati nuovi**.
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
rompe prima del danno. Il ritorno per un rifiuto è `rolled_back -> planned` (esiste: `durable.py:126`).

Persistenza: `WorkflowStore` (`durable.py:307`) tiene transizioni, coda, idempotenza (`transition_by_idempotency`:646),
compensazioni (`save_compensation`:664). Il nucleo aggiunge solo due tabelle nello `Store` (`projects_runs`,
`stage_runs`), con migrazione numerata (sezione 2.5).

### 2.2 Fasi e funzioni come plugin: registro interno

Scelta (motivata): **registro interno esplicito, con `importlib.metadata.entry_points` solo come ingresso facoltativo
spento**.
- Interfaccia: un `typing.Protocol` `MotorePlugin` in `ryzhuk_os/motore/protocollo.py` (come `AgentExecutor` in
  `execution_engine.py:32`, stesso stile del progetto).
- Registro: `ryzhuk_os/motore/registro.py`, un dizionario `nome -> plugin` con `register()`, ordine e dipendenze dichiarate.
  Segue il modello già usato in `ToolCatalog.register` (`tool_catalog.py:422`) e `ConnectorRuntime.register_adapter`
  (`connector_runtime.py:48`).
- Perché non solo `entry_points`: scopre pacchetti installati con pip, e ogni pacchetto trovato è codice eseguito; in un
  prodotto che tratta codice altrui come non fidato (Progetti, sez. 7) la scoperta automatica è un rischio senza ritorno.
  Non è usato oggi in `ryzhuk_os/` (grep: solo `importlib.metadata` per la versione, `cli.py:183`, `server.py:3019`).
- Perché non pluggy: sarebbe una dipendenza nuova per ciò che il registro fa in ~80 righe.
- `entry_points(group="ryzhuk_os.motore")` (con `group=` valido da Python 3.10) c'è come ingresso **spento di default**,
  acceso solo con il flag `motore_plugin_esterni` e con l'ok del capo per ogni plugin (`skill_plugin_manager.py:56`
  ha già gli stati discover, verify, approve, install: si riusa quel percorso).

```
class MotorePlugin(Protocol):
    nome: str               # identificatore stabile, es. "fase.spec"
    versione_contratto: int # versione del contratto che il plugin parla
    ruolo: str              # "fase" | "controllo" | "adattatore" | "regola"
    def dichiara(self) -> Dichiarazione: ...   # ingressi, uscite, permessi, flag
    def esegui(self, ctx: Contesto) -> Esito: ...  # puro rispetto al nucleo: legge e scrive solo via ctx
```
`Contesto` è l'unica porta verso il resto: `store`, `gate`, `ledger`, `inbox`, `clock`, `run_program`, `egress`. Un plugin
non importa i moduli autorevoli. Così si aggiunge una funzione senza toccare gli interni degli altri (regola di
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
`motore.giri_critica_max`, `motore.rossi_uguali_max`). Le soglie sono del capo: nessun plugin le cambia da solo.

### 2.5 Flag, migrazioni, compatibilità

- **Flag.** `feature_flags.py` (`DEFAULTS` riga 15, `enabled`:36, `set_flag`:44, `reset`:52) ha già default spento,
  flag sconosciuto = spento, rollback con `reset`. Si aggiungono `motore_progetto` (nucleo) e un flag per funzione
  (`motore_triage`, `motore_git`, …). Ogni plugin dichiara il proprio flag; spento, il registro non lo esegue.
- **Migrazioni.** `Store._migrate` (`store.py:694`) sa solo aggiungere colonne, senza numero di versione (lo dice il suo
  docstring). Per il nucleo serve di più: nuovo `ryzhuk_os/migrazioni.py` (~100 righe), migrazioni numerate con `su()` e
  `giu()`, versione in `PRAGMA user_version`, ogni migrazione provata in avanti, indietro e di nuovo avanti (criterio 5).
  Alembic non serve (richiede SQLAlchemy): domanda 4.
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

**5 file senza cambi di contratto, 8 con.** Se un'aggiunta richiede di toccare il nucleo o un altro plugin, è un difetto
del disegno e si apre una nota in `docs/ottimizzazione/errori.md`. Una funzione rimossa si spegne col flag e si cancella
da `PREDEFINITI` più il file: nessun altro modulo la nomina.

## 3. Catalogo delle funzioni

Priorità: **P0** = senza, il flusso non gira; **P1** = serve per «senza interruzioni» ma il flusso gira anche senza;
**P2** = migliora il motore stesso. Tutti i file:riga sono su `main` = `282aa98`. «Spec figlio»: sigla in sezione 9.

| ID | Funzione | Esiste già (file:riga) | Manca | Pri | Figlio |
|---|---|---|---|---|---|
| F1 | Nucleo: Progetto-run e tappe sugli stati | `WorkOrderStatus` `contracts/work_order.py:41`; `TRANSITIONS` `durable.py:92`; `WorkOrderEngine` `work_orders.py:145`; `WorkflowStore` `durable.py:307` | `fasi.json`, tabelle `projects_runs` e `stage_runs`, legame tappa-branch-PR-spec | P0 | MZ0 (qui) |
| F2 | Registro dei plugin, contratti, flag, migrazioni | `feature_flags.py:15`; `ToolCatalog.register` `tool_catalog.py:422`; `store.py:694` | `motore/protocollo.py`, `registro.py`, `migrazioni.py` | P0 | MZ0 (qui) |
| F3 | Fase idea e domande | `intake_from_request` `intake.py:54`; `waiting_input` `durable.py:122` | brief con domande chiuse e marcatori `[DA CHIARIRE]` (idea Spec Kit) | P0 | MZ1 |
| F4 | Triage: preferenza, tecnica, informazione mancante | `OwnerInbox` `owner_inbox.py:39`; nessun classificatore (grep) | classificatore e regola «chi risponde» (sez. 3.1) | P0 | MZ1 |
| F5 | Profilo delle preferenze che impara | `HierarchicalMemory` `hierarchical_memory.py:119`; `curate_candidates` `memory_curator.py:398`; nessun archivio delle preferenze (grep) | fatti datati con `valido_da`/`valido_fino`, previsione e misura (sez. 3.2) | P1 | MZ2 |
| F6 | Regola dell'ora: «deciso, da confermare» | `ScheduledJob` `contracts/schedule.py:35`; `InboxItem.expires_at` `owner_inbox.py:26`; regola scritta in `quaderno.md` (10/12) | scadenza, scelta della consigliata, etichetta e conferma (sez. 3.3) | P0 | MZ1 |
| F7 | Fase riuso | agente `.claude/agents/ricercatore-riuso.md`; `scripts/verifica_riuso.py`; `ProjectIntelligenceService` (spec Progetti) | uscita tipizzata (tabella con licenza), controllo automatico | P1 | MZ3 |
| F8 | Fase spec con principi fissi | `templates.render` `templates.py:37`; principi in `AGENTS.md` | `schemas/motore/principi.json`, sezioni obbligatorie, coerenza spec-piano, criteri nella forma «quando X, il sistema Y» | P0 | MZ3 |
| F9 | Piano a tappe con registro | `DependencyScheduler` `scheduler.py:40`; `DynamicWorkflow` `dynamic_workflow.py:48`; piani in `docs/superpowers/plans/` | modello `Piano`/`Tappa` (id, dipendenze, file toccati, stato, PR), registro generato | P0 | MZ3 |
| F10 | Adattatore git, GitHub, Gitea senza shell, con lettura della CI | `run_program` `bridge_process.py:163`; `Worktree` `worktree.py:38` (solo cartella); `egress.outbound` `egress.py:558`; nessun `git`/`gh` nel codice (grep, spec Progetti PG4/PG10) | `motore/forge.py`: `Protocol Forge` con `GitHubGh` e `Gitea`, `git worktree`, branch, commit, push, PR, lettura dei check | P0 | MZ4 |
| F11 | Esecuzione della tappa in ambiente e sessione | `ExecutionEngine` `execution_engine.py:61`; `LeadAgent.dispatch` `lead_agent.py:148`; ambienti e sessioni: spec AS | solo il collegamento: una tappa chiede un ambiente e una sessione e li riceve (porta `AmbienteSessioni`) | P0 | MZ5, AS4 |
| F12 | Ciclo di correzione con stop dopo 2 rossi uguali | `StructuredFailure` `contracts/development.py:90` (letto da inventario, non riaperto); regola `AGENTS.md` «Stop e prove» | impronta del rosso, contatore, stop e rapporto (sez. 3.4) | P0 | MZ5 |
| F13 | Verifica: CI, decisione di unione | `scripts/controlli_pr.py` (`esito`:56, `runs`:80, `expected`:25); `ReleaseGate.evaluate` `release_gate.py:33`; `quality_gate.evaluate` `quality_gate.py:31` | `decidi_unione(checks)` puro nel prodotto, N controlli attesi da configurazione | P0 | MZ4 |
| F14 | Revisore indipendente e critico fresco, con limite di giri | `assert_distinct_roles` `governor.py:100`; `requires_independent_review` `governor.py:95`; agenti `revisore-pr.md`, `critico-spec`; `MAX_GIRI = 3` in `agent_guard.py:43` (fuori repo) | `Revisione` tipizzata, sessione nuova a ogni giro, tetto 3, escalation al capo (sez. 3.5) | P1 | MZ6 |
| F15 | Unione | `scripts/unisci-tappa.sh`, `bash_guard.py` (regole d'oggi) | strumento `unisci` che non espone `--no-verify` né unione libera; permesso `unione` | P0 | MZ4 |
| F16 | Rilascio | `ReleasePlane.candidate`/`promote` `release_plane.py:66,85` | collegamento a `main`/tag del progetto e «fine pulita» (main = origin/main, nessun worktree) | P1 | MZ7 |
| F17 | Collaudo nel browser (Playwright) | `playwright` in `pyproject.toml:28` (extra `browser`), `THIRD_PARTY_NOTICES.md:53`; `scripts/run_browser_suite.py`; nessun uso in `ryzhuk_os/` (grep: solo `catalog.py:148`, `agent_orchestrator.py:367`) | scenari salvati, tracce e schermate come prove, confronto visivo, riparazione di test rotti | P1 | MZ8 |
| F18 | Chiusura: documenti, roadmap, errori, retrospettiva | `FailureCatalog` `failure_memory.py:231` (`parse_catalog`:155, `render_catalog`:208); `scripts/riunisci_errori.py`, `controlla_errori.py` | generatore dei documenti dallo store, registro errori con regola e controllo | P1 | MZ7 |
| F19 | Recupero delle missioni e ripresa dopo il riavvio | `DurableExecutionCoordinator.recover` `durable_execution.py:287`; `Mission.resume` `mission.py:878`; `ResumePacket` `long_running_runtime.py:97`; STATO: prove di ripresa che falliscono | ripresa del Progetto-run e delle tappe, nota di passaggio, test di riavvio | P0 | MZ5 |
| F20 | Spesa e limiti d'uso | `monthly_cap_eur` `cost_governor.py:217`; `Gate.over_budget` `gate.py:82`; `Store.spent_month` `store.py:1092`; `alerts.Budget` `alerts.py:163`; `limiti.py` (fuori repo) | tetto per progetto e per tappa, finestre d'uso, stop e ripresa al rientro | P0 | MZ5 |
| F21 | Osservabilità per il capo | `ControlTower` `control_tower.py:20`; `LeadAgent.tower` `lead_agent.py:230`; `snapshot` `server.py:429` | vista «dove siamo», domande aperte, spesa, decisioni automatiche | P1 | MZ9 |
| F22 | Guardie dei comandi vietati nel prodotto | hook `bash_guard.py`, `stop_guard.py` (solo Claude Code); `Gate.check` `gate.py:115` | stesso elenco come regole del catalogo strumenti, non come hook | P0 | MZ4 |
| F23 | Auto-miglioramento: retrospettive in regole e controlli, ADR | `ImprovementLoop` `improvement_loop.py:36`; `Governor.propose` `governor.py:146`; flag `self_improvement` `feature_flags.py` | retrospettiva a campi, «errore → regola → controllo», ADR (modello MADR riscritto), metriche | P2 | MZ10 |
| F24 | Ryzhuk OS sviluppa se stesso | tutto sopra; `Gate`, `permissions.py` | lista dei moduli autorevoli protetti, tappa «su se stesso» con ok del capo (sez. 3.6) | P2 | MZ11 |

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
- Vale solo per le preferenze e le informazioni con un'opzione sicura. Per approvazioni riservate (sez. 3.2) e
  informazioni senza opzione (un nome, una chiave) il lavoro **si ferma su quel ramo** e va avanti sugli altri.
- Il capo conferma o cambia dalla plancia: se cambia, il motore ripercorre ciò che dipendeva da quella scelta
  (`rolled_back -> planned`, `durable.py:126`) e lo dice con un elenco. Una decisione automatica mai confermata dopo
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
  `AGENTS.md`), né `egress.py`, né i propri controlli (`controlli_pr.py`, `unisci`). Un lavoro che li tocca diventa una
  domanda **sempre** al capo, con il diff e la revisione indipendente.
- Il progetto «Ryzhuk OS» è un progetto come gli altri: stesso nucleo, ambiente in worktree, tappe con PR; la plancia in
  esecuzione non si riavvia da sola su codice nuovo (il capo la riavvia).
- Retrospettiva (F23): a fine blocco il motore compila i campi (consumo, sprechi, errori, ottimizzazioni); ogni errore
  produce una proposta «errore → regola → controllo automatico» (`failure_memory.py`, `ImprovementLoop.propose`,
  `improvement_loop.py:57`). Una regola senza controllo resta «proposta». Misure: domande risparmiate, giri di critica
  medi, rossi ripetuti, costo per tappa.
- ADR: le decisioni di disegno diventano file `docs/adr/NNNN-titolo.md` col modello MADR riscritto (contesto, opzioni,
  esito); licenza di MADR non rilevata da GitHub (NOASSERTION): non si copia il testo.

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
| Commit, push su un branch di tappa | sì | sì | no | solo nel proprio ambiente | consentito |
| Aprire e aggiornare PR | sì | sì | no | no | consentito, testi via `egress.outbound` |
| Unire una PR | sì | sì, solo con la decisione `decidi_unione` verde e revisione | no | no | chiedi (`unione`, nuovo permesso) |
| Scrivere fuori dal progetto, toccare moduli autorevoli | sì, con ok per ogni volta | no | no | no | vietato |
| Spesa oltre il tetto | solo il capo lo alza | no | ferma tutto | no | blocco |
| Lasciare una decisione «da confermare» | conferma | sì | no | no | consentito, etichettata |

**Privacy (come nello spec Progetti, sez. 7.4).**
| Dato | Dove può stare | Può uscire? |
|---|---|---|
| Codice del progetto del capo | disco locale, ambiente della tappa | verso il modello solo come estratto e solo dopo `files.is_sensitive` (`files.py:58`) e `egress.outbound` |
| Codice di progetti altrui | solo in lettura nell'ambiente | non fidato: mai eseguito fuori recinto (Progetti sez. 7.1) |
| Segreti (token GitHub, chiavi API) | solo `vault.py` e `store.add_credential` (`store.py:798`) | mai nei log, nei prompt, nei diff; i plugin ricevono un riferimento, non il valore |
| Risposte e preferenze del capo | `Store` locale | non escono; nei prompt solo il fatto che serve alla domanda |
| Testi verso GitHub (titoli PR, commenti) | generati dagli agenti | solo attraverso `egress.outbound` (`egress.py:558`), test AST di punto unico già in `tests/test_egress_choke.py` |
| Tracce e schermate del collaudo | cartella `data/` (non si committa mai) | no; si redigono i campi sensibili prima di salvarle |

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
| MZ0 | Nucleo: contratti `motore.py`, schemi, `fasi.json`, registro e protocollo dei plugin, `migrazioni.py`, flag, soglie, test di contratto | F1, F2 | spec approvato | medio | Opus |
| MZ1 | Domande: `Domanda`, triage, regola dell'ora, accodamento in `OwnerInbox` (reso durevole: dal costruttore `owner_inbox.py:40` sembra in memoria, non verificato) | F3, F4, F6 | MZ0 | medio | Sonnet |
| MZ2 | Profilo preferenze: fatti datati, importazione dal quaderno, previsione e misura | F5 | MZ1 | basso | Sonnet |
| MZ3 | Fasi di documento: riuso, spec con principi fissi, piano a tappe con registro, generatori da `templates.render` | F7, F8, F9 | MZ0 | basso | Sonnet |
| MZ4 | Forge senza shell: `git`, `gh`, `Gitea`, lettura CI, `decidi_unione`, strumento `unisci`, guardie dei comandi vietati | F10, F13, F15, F22 | MZ0, PG0b (fatto: #44-#47), PG4 (`run_text_program`) | alto | Opus |
| MZ5 | Esecuzione di una tappa: porta `AmbienteSessioni`, ciclo di correzione, ripresa dopo riavvio, tetti di spesa | F11, F12, F19, F20 | MZ4, AS1, AS4 | alto | Opus |
| MZ6 | Revisore indipendente e critico fresco, tetto giri | F14 | MZ5 | medio | Sonnet |
| MZ7 | Rilascio e chiusura: «fine pulita», documenti dallo store, registro errori | F16, F18 | MZ5 | medio | Sonnet |
| MZ8 | Collaudo nel browser: scenari salvati, prove, confronto visivo | F17 | MZ7 | medio | Sonnet |
| MZ9 | Vista del capo e rotte `/api/motore`, eventi, domande in plancia | F21 | MZ1, MZ5, S15b | medio (file caldi `server.py`, `index.html`) | Sonnet |
| MZ10 | Auto-miglioramento: retrospettiva, regola e controllo, ADR | F23 | MZ7 | basso | Sonnet |
| MZ11 | Sviluppo di sé: elenco dei moduli protetti, tappa «su se stesso» | F24 | MZ6, MZ10 | alto | Opus |

**MVP, il percorso più corto per un progetto vero dalla A alla Z:** MZ0 → MZ1 → MZ3 → MZ4 → MZ5 (con AS1, AS4 dallo spec
Ambienti). Con questo il capo dà un'idea, risponde solo alle domande di preferenza o di dato mancante, e il motore
produce spec, piano, tappe con PR, CI letta e unione decisa, riprendendo dopo un riavvio. Mancano ancora (quindi si
fanno a mano come oggi) revisore automatico (MZ6), chiusura (MZ7) e collaudo (MZ8). Prima di MZ6-MZ11 si prova l'MVP su un
progetto vero piccolo e si scrive cosa non va. Le tappe MZ5 e MZ9 toccano `server.py`/`index.html` o l'esecuzione: in
serie con le tappe PG e S che li toccano. MZ4 può partire in parallelo a MZ1-MZ3 (file disgiunti).

## 7. Criteri verificabili

Ognuno ha il suo test (`tests/motore/` salvo dove indicato). Nessuno usa rete o token.

| # | Criterio | Test |
|---|---|---|
| 1 | Ogni fase di `fasi.json` ha uno stato di `WorkOrderStatus` e il passaggio tra fasi consecutive è ammesso da `TRANSITIONS` | `test_fasi_coerenti_con_transizioni` |
| 2 | Un plugin si registra, si esegue solo con il flag acceso, e un plugin con `versione_contratto` maggiore è rifiutato | `test_registro_flag_e_versione` |
| 3 | Per ogni plugin del registro: dichiarazione e esito validi contro lo schema, nessun import dei moduli autorevoli | `tests/contracts/test_motore_plugin_contratto.py` (scansione AST) |
| 4 | I tipi di `contracts/motore.py` fanno andata e ritorno e rifiutano i campi non validi; un campo sconosciuto in lettura è ignorato | `tests/contracts/test_motore_contratti.py` |
| 5 | Ogni migrazione va su, giù, su, e la versione in `PRAGMA user_version` torna quella giusta; un dato con versione più nuova si apre in sola lettura | `test_migrazioni_su_giu_su` |
| 6 | «Come si aggiunge una funzione»: un plugin finto aggiunto con 1 file nuovo, 1 riga di registro e 1 di flag gira senza modificare altri file del motore | `test_aggiunta_plugin_senza_toccare_il_nucleo` |
| 7 | Il triage classifica un insieme fisso di 20 domande del quaderno col tipo atteso; tipo incerto = informazione mancante | `test_triage_insieme_fisso` |
| 8 | Una domanda già risolta nel profilo o nel quaderno non arriva in `OwnerInbox` | `test_domanda_gia_decisa_non_si_accoda` |
| 9 | Con orologio finto, a scadenza la consigliata è scelta, la riga nel ledger porta «deciso, da confermare», e il lavoro indipendente prosegue | `test_regola_dell_ora` |
| 10 | Per approvazioni riservate e informazioni senza opzione la scadenza ferma solo quel ramo | `test_scadenza_ramo_riservato_si_ferma` |
| 11 | Se il capo cambia una decisione automatica, le tappe che ne dipendevano tornano a `planned` e sono elencate | `test_conferma_che_cambia_riapre_i_dipendenti` |
| 12 | Previsione: sotto 10 previsioni risolte o con limite di Wilson < 0,7 il motore chiede sempre; sopra le soglie decide una preferenza ma mai un'approvazione | `test_previsione_soglie_e_riservati` |
| 13 | Un fatto nuovo chiude il vecchio con `valido_fino`; la ricerca restituisce solo i fatti validi alla data | `test_preferenze_fatti_datati` |
| 14 | La spec generata senza una sezione obbligatoria o con un criterio senza test è rifiutata | `test_spec_sezioni_obbligatorie` |
| 15 | Il piano rifiuta due tappe parallele che toccano lo stesso file e un ciclo di dipendenze | `test_piano_file_disgiunti_e_aciclico` |
| 16 | `Forge` finto: crea worktree, branch, commit, push e PR in cartelle temporanee; nessuna chiamata a `shell=True` né a `subprocess` fuori da `run_program` | `test_forge_senza_shell` (scansione AST) |
| 17 | Ogni testo verso GitHub passa da `egress.outbound`; il test AST di punto unico resta verde con il nuovo modulo | `tests/test_egress_choke.py` (esteso) |
| 18 | `decidi_unione`, stessi casi di `controlli_pr.esito` (`scripts/controlli_pr.py:56`): bozza = no; controlli in corso = attendi; N verdi attesi, ciascuna versione con push e pull_request = unisci; un solo rosso con gli altri verdi = rilancia; altri casi = no | `test_decidi_unione` |
| 19 | Lo strumento `unisci` non accetta `--no-verify` né merge senza `decidi_unione` verde e revisione | `test_unisci_non_aggirabile` |
| 20 | Gli stessi comandi che oggi blocca `bash_guard.py` sono rifiutati dal catalogo strumenti | `test_guardie_comandi_vietati` |
| 21 | Due rossi con la stessa impronta e correzioni diverse = stop con rapporto; due giri senza progresso = stop | `test_ciclo_correzione_stop` |
| 22 | Dopo un riavvio simulato, un Progetto-run con una tappa a metà riprende dall'ultimo checkpoint senza rifare la tappa già `closed` | `test_ripresa_dopo_riavvio` |
| 23 | Superato il tetto di spesa del progetto, nessuna sessione nuova parte e quelle in corso si fermano con la riga nel ledger | `test_tetto_di_spesa` |
| 24 | Il revisore è un ruolo diverso dall'autore (`assert_distinct_roles`), non riceve la conversazione dell'autore, e al terzo giro con difetti aperti il motore si ferma | `test_revisore_indipendente_e_tetto_giri` |
| 25 | Un lavoro che tocca un modulo autorevole produce sempre una domanda al capo, mai un'unione automatica | `test_moduli_autorevoli_chiedono_al_capo` |
| 26 | «Fine pulita»: con branch o worktree residui il progetto non passa a `closed` | `test_fine_pulita` |
| 27 | Retrospettiva: un errore senza controllo resta «proposta»; con controllo diventa regola | `test_errore_regola_controllo` |
| 28 | Percorso A-Z con tutti i finti: idea, domande, spec, piano, 2 tappe in parallelo, una con un rosso ripetuto, unione, chiusura | `tests/motore/test_a_z_finto.py` |
| 29 | Ogni azione del motore lascia una riga nel ledger e `Ledger.verify` (`ledger.py:294`) resta valido | `test_ledger_verificabile` |
| 30 | Nessun segreto compare in ledger, log, prompt e diff dei test (vault finto con valore sentinella) | `test_nessun_segreto_in_uscita` |

## 8. Domande per il capo (solo di preferenza; opzioni numerate, la consigliata in grassetto)

1. **Come si aggiungono i plugin?** (1) **solo registro interno; `entry_points` spento di default** (2) anche pacchetti
   esterni subito (3) solo `entry_points`. Motivo della 1: sicurezza e semplicità (sez. 2.2).
2. **Quanta autonomia ha il motore nell'MVP?** (1) **decide da solo le tecniche e le preferenze con previsione
   sicura, chiede il resto; unione automatica solo con CI verde e revisione** (2) unisce sempre con il tuo ok
   (3) tutto automatico, anche approvazioni.
3. **Domanda senza risposta oltre la scadenza.** (1) **1 ora, poi la consigliata «da confermare» (come oggi)** (2) 4 ore
   (3) mai: il ramo resta fermo.
4. **Dipendenze facoltative** (nessuna entra senza il tuo ok): Alembic per le migrazioni, DSPy per ottimizzare i
   prompt. (1) **nessuna: runner piccolo di migrazioni e prompt scritti a mano** (2) Alembic (richiede SQLAlchemy)
   (3) DSPy dopo l'MVP, con una metrica (meno domande al capo). Playwright è già un extra facoltativo (`browser`).
5. **Forge predefinita.** (1) **GitHub con `gh` (già approvato in Progetti), Gitea come secondo adattatore dopo l'MVP**
   (2) Gitea subito (3) solo GitHub.
6. **Tetto di spesa per progetto.** (1) **quello mensile da 10 € già deciso, più un tetto per tappa (proposta: 1 €)**
   (2) un tetto per progetto che scegli tu (3) solo il mensile.
7. **Giri di critica.** (1) **3 (come oggi), poi scrive a te** (2) 2 (3) 5.
8. **Quando provare l'MVP.** (1) **su un progetto vero piccolo, appena MZ5 è unita, prima di MZ6-MZ11** (2) dopo tutte le
   tappe. Nota: la regola del 10/12 dice che il collaudo della plancia è solo a progetto finito; qui si chiede una prova
   del motore, non della plancia.

## 9. Spec figli e fuori scopo

Spec figli, ognuno con domande e ok propri prima della sua tappa:
| Sigla | Titolo | Funzioni |
|---|---|---|
| MZ1 | Domande, triage e regola dell'ora | F3, F4, F6 |
| MZ2 | Profilo delle preferenze e previsione | F5 |
| MZ3 | Fasi di documento: riuso, spec, piano | F7, F8, F9 |
| MZ4 | Forge senza shell, CI, unione, guardie | F10, F13, F15, F22 |
| MZ5 | Esecuzione della tappa: correzione, ripresa, spesa | F11, F12, F19, F20 |
| MZ6 | Revisore indipendente e critico | F14 |
| MZ8 | Collaudo nel browser | F17 |
| MZ9 | Vista del capo e rotte | F21 |
| MZ10 | Auto-miglioramento, retrospettive, ADR | F23 |
| MZ11 | Sviluppo di sé e moduli protetti | F24 |
MZ0 è in questo spec; MZ7 (rilascio e chiusura) è abbastanza piccola da non avere un figlio: la copre il piano.

Fuori scopo: uso da telefono, vendita, Temporal/DBOS/Hatchet (servizi da far girare; `durable.py` basta per uso
personale, da rivalutare solo con più macchine), scrittura di un nuovo agente di codice, Gitea locale come progetto a sé.
Rischi noti: (1) la ripresa dopo riavvio oggi ha prove che falliscono (STATO-SVILUPPO): va sistemata prima di MZ5;
(2) manca una prova con modello vero fino alla fine di una missione (STATO): l'MVP la fornisce; (3) il collaudo con
Playwright ha costo di manutenzione dei test: gli scenari si salvano e girano senza modello dopo la prima volta;
(4) `server.py` e `index.html` sono file caldi: le tappe che li toccano vanno in serie.
Fonti non verificate: `soddisfazione.py`, `autocritica.py` e `limiti.py` (fuori repo) sono stati letti solo per l'elenco
delle funzioni; prima di copiarli si legge il corpo.
