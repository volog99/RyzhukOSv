> **Stato: bozza di direzione, NON approvata** (decisione del capo 09/12/2026). Si riverifica a S19, quando esisterà il codice da cui dipende. I file:riga sono del commit 73dcfbb.

# Spec di design: più squadre in parallelo

- **Data:** 09/12/2026. **Stato:** bozza da passare al critico e poi al capo per l'ok.
- **Allarga:** la sez. 6bis di `docs/superpowers/specs/2026-12-08-plancia-squadra-design.md` (righe 317–351), già
  approvata. Non la contraddice: lo stesso work order radice in `WorkflowStore`, gli stessi figli con
  `payload["project_id"]`, le stesse fasi e le stesse tre approvazioni del capo.
- **Scelte del capo (09/12/2026, non si riaprono):** `decisioni-capo.md`:
  1. prima i contratti;
  2. unione continua;
  3. 2 o 3 ritmi con tempo e costo;
  4. tappe dopo S19, insieme a «Progetti».
- **Base:** `ricerca.md` (prodotti, prove misurate, pezzi da copiare), con i file:riga ricontrollati.
- **Repo letto a:** `73dcfbb` (PG0a unita, #31). Con S14a il `LeadAgent` sta in `ryzhuk_os/lead_agent.py`.

## 1. Obiettivo e cosa cambia per il capo

**Richiesta del capo:** «completare un progetto nel minor tempo possibile con una qualità altissima». Più squadre
lavorano assieme, poi uno o più agenti uniscono i pezzi. Le squadre nascono in base al progetto.

**Cosa cambia per il capo:**
- Dopo l'ok allo spec, nel piano trova 2 o 3 ritmi: 1, 2 o 4 squadre. Ogni ritmo ha il tempo e il costo stimati.
  Ne sceglie uno, progetto per progetto.
- In plancia vede il grafo delle squadre, il cammino critico e lo stato dell'unione (sez. 8).
- Le sue approvazioni restano tre: idea, spec e prodotto (sez. 6bis). I contratti fanno parte del piano, quindi li
  approva Carlo (sez. 5). Al capo arriva solo un cambio di contratto che tocca ciò che ha già approvato.
- Se il parallelo non conviene, il sistema propone 1 squadra e dice perché (sez. 3).

**Cosa esiste fuori (dalla ricerca):**

| Prodotto o studio | Cosa fa o misura | Fonte |
|---|---|---|
| Claude Code agent teams | Un capo e dei compagni, un elenco di compiti condiviso con dipendenze, ogni compagno con file suoi. Consiglia 3–5 compagni e 5–6 compiti ciascuno. È sperimentale. | https://code.claude.com/docs/en/agent-teams |
| Cursor, agenti in scala | Pianificatore, sotto-pianificatori, esecutori e giudice. Il ruolo fisso di integratore è stato provato e tolto perché faceva da collo di bottiglia. Con i lock, 20 agenti sono scesi al rendimento di 2–3. | https://cursor.com/blog/scaling-agents |
| Cognition (Devin) | Chi scrive è uno solo; le revisioni si fanno a contesto pulito. Devin Review trova in media 2 difetti per PR, circa il 58% gravi. | https://cognition.com/blog/dont-build-multi-agents, https://cognition.com/blog/multi-agents-working |
| Google/DeepMind/MIT, 180 configurazioni | Il parallelo dà +81% su Finance-Agent. Sui compiti in sequenza (PlanCraft) si perde dal 39% al 70%. Gli agenti indipendenti amplificano gli errori 17,2 volte, con un orchestratore 4,4 volte. | https://arxiv.org/abs/2512.08296 |
| Anthropic, ricerca multi-agente | +90,2% sulla ricerca, con circa 15 volte i token. Vale per la lettura, non per la scrittura di codice. | https://www.anthropic.com/engineering/multi-agent-research-system |
| NP-Bench | Un pianificatore con ambiti di file dichiarati porta l'integrazione pulita da 1/9 a 9/9 e i conflitti da 13 a 0. Senza pianificatore, un cambio di contratto a metà riesce lo 0% delle volte. Gli scenari sono piccoli. | https://arxiv.org/abs/2610.07261 |
| arXiv 2611.33893 | Il parallelo dà da +1 a +5 punti, con un costo fino a 3,8 volte. Una sola riga di «verifica» recupera gran parte del guadagno. | https://arxiv.org/abs/2611.33893 |

**Perché lo si fa lo stesso:**
- Nessun prodotto provato fa «squadre su misura del progetto + contratti prima + unione continua» dentro una plancia
  locale con gate, ledger e tetto di spesa. Claude Code agent teams è il più vicino, ma è sperimentale, non ha un
  tetto di costo e non conosce i nostri permessi.
- Le prove dicono *quando* il parallelo aiuta: compiti indipendenti, ambiti di file dichiarati e un orchestratore.
  Dicono anche quando danneggia: compiti in sequenza e agenti indipendenti. Quindi lo spec non promette velocità.
  Propone una regola che sceglie, più una prova di valore misurata (sez. 12, tappa MS8).
- Metà dei pezzi esiste già nel repo:
  - grafo e cammino critico: `graph_engineering.py:60`, `:74`;
  - frontiera eseguibile: `scheduler.py:40` (ma oggi nulla gira in parallelo, vedi sotto);
  - squadre: `team_builder.py:23`;
  - unione: `weave_gateway.py:155`;
  - stati del flusso: `durable.py:92`.
  Si tratta di collegarli, non di riscriverli.
- **Oggi il parallelo reale è zero.** `ExecutionEngine.run_once` (`execution_engine.py:89-101`) esegue una tappa alla
  volta nello stesso thread (`max_parallel`, `scheduler.py:43`, è solo un tetto) e `ExecutionEngine(` non si crea in
  produzione (solo nei test, `tests/test_autonomous_execution_cycle.py:33`). Con 4 squadre il tempo resterebbe T1: la
  prima tappa è MS0, un esecutore concorrente con un test che misura il parallelo (criterio 13).

## 1-bis. Promesse

La spec promette solo ciò che le squadre aggiungono o rendono più rischioso. Il resto non è promesso: le falle che esistono già con una squadra sola sono nell'allegato `allegato-debiti.md` (tappa futura «Spesa e privacy»).

| # | Promessa | Meccanismo | Test |
|---|---|---|---|
| 1 | Il codice di un modello gira solo nel recinto: con Docker spento si lavora con 1 squadra | D8, `sandbox.wrap(strict=True)` (sez. 3, 9) | crit. 23, 26 |
| 2 | Una squadra scrive solo nei suoi `owned_paths` e mai in `.git` | `owned_paths.check` in `NativeEditor.apply` (sez. 9) | crit. 6 |
| 3 | I cloni non hanno file di `files.is_sensitive` né storia | `squad_git`, commit orfano a profondità 1 (sez. 6) | crit. 24 |
| 4 | Nei prompt delle squadre non entrano file sensibili: tappa, bacheca, copie, conoscenza e indice del codice. I segreti dentro file con nome innocuo no | `files.is_sensitive` alla fonte (sez. 9); `redact` solo come rete | crit. 29 |
| 5 | Il budget della prova è un tetto duro: limite del workspace + credito DeepSeek ≤ budget; solo uscite e `baseUrl` ufficiali; un 402 ferma la squadra | limite del provider (duro); `misurabile` chiuso per difetto (sez. 4, 12) | crit. 27 |
| 6 | Il tetto per missione di `guard` è contabile: arresta in anticipo e conta, non garantisce | `guard`/`settle` con `task_id` (sez. 12) | crit. 27 |

## 2. Il flusso

```
 idea ok + spec ok (capo, 6bis)
        |
        v
 [Fase 4b] SQUADRA ARCHITETTI  --scrive-->  ContractSet v1
   (schemi API, token grafici, elenco componenti, owned_paths)
        |  Carlo approva il piano + ContractSet  ->  CONGELATO (hash nel checkpoint)
        v
 GRAFO DELLE TAPPE (figli del work order radice, campo `dependencies`)
        A(contratti) ──> B1 ──> B2 ────────────┐
                    ├──> C1 ──> C2 ──> C3 ─────┼──> I(integrazione finale) ──> consegna
                    └──> D1 ───────────────────┘
        cammino critico = A > C1 > C2 > C3 > I   (graph_engineering.critical_path)
        |
        v
 [Fase 5] SQUADRE IN PARALLELO (ritmo scelto: 1, 2 o 4)
   squadra B: owned_paths = api/**        copia B
   squadra C: owned_paths = web/**        copia C           insiemi disgiunti, verificati
   squadra D: owned_paths = tests/e2e/**  copia D           prima della partenza (sez. 6: cloni o worktree)
        |  ogni pezzo: running -> self_checked
        v
 [Fase 6] UNIONE CONTINUA (un pezzo alla volta, appena pronto)
   independent_review (contesto pulito, autore != revisore)
     -> test di contratto -> WeaveGateway.apply / merge git -> CI
     -> integration_review (il pezzo si ferma qui) -> verde: merged | rosso: failed, figlio nuovo
        |
        v
 [Fase 7] solo la radice: self_checked -> independent_review (prodotto intero) -> integration_review (CI finale)
          -> release_candidate -> human_approval (capo: prodotto) -> released -> verified -> closed
```

**Regole del flusso:**
- **Fasi:** la fase «4b» è una sotto-fase della fase 4 (piano) della 6bis, salvata in `payload["phase"]`. Non
  nasce una fase nuova nel contratto `ProjectPhase` di S19.
- **Dipendenze:** sono il campo `dependencies` che esiste già nel contratto `WorkOrder`
  (`contracts/work_order.py:124`). Nel testo lo chiamiamo `depends_on`, ma non nasce un nome nuovo.
- **Cammino critico:** `WorkflowGraph.critical_path` (`graph_engineering.py:74`) oggi conta i nodi, non la durata.
  Lo si estende con una stima di durata per nodo: è il CPM classico. Anche `topological_layers`
  (`graph_engineering.py:60`) esiste già.
- **Partenza delle tappe:** `DependencyScheduler` (`scheduler.py:40`) dà la frontiera eseguibile con
  `max_parallel` (`:43`). `ExecutionEngine` lo crea (`execution_engine.py:87`), ma esegue in serie (`:89-101`) e
  non è mai creato in produzione (sez. 1): MS0 lo rende concorrente.
- **Due archivi da raccordare:**
  - grafo e scheduler leggono `work_orders.WorkOrderEngine` (`graph_engineering.py:14`, `scheduler.py:12`), lo
    stesso che usa il `LeadAgent` (`lead_agent.py:36`);
  - la 6bis vuole i figli in `WorkflowStore` (`durable.py:307`).
  `WorkflowStore` non ha una lista per progetto: ha solo checkpoint e transizioni per id (`durable.py:314-905`).
  Il `WorkOrder` ha invece i campi nativi `project_id` (`contracts/work_order.py:108`), `dependencies` (`:124`) e
  `parent_id` (`:125`), e `WorkOrderEngine.list(project_id)` esiste (`work_orders.py:231`).
  **Scelta:** la verità del grafo (nodi, frecce, figli della radice) è `WorkOrderEngine`, letto con
  `list(project_id)` e filtrato per `parent_id`. La verità degli stati del ciclo di vita resta `WorkflowStore`, con
  lo stesso id, come vuole la 6bis. MS2 lo scrive nella 6bis come nota e aggiunge un test che i due archivi hanno
  gli stessi id. Non nasce un terzo archivio.
- **Gruppi paralleli:** oggi `LeadAgent._parallel_groups` mette tutti gli ordini in un solo gruppo
  (`lead_agent.py:436–439`, con il commento «Dependency edges can be added later»). MS2 lo sostituisce con i
  livelli topologici.
- **Dove si ferma un figlio pezzo:** da `release_candidate` si esce solo verso `human_approval`, `rolled_back`,
  `rejected`, `cancelled` o `quarantined` (`durable.py:115-117`). Un figlio pezzo che arrivasse lì chiederebbe
  l'ok del capo per ogni pezzo, contro le tre approvazioni. Quindi **il pezzo si ferma a `integration_review`**
  (`durable.py:114`). Quando è unito, il suo checkpoint riceve l'`IntegrationResult` con `status = merged` e la
  plancia lo mostra «Fatto». Resta così anche dopo la chiusura della radice: è lo stato d'arrivo dei pezzi, scritto
  nella 6bis come nota, senza stati nuovi. Solo la radice passa a `release_candidate` → `human_approval` →
  `released` → `verified` → `closed`. Il compito «integra X» è un nodo del grafo in `WorkOrderEngine` (sez. 6):
  scrive il checkpoint del pezzo ma non ne cambia lo stato.
- **Quando un pezzo sblocca le tappe dopo:** lo scheduler avvia una tappa solo se ogni dipendenza è `completed` in
  `WorkOrderEngine` (`is_runnable`, `scheduler.py:85-88`). Oggi `ExecutionEngine` chiama `work_orders.complete` appena
  finisce l'esecuzione (`execution_engine.py:183`): B2 partirebbe su un B1 non rivisto e non unito. **Regola:** per un
  figlio pezzo la fine dell'esecuzione non chiama `complete`; il `WorkOrder` resta `in_progress` (lo scheduler non lo
  rilancia) e il sotto-stato sta in `WorkflowStore` (`self_checked`, `independent_review`, `integration_review`).
  Passa a `completed` (`work_orders.py:352`) solo quando il suo `IntegrationResult` è `merged`: lo chiama il nodo
  «integra X» insieme al checkpoint. Un pezzo `returned` o `conflict` non diventa mai `completed`: il figlio nuovo del
  giro di correzione prende il suo posto nelle `dependencies`. Un `contract_change` passa a `completed` quando Carlo
  approva l'hash della v2 (sez. 5). Test: criterio 20.
- **Percorso della radice** (transizioni di `durable.py:100-114`, nessuno stato nuovo):
  1. `approved → queued → running` alla partenza della fase 5; resta `running` mentre lavorano i figli;
  2. `running → self_checked` quando tutti i pezzi sono `merged`;
  3. `self_checked → independent_review`: un revisore a contesto pulito, diverso da autori e integratori
     (`assert_distinct_roles`, `governor.py:100`), rilegge il **prodotto intero** contro lo spec approvato e il
     `ContractSet`. È la revisione con più valore per la qualità: vede le cuciture tra i pezzi. Se trova un
     difetto, nasce un figlio di correzione e la radice resta in `independent_review` finché il figlio non è
     `merged` e il revisore rilegge (da `independent_review` non si torna a `running`);
  4. `independent_review → integration_review`: CI finale del prodotto intero;
  5. `integration_review → release_candidate` → `human_approval` (capo: prodotto). Test: criterio 21.
- **Letture dei lavori aperti:** un pezzo unito resta in `integration_review`, che non è finale: la funzione pura dei 4
  stati (sez. 8), la rotta del grafo e ogni lista di lavori aperti sugli stati di `WorkflowStore` filtrano i pezzi con
  `IntegrationResult` `merged`. `stale_items` (`durable.py:905`) legge la coda, non gli stati. Test: criterio 22.
## 3. Quando NON dividere

Prima di proporre i ritmi, il sistema calcola sul grafo una regola deterministica, il **divisore**. Se una delle
condizioni qui sotto vale, propone 1 squadra sola e mostra il motivo in chiaro. Il capo può comunque scegliere un
altro ritmo, e la scelta finisce nel ledger.

| # | Condizione | Soglia iniziale | Prova |
|---|---|---|---|
| D1 | Il grafo è quasi una catena | durata del cammino critico ≥ 70% della somma delle durate delle tappe (CPM di MS2) | Sui compiti in sequenza il parallelo perde dal 39% al 70% (arXiv 2512.08296). |
| D2 | Pochi compiti | meno di 5 tappe per squadra: N = min(4, ⌊tappe/5⌋, larghezza massima dei livelli); N si arrotonda per difetto a 1, 2 o 4 | Claude Code consiglia 5–6 compiti per compagno (agent-teams). |
| D3 | Gli ambiti si sovrappongono | due squadre candidate hanno `owned_paths` in comune non risolvibili | Con ambiti dichiarati i conflitti passano da 13 a 0 (NP-Bench). Uno solo scrive dove l'ambito è condiviso (Cognition). |
| D4 | I contratti non sono congelati | `ContractSet` senza hash di congelamento | Senza pianificatore, un cambio di contratto a metà riesce lo 0% delle volte (NP-Bench). |
| D5 | Il budget non basta | la stima del ritmo supera il residuo del tetto | `cost_governor`: stima del ritmo in EUR (sez. 7: `estimate` per chiamata, `cost_governor.py:79`, × chiamate attese per tappa, convertita con `usd_per_eur`, `:229`) contro il residuo `month_headroom_eur(store)`, estratto da `_decide` (`:412-429`) e condiviso con `guard`. Il parallelo costa fino a 3,8 volte (arXiv 2611.33893). |
| D6 | Il lavoro è soprattutto lettura o analisi | nessun file di prodotto da scrivere | Il guadagno del multi-agente vale per la lettura (Anthropic), ma lì basta il sotto-agente che c'è già. Non servono squadre. |
| D7 | I contratti cambiano spesso | ≥ 2 eventi `contract.changed` nello stesso progetto | Il cambio a metà è il punto più fragile (NP-Bench, 0% senza pianificatore). D4 non basta: dopo un cambio il set ha di nuovo un hash. D7 propone il ritmo inferiore in «Serve te», non lo impone. |
| D8 | Fuori dal recinto | Docker spento, oppure un agente della squadra che non gira dentro `sandbox.wrap` (agenti esterni, terminale) | Il parallelo moltiplica il codice che gira e le chiavi che esso potrebbe leggere. Il recinto (Docker senza rete, senza variabili d'ambiente, `.git` in sola lettura) è l'unico posto dove questo è sicuro (sez. 9, principio P2). |

**Regole della tabella:**
- Le soglie sono **iniziali**: derivano da studi su compiti diversi dai nostri. La prova di valore (MS8) le
  ricalibra, e la soglia nuova si scrive nel quaderno.
- Non c'è mai la modalità «agenti indipendenti senza orchestratore»: amplifica gli errori 17,2 volte contro 4,4
  (arXiv 2512.08296). Ogni ritmo passa dal capo-squadra (LeadAgent) e dallo scheduler.
- **Il recinto (D8, principio P2 della sez. 9).** Le squadre multiple esistono **solo** dentro il recinto. Se Docker è
  spento, o se un agente del piano non girerebbe dentro `sandbox.wrap` (`sandbox.py:54`), il divisore non offre più di
  1 squadra e lo dice in chiaro: si lavora come oggi e non nasce nessun clone di `squad_git`. Non c'è il ramo «Docker
  spento, `gate.check` per ogni test». Se Docker si spegne a metà lavoro nessun test parte, la tappa si ferma e compare
  una voce in «Serve te» («Docker spento: riaccendilo o continua con 1 squadra»). Il capo non può forzare D8.
- **Solo uscite ufficiali (D9, regola del pianificatore come D8; principio P6).** Con una missione a tetto, il
  pianificatore non assegna a squadre né a ruoli del giro (architetto, integratore, revisore cieco, capo-squadra)
  agenti che `misurabile` (sez. 4 punto 6) non ammette: restano fuori `terminal` e `browser`, gli agenti senza
  `provider`/`model`, ogni provider non ufficiale, ogni `baseUrl` personalizzato e ogni `summarizer` o `riserva` che
  non rispetti la stessa regola. Eccezione: gli agenti gratuiti. L'agente scartato ha il motivo in chiaro; il capo
  non può forzarla. Test: criterio 27.
- **Uscita del divisore:** `SplitAdvice(rhythms_allowed, reasons)`, uno per condizione scattata, dentro
  `SquadPlan` (sez. 10).

## 4. Squadre su misura

**Oggi:**
- `DynamicTeamBuilder` (`team_builder.py:23`) cerca parole chiave (`:24–32`: frontend, backend, qa, security,
  devops, data, ai) nel testo della missione.
- Aggiunge security con rischio alto o critico (`:46`) e qa con rischio medio o più (`:52`).
- Lo chiama già `LeadAgent.plan` (`lead_agent.py:121`).
- Ha un difetto: il confronto è per sottostringa (`word in text`, `:40`), quindi «ui» scatta dentro «build», e
  «ci» o «ai» dentro molte parole.
- Non conosce ruoli grafici, percorsi o dipendenze.

**Cosa si estende (MS3 e MS4):**
1. **Parole intere:** il confronto passa a parole intere (`re.findall(r"\w+")`, stdlib). Si aggiunge un test con
   «build» che non deve dare frontend.
2. **Ruoli nuovi:** `design` (token grafici e componenti), `architect` (contratti) e `integrator` (sez. 6).
   `architect` c'è sempre quando il ritmo è maggiore di 1.
3. **Dal progetto alle squadre (MS4, dopo PG3):**
   - input: la scheda `ProjectCard` (`contracts/project_card.py`, spec Progetti) e la mappa di `project_intelligence/`
     (tag e PageRank di PG3);
   - **raggruppamento deterministico, solo stdlib:** i nodi sono le cartelle della mappa; il peso di un arco è il
     numero di riferimenti tra le due cartelle nei tag di PG3. Si tengono gli archi con peso ≥ 5 (soglia iniziale,
     la ricalibra MS8). Le componenti connesse (visita in ampiezza) sono i gruppi. I gruppi vanno alle N squadre dal
     più grande al più piccolo, sempre alla squadra con meno tappe; a pari merito vince il percorso in ordine
     alfabetico;
   - **file in comune:** gli archi deboli tra gruppi indicano le interfacce, che finiscono nel `ContractSet`. Un
     file riferito da due o più gruppi diversi (router, registro) è un «file caldo» e lo possiede l'integratore
     (sez. 6);
   - test con una mappa finta: stesso input, stessi gruppi a ogni giro, file ponte all'integratore (criterio 17);
   - ogni gruppo diventa una squadra candidata con i suoi `owned_paths`;
   - i ruoli escono dai linguaggi e dalle cartelle del gruppo (per esempio `web/**` dà frontend e design);
   - poi passa il divisore (sez. 3).
4. **Senza mappa** (progetto nuovo, o PG3 non ancora unita): le squadre escono dall'elenco dei componenti del
   `ContractSet` (sez. 5), cioè un gruppo di componenti per squadra.
5. **Una squadra è una stanza** che esiste già, con il suo capo-squadra (spec plancia, sez. 3;
   `organization.py:20` `ROOM_LEAD_PREFIX`). La creazione passa da `check_offered_models` (`squads.py:28`):
   chiude anche la domanda aperta del quaderno su quella rotta.
6. **Solo uscite ufficiali (D9, sez. 3).** `AgentSpec` (`agent_orchestrator.py:53-65`) non ha `kind`, `provider`,
   `model`: il filtro lavora sui record di `store.agents()` prima degli `AgentSpec`, e vale anche per
   `params.summarizer` e `params.riserva`. Funzione `misurabile(agent) -> (bool, motivo)`, **chiusa per difetto**.
   Scartati: `kind` `terminal`/`browser`; `provider` o `model` vuoti (`hub.py:638-640`; un Anthropic con modello vuoto
   userebbe `claude-sonnet-5`, `providers.py:338`). Ammessi **solo**:
   - `provider == "anthropic"` con `baseUrl` vuoto o `https://api.anthropic.com` (`providers.py:357`);
   - `provider == "deepseek"` con `baseUrl` vuoto o `DEFAULT_BASE["deepseek"]` (`providers.py:47`, `:637`);
   - gli agenti gratuiti (`cost_governor.is_free`), con `baseUrl` vuoto o predefinito; Ollama solo con
     `is_local_url(baseUrl or DEFAULT_BASE["ollama"])` (`cost_governor.py:258`).
   Un `baseUrl` personalizzato (proxy, OpenRouter, gateway) è sempre scartato. Se per un ruolo non resta nessun
   agente, la squadra non nasce e il motivo va in «Serve te».

**Cosa si fonde:**
- Ci sono due classi `TeamPlan`: `team_builder.py:17` (fabbisogno di ruoli) e `agent_orchestrator.py:118`
  (agenti scelti e `parallel_groups`, `:124`). Hanno lo stesso nome e cose diverse. In MS3:
  - la prima diventa `RolePlan`, e un alias tiene vivi gli import vecchi per una tappa;
  - la seconda resta;
  - il nuovo `SquadPlan` (sez. 10) le contiene entrambe per squadra.
- Per ogni squadra si continua a usare la selezione degli agenti `TeamBuilder.select`
  (`agent_orchestrator.py:322`, che sceglie la squadra più piccola che copre i ruoli con `max_agents=6`). Non se ne
  scrive una seconda.

## 5. Contratti

**Che forma hanno.** Il contratto è un `ContractSet` versionato, scritto dalla squadra di architetti nel progetto
dell'utente (non nel repo di Ryzhuk OS). Ha tre tipi di voce:

| Tipo | File nel progetto | Controllo |
|---|---|---|
| `api_schema` | `schemas/*.schema.json` (JSON Schema), uno per interfaccia | Ogni squadra che la usa o la offre ha un test di contratto che valida esempi veri. |
| `design_tokens` | `design/tokens.json`: colori, spazi, tipi, raggi e durate delle animazioni | Un controllo vieta valori grafici scritti a mano fuori dai token. Lo scrive la tappa del progetto; Ryzhuk OS dà il modello. |
| `component_list` | `design/components.json`: nome, proprietà, squadra proprietaria, file | Ogni componente ha un solo proprietario, e i suoi file stanno negli `owned_paths` di quella squadra. |

**Chi li approva:**
- Contratti e `owned_paths` sono parte del piano. Li approva Carlo, come i piani (quaderno; spec plancia, 6bis).
  È già deciso: «Carlo approva i piani di esecuzione (chiude la domanda aperta 2)» (`docs/idee/quaderno.md:23-24`;
  `:34-36`). Non è una domanda per il capo.
- L'approvazione è legata all'hash del `ContractSet` tramite `OwnerInbox.act` (`owner_inbox.py:48`), lo stesso
  meccanismo della 6bis.

**Chi li congela:**
- Al passaggio da fase 4 a fase 5 il capo-squadra (LeadAgent) scrive l'hash nel checkpoint del work order radice
  (`WorkflowStore.checkpoint`, `durable.py:366`).
- Da lì in poi ogni pezzo porta l'hash del contratto con cui è stato scritto, e l'integrazione rifiuta un pezzo
  con un hash diverso da quello in vigore.

**Come si cambiano a metà lavoro:**
1. Una squadra o un integratore apre una **richiesta di cambio**: un figlio di tipo `contract_change` con il diff
   e il motivo.
2. Le tappe che dipendono dalle voci toccate (dal grafo: `dependents_of`, `graph_engineering.py:55`) si fermano
   al prossimo checkpoint. **È codice nuovo (MS5):** il gate ha solo la pausa globale (`Gate.paused`,
   `gate.py:76-77`, impostazione `pausa`). Le tappe non ancora partite ricevono l'id del figlio `contract_change`
   tra le `dependencies`, così lo scheduler non le avvia finché il cambio non è `completed` (`is_runnable`,
   `scheduler.py:85-88`). Quelle già partite leggono un segnale di sosta, scritto dal capo-squadra nel checkpoint
   della radice, al loro prossimo checkpoint. La pausa globale del gate resta e ferma tutto.
3. La squadra architetti scrive la v2. Carlo approva il nuovo hash, e in quel momento il figlio `contract_change`
   passa a `completed` e sblocca le tappe ferme (sez. 2). Se il cambio tocca ciò che il capo ha approvato
   nello spec (per esempio un'API esterna), arriva anche in «Serve te».
4. I pezzi già uniti rifanno i test di contratto sulla v2. Quelli rossi tornano alle squadre come lavoro nuovo.
5. **Limite:** al secondo cambio di contratto nello stesso progetto scatta D7 (sez. 3). Il capo-squadra propone
   in «Serve te» di ridurre il ritmo, perché le prove dicono che il cambio a metà è il punto più fragile (NP-Bench, 0%
   senza pianificatore).

## 6. Integratori

**Chi sono.** L'integrazione è un **compito nel grafo**, non un ruolo fisso: Cursor ha tolto l'integratore fisso
perché faceva da collo di bottiglia (https://cursor.com/blog/scaling-agents).
- Per ogni pezzo pronto nasce un nodo «integra X» nel grafo (`WorkOrderEngine`, sez. 2), affidato a un agente col ruolo `integrator`.
- L'integratore ha il contesto pulito (Cognition) ed è diverso dall'autore. Esiste già il controllo:
  `assert_distinct_roles` (`governor.py:100`).
- Con il ritmo 4 gli integratori possono essere 2, ma mai sugli stessi file.

**Quando partono.** Appena il primo pezzo arriva a `self_checked` e supera `independent_review` (`durable.py:113`).
È l'unione continua della scelta 2 del capo: non si aspetta la fine di tutte le squadre.

**Cosa fanno, in ordine, per ogni pezzo:**
1. Controllano che l'hash del contratto del pezzo sia quello in vigore.
2. Eseguono i test di contratto delle interfacce che il pezzo offre o usa.
3. Uniscono:
   - **via base, git (codice nuovo, MS6):** oggi non esiste: `Worktree.create` fa solo `mkdir` (`worktree.py:45-54`) e in
     produzione non lo usa nessuno. MS6 scrive `squad_git.py`, **mai sul `.git` del progetto dell'utente**: lo spec
     Progetti vieta il worktree sulle cartelle locali (`2026-12-09-progetti-design.md:285`, `:328-330`).
     - **copia GitHub** (nostra): ogni squadra lavora nel suo worktree (`:329`);
     - **cartella locale:** la copia privata di Progetti (sez. 4.2) è solo la **sorgente** e la base del diff di
       ritorno; nessun agente né comando la usa come cwd. Toglie per nome i file di `files.is_sensitive` dall'albero ma
       copia il `.git` intero (`progetti-design.md:283-284`): la storia di un `.env` tracciato sarebbe leggibile con
       `git show` o `git log -p`. Quindi **nessuna copia di lavoro ha la storia**:
       1. **modifiche non committate:** la partenza **si ferma** prima di ogni clone, con una voce in «Serve te» («N file
          modificati e M non tracciati non sono in nessun commit: parto dall'ultimo commit oppure committa tu e
          riprova»), con i due elenchi separati; le cancellazioni di file sensibili non contano. **Nessun comando git
          scrive sul repo dell'utente** (né `commit`, `add`, `stash`, `checkout`). Con «parto dall'ultimo commit» i cloni
          leggono solo `HEAD`: né le modifiche né i file non tracciati (`.env`, `secrets.yaml`) entrano in un clone;
       2. **commit di partenza filtrato, in un clone di preparazione senza checkout:** `git clone --no-checkout --depth 1
          --template=<cartella vuota> file://<copia>` in una cartella temporanea (nessun hook né config né attributi
          della copia; `GIT_LFS_SKIP_SMUDGE=1`; nessun file su disco). `git read-tree HEAD` riempie l'indice; i file
          sensibili si tolgono **a ogni profondità** filtrando `git ls-files -z` con `files.is_sensitive` sul nome base
          (`progetti-design.md:474-476`) con `git rm -f --cached`; poi `git write-tree` e `git commit-tree` **senza
          genitore** e `git update-ref refs/heads/ryzhuk/integrazione-<progetto>`. Nessun `git add`. Da qui nascono i
          cloni dei passi 3 e 4, e la cartella di preparazione si cancella;
       3. **cloni delle squadre senza storia e senza remoto:** `git clone --depth 1 --branch ryzhuk/integrazione-<progetto>
          --template=<cartella vuota> file://<preparazione>` (serve `file://`, altrimenti git ignora `--depth`): un solo
          commit e `.git/hooks` vuoto. Subito dopo `git remote remove origin`; ogni `fetch` lo fa `squad_git` da fuori.
          Il «no a `--depth 1`» di Progetti (`:324-326`) vale per la copia GitHub, non per i cloni di lavoro;
       4. **clone di integrazione:** unione, test, build e CI dell'integratore in un clone uguale (stessa base, profondità
          1, nessun remoto); subito dopo la partenza i test girano **una volta sulla base**, nel wrap, e i rossi sono
          «rossi di partenza», né difetto delle squadre né conflitto;
     - **branch e unione:** `ryzhuk/squad-<id>` per squadra e `ryzhuk/integrazione-<progetto>`. A fine tappa `squad_git`
       fa il commit nel clone della squadra; l'integratore, nel clone di integrazione, fa `git fetch <clone squadra>
       +ryzhuk/squad-<id>:refs/squads/<id>` (il `+` serve dopo un rebase) e `git merge --no-ff --no-edit`;
     - **i pezzi uniti arrivano alle altre squadre a ogni unione:** dopo ogni merge `squad_git` fa in ogni clone attivo
       fetch dalla punta di integrazione e `git rebase` del branch della squadra; in un clone con una tappa in corso il
       rebase aspetta la fine della tappa. Un conflitto si annulla (`git rebase --abort`), ferma la tappa e va in
       «Serve te», mai risolto in automatico. Così C2, che dipende da B1 `merged`, parte con i file di B1;
     - **base del diff di ritorno:** il commit di partenza della squadra, cioè la punta di integrazione su cui il suo
       branch è stato ribasato; il diff porta solo il lavoro della squadra e mai le cancellazioni di file sensibili. Torna
       all'originale solo come diff approvato dal capo, nel flusso di S19 di Progetti (`:285-290`);
     **Costo dei cloni:** (N + 1) × la dimensione dell'albero tracciato; MS6 misura il tempo di clone sul progetto
     campione e lo scrive nel piano. A fine progetto, e dopo un crash, i cloni senza lavoro non unito si tolgono
     (`unisci-tappa.sh:25-26`).
     **Dipendenze del progetto** (`node_modules`, `.venv`): non entrano nei cloni e nel recinto senza rete non si
     installano (`progetti-design.md:416-418`). Si montano **in sola lettura** nel wrap le cartelle delle dipendenze
     ignorate da git e nominate nel piano, e solo se non contengono nomi di `files.is_sensitive`. `sandbox.wrap` oggi
     monta solo la cwd (`sandbox.py:77-78`) e non passa `--user`: MS6 aggiunge i montaggi in sola lettura e
     `--user <uid>:<gid>` (altrimenti i file scritti dal contenitore sono di root e rebase e ripristino falliscono).
     **Chi lancia i test** (niente collo di bottiglia, niente test sull'host):
     - ogni squadra, a fine tappa e prima di `self_checked`, nel suo clone: test di contratto e dei suoi `owned_paths`,
       lanciati da `squad_git` con il lanciatore di PG4, non da un terminale dell'agente (spento, sez. 9);
       l'integratore la suite completa nel clone di integrazione, sulla base e dopo ogni merge;
     - **solo dentro `sandbox.wrap`** (`sandbox.py:54`), col clone montato e il suo `.git` in **sola lettura**
       (`-v <clone>/.git:/work/.git:ro`): un test non può scrivere hook o `.git/config`. **Nessun ramo con Docker
       spento** (sez. 3, D8): `gate.check` non è un ripiego per i test delle squadre;
     - **git difeso (P3, sull'host, sui cloni).** Si riusa la lista bianca di `progetti-design.md:213-216`: prima di ogni
       comando git di `squad_git`, per ogni repo toccato (cwd e sorgente di `fetch`), si controllano `.git/config`
       contro la lista (rifiutati `include.path`, `includeIf`, `remote.*`, `filter.*`, `merge.*.driver`,
       `diff.external`), `.git/info/attributes` assente e `.gitattributes` uguale a quello del commit di partenza; se
       fallisce, `squad_git` non lancia git e la voce va in «Serve te». **Hook:** `.git/hooks` vuoto alla creazione
       (`--template=<cartella vuota>`), `-c core.hooksPath=<cartella vuota>`, `-c core.fsmonitor=false`, `--no-verify`
       dove esiste, `GIT_CONFIG_NOSYSTEM=1`, `GIT_LFS_SKIP_SMUDGE=1`, `--no-edit` e `-c user.name=RyzhukOS -c
       user.email=squad@localhost`. Nessun controllo dei bit in `.git/hooks` (su Linux i `*.sample` sono 0755). Sulla
       copia privata `squad_git` fa solo `git clone` (criterio 28);
     - dopo ogni comando dei test il **confronto di hash** (sez. 9) ripristina i file fuori dagli `owned_paths`; il
       commit fa `git add -- <owned_paths>`, mai `-A`; senza dipendenze i test non partono e la voce va in «Serve te»;
       MS8 registra fra gli eventi di processo «attesa in coda test» e «tappe rifatte per rosso al merge».
     Ogni comando passa da `gate.check(agent, 'codice_progetto', comando)` (`gate.py:110`; permesso di PG5) e dal
     lanciatore di PG4 (`run_text_program`); il `subprocess` nuovo va in `tests/uscite_approvate.json` come uscita locale;
   - **via Weave**, per i file a proposta singola: `WeaveGateway.apply` (`weave_gateway.py:179`) con una
     `FileProposal` (`:25`). Se il file è cambiato, `WeaveConflict` (`:20`) ferma tutto senza fusione; la fusione
     di parti disgiunte esiste in `merge_disjoint` (`:77`). Tre limiti veri:
     - accetta solo file che esistono già (`target.is_file()`, `weave_gateway.py:173`): i file nuovi passano dalla
       via git;
     - vuole `owner_approved=True` (`:191`): lo passa l'integratore, controllato con `assert_distinct_roles`
       (`governor.py:100`) contro l'autore del pezzo;
     - non scrive nel ledger (nel file non c'è nessun riferimento al ledger): MS6 aggiunge il codice che scrive
       `IntegrationReceipt` (`:42`) nel ledger come evento `piece.integrated`.
4. Lanciano la CI del progetto.
5. Il figlio pezzo è in `integration_review` (`durable.py:114`) e lì si ferma (sez. 2). Con tutto verde il suo
   checkpoint riceve l'`IntegrationResult` `merged`. Con un rosso va a `failed`, che è finale (`durable.py:129`),
   e nasce un figlio nuovo per il giro di correzione. Solo la radice, con tutti i pezzi `merged` e la CI finale
   verde, passa a `release_candidate`.

**Quale via vince.** Il quaderno chiede di misurare il valore di Weave contro worktree + git. La prova di valore
(MS8) lo misura qui, sulla stessa unione. Fino ad allora la via predefinita è una scelta tecnica e la fissa lo
spec: git per i pezzi delle squadre, Weave per i file caldi che esistono già.

**Quando un pezzo non combacia:**
- **Test di contratto rosso:** il pezzo torna alla squadra proprietaria come figlio nuovo, con il test rosso
  allegato. L'integratore non corregge codice fuori dai suoi `owned_paths`.
- **Conflitto su un file condiviso:** non dovrebbe succedere, perché gli `owned_paths` sono disgiunti. Se succede,
  è un difetto del piano: si apre una richiesta di cambio del contratto (sez. 5).
- **File caldi del progetto** (router, pagina principale, registro): li possiede l'integratore come unico autore.
  Le squadre li toccano solo per proposta (`FileProposal`).
- **Stesso rosso 2 volte** con correzioni equivalenti: stop, come vuole la regola del progetto
  (`.clinerules/00-ryzhukos-core.md`). Il figlio va in `failed`, e la decisione passa a Carlo con la prova.

## 7. Ritmo e costo

Il piano mostra fino a 3 ritmi, filtrati dal divisore (sez. 3). Il tempo e il costo sono **stime**, non misure:
la prova di valore (MS8) le sostituisce con numeri veri.

| Ritmo | Quando | Tempo stimato (T1 = tempo con 1 squadra) | Costo stimato (C1 = costo con 1 squadra) |
|---|---|---|---|
| 1 squadra | Sempre possibile; è l'unico se scatta D1–D7 | T1 | C1 |
| 2 squadre | Almeno 10 tappe, 2 gruppi di `owned_paths` disgiunti | tra T1 × (cammino critico / tappe) e T1 | tra 1,3 × C1 e 2 × C1 (architetti, integrazione, contesto duplicato) |
| 4 squadre | Almeno 20 tappe, livelli larghi almeno 4 | come sopra, con più attesa all'unione | fino a 3,8 × C1 (arXiv 2611.33893); con agenti che leggono molto, fino a ~15 × C1 (Anthropic) |

**Regole:**
- **Il limite inferiore del tempo** è il cammino critico: più squadre non lo accorciano. Il piano lo mostra sempre
  accanto al ritmo.
- **Le stime vengono dai dati:**
  - C1 dalla stima per tappa che il piano già fa;
  - i moltiplicatori sono quelli delle fonti;
  - dopo MS8 si usano i rapporti misurati su progetti nostri, scritti nel quaderno.
- **Dentro il tetto:**
  - prima della partenza: `cost_governor.estimate` (`cost_governor.py:79`) vale per **una chiamata**
    (`GovernorRequest`, `:30`) ed è in USD. La stima di una tappa è `estimate` × le chiamate attese per quella
    tappa (dal piano), convertita in EUR con `usd_per_eur` (`:229`). La somma delle tappe, per il moltiplicatore
    del ritmo, deve stare sotto il residuo del mese;
  - il residuo ha un solo calcolo: MS7 estrae da `_decide` (`:412-429`) una funzione pura
    `month_headroom_eur(store)` = `monthly_cap_eur` (`:217`, 10 € se vuoto) − (speso del mese + riserve aperte
    `_open_usd`, `:341`) / `usd_per_eur`. La usano sia `_decide` (cioè `guard`) sia il precontrollo: nessun
    secondo conto del tetto;
  - non si usa `governor.within_budget` (`governor.py:108-121`): confronta lo speso con il `Budget.max_usd` del
    singolo ordine, in dollari (`contracts/work_order.py:76-79`), e non conosce il tetto del mese né le riserve;
  - ogni chiamata di ogni tappa passa da `guard` (`cost_governor.py:392`) e si chiude con `settle` (`:511`), come
    oggi. `guard` tiene lettura, controllo e riserva sotto un solo lucchetto: due squadre vicine al tetto non
    passano tutte e due (`:399-402`);
  - il costo vero esce dal ledger unico (`Ledger.write_cost`, `ledger.py:184`; `spent_since`, `:214`);
  - se la spesa vera supera la stima del 25%, il capo-squadra propone di scendere di ritmo e lo chiede in «Serve
    te». Non scende da solo.
- **Parallelo con le tappe di sviluppo:** `max_parallel` dello scheduler (`scheduler.py:43`) vale il numero di
  squadre del ritmo, e diventa un parallelo vero solo con MS0. Non si superano le 4 squadre: è la scelta 3 del capo, e Claude Code consiglia 3–5 compagni.

## 8. Plancia

**Cosa vede il capo**, nella vista «Lavori» del prototipo (`../plancia-ui/ricerca-struttura.md`: menu a 6 voci,
«Serve te» sempre visibile, quattro stati In corso / Serve te / Fatto / Errore):
- **Grafo delle squadre:** un nodo per tappa con il colore della squadra e uno dei quattro stati. Le frecce sono le
  `dependencies`.
- **Cammino critico:** evidenziato, con «fine stimata» e «fine minima possibile».
- **Stato dell'unione:** una barra «unione: X pezzi uniti di Y, Z in integrazione, W rossi», più l'ultimo esito
  della CI.
- **Ritmo e costo:** il ritmo scelto, la spesa vera contro la stima e il residuo del tetto.
- **«Serve te» raccoglie le decisioni del capo**, e solo quelle: la scelta del ritmo, un cambio di contratto che
  tocca lo spec approvato, la proposta di scendere di ritmo; le modifiche non committate alla partenza (sez. 6);
  i conflitti di merge e di rebase; i test che non partono per dipendenze mancanti o per cartelle di dipendenze con
  nomi sensibili; un controllo di configurazione git fallito (sez. 6); Docker spento a metà lavoro (sez. 3); le tappe
  a metà dopo un crash; e, per MS8, il margine del mese insufficiente, la prova ferma al budget e il `tetto_missione`
  da impostare (sez. 12).

**Dati:**
- una rotta di sola lettura `GET /api/projects/<id>/graph`, costruita da `GraphEngineer` (`graph_engineering.py:96`)
  sui nodi del progetto in `WorkOrderEngine`, con gli stati da `WorkflowStore` (sez. 2). Sta nello spazio
  `/api/projects` di PG2 e va nel registro dei contratti: per questo MS6 dipende da PG2;
- gli stati di `durable.py:92` si riducono ai quattro della plancia con una funzione pura nuova (MS6); `integration_review` con `IntegrationResult` `merged` vale «Fatto». Nel codice
  non ne ho trovata una (grep `self_checked` fuori da `durable.py` e `contracts/work_order.py`: nessun risultato).

**Interfaccia:**
- La plancia sarà riscritta in React (`ricerca-struttura.md`). La parte grafica di questo spec si fa lì, non
  nell'`index.html` di oggi.
- Finché la riscrittura non c'è, MS6 consegna solo la rotta e una lista testuale (tappa, squadra, stato, critica
  sì/no) nella vista esistente. Così il dato è provato senza toccare due volte il file caldo.

## 9. Sicurezza e permessi

Nulla si aggira. Ogni pezzo nuovo passa dai moduli autorevoli.
- **Permessi:**
  - ogni agente di ogni squadra ha i permessi OFF / ASK / ON di `permissions.py` (`:30–31`);
  - una squadra non riceve permessi più larghi della stanza in cui vive;
  - l'architetto e l'integratore non ricevono poteri nuovi: scrivono file nella loro copia di lavoro (sez. 6) come
    gli altri.
- **Ambiti di scrittura:**
  - oggi nel repo non esiste un controllo `owned_paths` (grep: nessun risultato in `ryzhuk_os/`);
  - MS5 lo aggiunge in una funzione sola, `owned_paths.check(squad, path)`. Per gli agenti interni il punto unico
    è `NativeEditor.apply` (`native_edit.py:238`), la strozzatura usata da `mission` (`_write_file` dell'azione
    `scrivi_file`, `mission.py:503`, `:553`, ci passa a `:581`, `:603`), `files` (`files.py:131`, `:168`) e
    `agent_workspace` (`agent_workspace.py:185`): il controllo sta lì, una volta. Fuori da `NativeEditor`
    restano `WeaveGateway._target` (`weave_gateway.py:163`), la cwd e la copia di lavoro degli agenti esterni
    (`external_agent_driver.py`, S16b) e del terminale degli agenti (A2b di PG0). `confined_path`
    (`worktree.py:23`) resta sotto, contro le uscite dalla radice;
  - **`.git/**` e `.gitattributes` sono sempre fuori ambito** per le squadre, in `owned_paths.check`, qualunque
    sia il loro `owned_paths`: un agente che scrive `.git/config` o un hook nel proprio clone cambierebbe il
    `fetch`/`merge` dell'integratore (test nel criterio 6);
  - **terminale di `ProviderExecutor`**: `_run_terminal` apre `Terminal(cwd=RYZHUK_AGENT_WORKDIR)`
    (`provider_executor.py:140-141`), una cwd dell'ambiente uguale per tutte le squadre, dove `owned_paths` non si può
    far rispettare. **Le tappe delle squadre non lo usano:** il piano non mette `terminal` negli `authorized_tools`
    (`_terminal_authorized`, `:101`, `:130`; criterio 6). Test, build e CI girano con il lanciatore di PG4 in
    `sandbox.wrap(parts, cwd, strict=True)` (`sandbox.py:54`) nel clone della squadra o di integrazione. PG0a è unita
    (`163a31b`) e copre già il terminale degli agenti (`hub.py:953`); con Docker spento `strict=True` solleva
    `SandboxUnavailable` (`sandbox.py:73`) e il terminale di squadra non parte, senza ripiego su `gate.check`. Se
    un giorno torna alle squadre: solo nel wrap, cwd = clone, confronto di hash dopo ogni comando (file fuori
    `owned_paths` ripristinato, tappa ferma, ledger). MS5 verifica se il wrap copre `_run_terminal`; se no, lo copre
    MS5. Test: criterio 23;
  - `Worktree.write_text` (`worktree.py:76`) da solo non basterebbe: in produzione non lo chiama nessuno;
  - un file fuori dagli `owned_paths` si rifiuta prima della scrittura, con un evento nel ledger; in
    `WeaveGateway.apply` la proposta fuori ambito dà una ricevuta di rifiuto.
- **Gate:**
  - ogni squadra parte solo se `Gate.may_start` (`gate.py:94`) lo consente;
  - la pausa del capo (`Gate.paused`, `gate.py:76`) ferma tutte le squadre e gli integratori, come vuole la 6bis
    per ogni fase;
  - le azioni delicate passano da `Gate.check` / `ask` / `answer` (`gate.py:110`, `:145`, `:173`).
- **Ledger:**
  - un evento per squadra creata, per ritmo scelto (con chi l'ha scelto), per contratto congelato o cambiato
    (con l'hash), per pezzo unito o rifiutato (con la ricevuta) e per costo;
  - la catena si verifica con `Ledger.verify` (`ledger.py:294`).
- **Segreti:** le squadre non ricevono segreti nuovi. Se servono, passano da `vault.py` come oggi.
- **Strumenti:** solo quelli registrati in `ToolCatalog` (`tool_catalog.py:422`, `register`). Integrazione e
  test di contratto usano gli strumenti di test che esistono già; i comandi git sono quelli di `squad_git.py` (MS6).

**Privacy: dove va il codice del progetto.** Le squadre moltiplicano gli agenti che leggono il progetto dell'utente e
lo mandano ai provider. `files.is_sensitive` (`files.py:58`) c'è già (PG0a); `egress.outbound` lo crea PG0b
(`../progetti/progetti-spec.md`, sez. 11). Per questo **MS0, MS5, MS6 e le tappe dopo dipendono da PG0**. MS0 apre
un'uscita nuova: `provider_executor.py` oggi è nella classe «D, senza chiamanti» dell'inventario delle uscite
(`2026-12-09-progetti-uscite.md:103`) e MS0 gli dà un chiamante. MS1–MS4 non aprono uscite.

**Sei principi, un caso per ogni via.**
- **P1, privacy alla fonte.** Un file di `files.is_sensitive` non si legge né si copia nei cloni, e quello che non
  entra non esce da nessuna via (bacheca, chat, log, diff, prompt). P1 copre i **nomi**; i contenuti (una chiave
  dentro `config.py`) li copre `redact` con `egress.outbound`, senza promessa di copertura totale.
- **P2, le squadre multiple esistono solo nel recinto** (sez. 3, D8).
- **P3, git difeso come in Progetti:** lista bianca di `.git/config`, `.git/info/attributes` assente, `.gitattributes`
  fisso, hook vuoti (sez. 6).
- **P4, la spesa per missione si conta in un punto solo, ed è un conto** (sez. 12): `guard`/`settle` con `task_id`.
- **P5, `guard` chiuso per difetto** con una missione a tetto attiva: nega le richieste senza missione (sez. 12;
  contabile).
- **P6, la garanzia dura sta a valle:** il tetto duro è il limite del provider, solo su uscite ufficiali (sez. 4
  punto 6 e sez. 12). Ogni promessa di budget cita «limite del provider (duro)» o «`guard` (contabile)».

| Dato | Percorso verso il provider | Controllo |
|---|---|---|
| Prompt della tappa con l'esecutore di MS0 | `ExecutionEngine._run_order` → `ProviderExecutor.execute` (`provider_executor.py:97`) → `_request` (`:151`) → `_post` (`:203`, `:212`) | `redact` (`guardrails.py:42`) ed `egress.outbound` (PG0b) prima di `_post`; test AST `tests/test_egress_choke.py` di PG0b; MS0 toglie `provider_executor.py` dalla classe D e aggiorna `tests/uscite_approvate.json`; finché PG0 non è unita MS0 gira con l'esecutore finto. **P1**; criterio 29 |
| Codice letto e scritto dalle squadre, contesto della tappa, passaggi del bus in copia, chat e bacheca | `leggi_file` → `files.read` (`mission.py:531`, `:535`) → `Hub.ask` → `providers.run`; `ContextBroker` (`lead_agent.py:296-307`, fonti `context_broker.py:226`, `:264`, `:88-91`); `AgentInbox.copies` (`agent_inbox.py:42`); `Organization.room_chat` (`organization.py:243-271`) e `_board_for` (`:135-150`) | `files.is_sensitive` sugli estratti e sui riferimenti; `owned_paths.check` prima della scrittura; MS0 non registra `RepoIndex` né `MemoryIndex` per le squadre; nel prompt del capo-squadra solo riferimenti (id, esito sì/no); la chat non scrive mai elenchi di «Serve te» in `room:<id>` (spia su `add_message`); la bacheca passa da `board_block` (`context_builder.py:117`): solo `ref` valido (`^(pezzo:[A-Za-z0-9._-]{1,64}\|commit:[0-9a-f]{40})$`, altrimenti post scartato) ed esito sì/no, testo libero scartato; `redact` ed `egress.outbound` come rete. **P1**; criteri 18, 29 |
| **Conoscenza e indice del codice nel prompt di ogni turno** | `Hub.ask`: `knowledge.context_for(query)` (`hub.py:1601`) e `code_index.context_for(query)` (`hub.py:1606`) aggiungono estratti al `system`, anche sul filo della squadra → `providers.run` | **P1 alla fonte, in due punti.** (a) Dentro `code_index.context_for` (`code_index.py:244-249`) un simbolo con `files.is_sensitive(hit["path"])` non entra nel blocco; dentro `knowledge.context_for` (`knowledge.py:307-311`) un estratto con `files.is_sensitive(<nome base di source>)` non entra. (b) Per i fili di squadra (MS0/MS5) i permessi `conoscenza` e `indice_codice` (`hub.py:1599`, `:1604`) sono OFF: l'estratto non nasce e **la query non parte verso l'embedder remoto**, quindi le squadre non moltiplicano quella via (che con una squadra sola resta il debito D1). Criterio 29: un documento `.env` nella base e un simbolo in `.env` non compaiono nel `system` di un turno di squadra |
| File sensibili tracciati da git, integrazione, storia recuperata, albero di lavoro della copia privata | clone di squadra e di integrazione (`squad_git`, MS6) → letture di squadre, agenti esterni, test (`git show`, `git log -p`) → provider | commit di partenza filtrato su branch orfano (`git ls-files -z` filtrato sul nome base), cloni a profondità 1, `git remote remove origin` dopo ogni clone, test e integrazione solo nel clone di integrazione dalla stessa base, copia privata mai cwd; con modifiche non committate la partenza si ferma; `squad_git` non fa `add`, `commit`, `stash` sul repo dell'utente. **P1**; criterio 24 |
| Codice verso gli agenti esterni (CLI) | `ExternalAgentRun` (S16a); `external_agent_driver.py` è futuro (S16b, il file non esiste: il file:riga si verifica in MS5) | copia privata senza file sensibili, cwd mai sulla radice (A2a, A2b di PG0), `owned_paths.check` sulla cwd (MS5); un agente fuori da `sandbox.wrap` non è offerto (D8). **P2**, **P3**; criteri 24, 28 |
| Segreto dentro un file con nome non sensibile (`config.py`, `docker-compose.yml`) | il file è tracciato ed entra nei cloni | **P1 non lo copre**: difesa principale `redact` (`guardrails.py:42`, `_REDACTIONS` a `:19`, più i prefissi `sk-`, `ghp_`, `AKIA`, `xox[bp]-`, `AIza`) in `egress.outbound` e in `board_block`. **Rischio dichiarato:** un segreto senza forma nota passa; criterio 29 |
| Output di test, build e CI, log, diff, terminale di squadra | lanciatore di PG4 solo nel wrap → esito nel brief o nel giro dopo → `Hub.ask` | **P1** e **P2**: `docker run` senza `-e` (`sandbox.py:70-80`), niente rete, `~`, `data/` né repo originale; dipendenze in sola lettura e senza nomi sensibili; `redact` ed `egress.outbound` come rete; comandi git sull'host con `gate.check` su `codice_progetto` (`gate.py:110`) solo nei cloni (**P3**); criteri 23, 26, 28, 29 |
| Prova di valore MS8 con modelli veri | come la prima riga | progetto campione nostro e finto: nessun dato dell'utente esce |
## 10. Contratti e schemi nuovi

Seguono la sez. 9 dello spec della plancia:
- una dataclass in `ryzhuk_os/contracts/` che solleva `ContractValidationError`;
- uno schema in `schemas/contracts/`, con il nome col trattino;
- i test in `tests/contracts/`;
- una voce in `.cline/memory/contract-registry.md`, controllata da `scripts/verify_contract_registry.py`.

| Contratto | File | Campi essenziali | Test |
|---|---|---|---|
| `SquadPlan` | `contracts/squad_plan.py`, `schemas/contracts/squad-plan.schema.json` | `project_id`; `rhythm` (1, 2 o 4); `squads[]` con `squad_id`, `room_id`, `roles` (`RolePlan`), `owned_paths`, `stage_ids`; `stages[]` con `id`, `dependencies`, `squad_id`, `estimate_minutes`, `estimate_eur`; `critical_path`; `split_advice` (`rhythms_allowed`, `reasons`); `contract_set_hash` | `owned_paths` disgiunti tra squadre; ogni tappa in una sola squadra; `dependencies` senza cicli (riusa `GraphError`, `graph_engineering.py:17`); `rhythm` ammesso da `split_advice`; giro dict → oggetto → dict |
| `ContractSet` | `contracts/contract_set.py`, `schemas/contracts/contract-set.schema.json` | `project_id`; `version`; `items[]` con `kind` (`api_schema`, `design_tokens`, `component_list`), `path`, `sha256`; `hash`; `approved_by`; `frozen_at` | `hash` ricalcolato uguale; un componente ha un solo proprietario; un set congelato si rifiuta se cambia senza `version + 1` |
| `IntegrationResult` | `contracts/integration_result.py`, `schemas/contracts/integration-result.schema.json` | `work_order_id`; `piece_id`; `squad_id`; `contract_hash`; `checks` (`contract_tests`, `merge`, `ci`, ognuno `passed` / `failed` / `skipped`); `status` (`merged`, `returned`, `conflict`); `receipt_ids`; `reason` | `merged` solo con tutti i controlli `passed`; `returned` richiede `reason`; `contract_hash` obbligatorio |

**Regole comuni:**
- Il campo `dependencies` ha lo stesso nome di `contracts/work_order.py:124`.
- Per `squad-event.schema.json`, che esiste già, si aggiungono i tipi `squad.created`, `rhythm.chosen`,
  `contract.frozen`, `contract.changed` e `piece.integrated`. È un'estensione, non uno schema nuovo.

## 11. Mappa del riuso

**Dal progetto** (licenza proprietaria):

| File | Cosa si prende |
|---|---|
| `graph_engineering.py:35–94` | Grafo, livelli topologici e cammino critico. Si aggiunge la durata (CPM). |
| `scheduler.py:40–109` | Frontiera eseguibile con `max_parallel`. |
| `execution_engine.py:87-101` | Ciclo che lancia le tappe eseguibili: oggi in serie, MS0 lo rende concorrente. |
| `work_orders.py:231` | `WorkOrderEngine.list(project_id)`: la verità del grafo (sez. 2). |
| `team_builder.py:23–58` | Ruoli dalla missione: si corregge e si estende. |
| `agent_orchestrator.py:316` | `TeamBuilder.select`: scelta degli agenti per squadra. |
| `lead_agent.py:110`, `:231` | `plan` e `create_team`: punto d'ingresso unico, dopo S14a. |
| `squads.py:28`, `contracts/squad.py:59` | Validazione dei modelli e contratto della squadra. |
| `weave_gateway.py:155–261` | Unione per file con ricevuta. |
| `weave_assign.py:115` | `assign`: assegnazione compito → agente con vincoli e costi, usata dentro la squadra. |
| `durable.py:92–131`, `:307`, `:366` | Stati, archivio dei figli e checkpoint. |
| `governor.py:100` | Autore diverso dal revisore. |
| `cost_governor.py:79`, `:217`, `:392`, `:511` | Stima, tetto del mese, `guard` e `settle`. |
| `worktree.py:23` | Solo `confined_path`, contro le uscite dalla radice. Il `Worktree` di `:38` fa solo `mkdir` e non si riusa: i worktree git sono codice nuovo (MS6). |
| `scripts/unisci-tappa.sh:2`, `:25-26` | Modello per unire e togliere branch e worktree senza perdere nulla. |
| `project_intelligence/` (spec Progetti, PG3) | Mappa per raggruppare i file in squadre. |

**Da fuori:** solo idee, nessun codice da copiare. Il pezzo «CPM ~60 righe» che la ricerca proponeva di scrivere
esiste già in `graph_engineering.py`.

| Progetto | Licenza | Cosa si prende | Fonte |
|---|---|---|---|
| Claude Code agent teams | documentazione | Il controllo a fine compito che può respingere (hook con uscita 2) diventa la nostra `independent_review` prima dell'unione. Anche la regola «ogni compagno ha file suoi». | https://code.claude.com/docs/en/agent-teams |
| Cursor | articolo | L'integratore come compito e non come ruolo fisso; niente lock fini. | https://cursor.com/blog/scaling-agents |
| Cognition | articolo | Un solo autore dove l'ambito è condiviso; revisione a contesto pulito. | https://cognition.com/blog/dont-build-multi-agents |
| AutoGen / Magentic-One | MIT, archiviato | Ripianificare dopo più di 2 giri senza progresso. Da noi c'è già `no_progress_guard` (spec plancia, sez. 8). | https://github.com/microsoft/autogen |
| NP-Bench | articolo | Ambiti di file dichiarati prima della partenza. | https://arxiv.org/abs/2610.07261 |

**Dipendenze nuove:** nessuna. Grafo, hash, espressioni regolari e JSON Schema sono già nel progetto o nella
stdlib.

## 12. Tappe proposte dopo S19

**Numerazione.** Le tappe si chiamano MS0–MS8 per non scontrarsi con le PG0–PG10 di «Progetti». Una PR ciascuna.
Al massimo 2 tappe in parallelo, come nel piano della plancia. File caldi: `server.py`, `index.html` e il registro
dei contratti.

| Tappa | Cosa | File | Dipende da | Rischio | Modello |
|---|---|---|---|---|---|
| MS0 | Esecutore concorrente: `run_once` lancia fino a `max_parallel` tappe insieme, un thread per tappa (`concurrent.futures`). **Ripresa:** si estende `DurableExecutionCoordinator` (`durable_execution.py:30`): ogni thread esegue con `execute` (`:87`), che prenota con `begin_work_execution` (`durable.py:399`, claim `bridge.claim` → `work_orders.start`, `durable_execution.py:104-108`) e vieta di ripetere un esito non confermato (`replay_blocked`, `:115-119`). Dopo un crash una tappa `execution_running` va in «Serve te» e riparte solo con `acknowledge_unconfirmed` (`:215`); le mai partite le rilancia lo scheduler. Ponte e ciclo li costruisce `GovernedRuntime` (`governed_runtime.py:90-101`) e MS0 li riusa. (a) **L'adattatore** (`ExecutionAdapter`) ha il corpo di `_run_order` (`execution_engine.py:117-183`) **senza transizioni di `WorkOrderEngine`** (né `start`, `block` `:159`, `complete` `:183`, `fail` `:240`, `:253`): l'esito va nello `status` del ciclo e `bridge.finalize` trova l'ordine `in_progress`. (b) I tentativi di `max_retries` stanno dentro **una** prenotazione. (c) Il `WorkOrderEngine` usa lo stesso archivio di `WorkflowStore` (`store.py:673-674`, `require_shared_storage`). (d) **Fine del pezzo:** `bridge.finalize` (`work_order_execution_bridge.py:61-62`) su `succeeded` fa `complete`; per un figlio pezzo MS0 passa una finalizzazione che non lo chiama (`complete` arriva solo a `merged`, sez. 2) e su `blocked`/`failed` applica `block`/`fail`. Test: criterio 13. **Pezzi condivisi:** un lucchetto per `WorkOrderEngine`, uno per il `LeadAgent`, `scheduler._active` sotto `acquire`/`release` (`scheduler.py:50`, `:59`). `ExecutionEngine` nasce nel percorso vero del `LeadAgent`, con `ProviderExecutor` solo dopo PG0 | `execution_engine.py`, `durable_execution.py`, `scheduler.py`, `lead_agent.py`, `provider_executor.py`, `tests/uscite_approvate.json`, test | S19, PG0 (PG0a, PG0b) | alto (concorrenza; primo parallelo vero) | Opus |
| MS1 | Contratti `SquadPlan`, `ContractSet` e `IntegrationResult`, con schemi, test e registro; tipi nuovi in `squad-event` | `contracts/`, `schemas/contracts/`, `tests/contracts/`, registro | S19, PG1 (registro in serie) | medio (registro caldo) | Opus |
| MS2 | Grafo da `WorkOrderEngine.list(project_id)` e `parent_id`, con test «stessi id in `WorkflowStore`»; durata nel cammino critico; `_parallel_groups` sostituito dai livelli; nota nella 6bis (pezzi fermi a `integration_review`) | `graph_engineering.py`, `lead_agent.py`, test | MS0, MS1 | medio | Sonnet |
| MS3 | `team_builder` a parole intere, ruoli `architect`/`design`/`integrator`, `TeamPlan` → `RolePlan`, divisore D1–D7 con l'arrotondamento di D2 (`split_advisor.py`) | `team_builder.py`, `split_advisor.py`, test | MS1 | basso | Sonnet |
| MS4 | Squadre dalla mappa di Progetti con il raggruppamento della sez. 4, o dall'elenco dei componenti | `team_builder.py`, `project_intelligence/` (solo lettura), test | MS3, PG3 | medio | Sonnet |
| MS5 | `owned_paths.check` in `NativeEditor.apply` (`native_edit.py:238`) e nei punti che non ci passano (`weave_gateway.py:163`, cwd degli agenti esterni); niente terminale di `ProviderExecutor` per le squadre; `.git/**` e `.gitattributes` sempre fuori ambito; verifica che il wrap di PG0a copra `_run_terminal` (se no, lo copre MS5) e che con Docker spento il terminale di squadra non parta; verifica del file:riga di `external_agent_driver.py` (S16b); congelamento e hash del contratto; `contract_change` con la dipendenza aggiunta e il segnale di sosta | `owned_paths.py`, `native_edit.py`, `mission.py`, `weave_gateway.py`, `external_agent_driver.py`, `contract_freeze.py`, test | MS1, MS2, PG0, S16b | alto (sicurezza) | Opus |
| MS6 | Integrazione continua: `squad_git.py` (la copia privata di Progetti solo come sorgente; commit di partenza filtrato su branch orfano, costruito in un clone di preparazione senza checkout con `read-tree` e `commit-tree`, senza `commit`, `add`, `stash` sul repo dell'utente; cloni `file://` a profondità 1 senza remoto per squadre e integrazione, o worktree della copia GitHub; fermata sulle modifiche non committate; branch `ryzhuk/squad-<id>`, fetch con refspec forzato, merge nel clone di integrazione, fetch + rebase dei cloni a ogni unione; test di squadra nei cloni e suite completa nel clone di integrazione, solo in `sandbox.wrap` con `.git` in sola lettura e `--user <uid>:<gid>`, da `run_text_program` con `gate.check` su `codice_progetto`; git difeso come P3; nessun ramo con Docker spento); `complete` del pezzo solo a `merged`; percorso della radice con la revisione del prodotto intero; nodo «integra X»; `owner_approved` dall'integratore; `IntegrationReceipt` nel ledger; rotta `GET /api/projects/<id>/graph` e mappa dei 4 stati | `squad_git.py`, `integration.py`, `weave_gateway.py`, `sandbox.py`, `server.py`, registro dei contratti, test | MS2, MS5, PG0, PG2, PG4, PG5 | alto (flusso, git sul progetto altrui, file caldo) | Opus |
| MS7 | Ritmi e costo: stima con `cost_governor.estimate` × chiamate attese, in EUR; `month_headroom_eur` estratta da `_decide` e usata da `guard` e dal precontrollo; **conto per missione contabile (P4/P5):** `id_missione:<id>`, `task_id` in `GovernorRequest`, `guard`/`settle` per missione, P5 e test AST; **tetto duro (P6):** `misurabile` (provider e `baseUrl`) in piano, in `Hub.run(who)` e in `ProviderExecutor._request`, `max_tokens` in `_openai_compatible`, 402 e «usage limits» non riprovati e mai alla riserva; D7 e proposta di scendere in «Serve te», lista testuale in plancia | `rhythm.py`, `cost_governor.py`, `provider_executor.py`, `retry_policy.py`, `hub.py`, `server.py`, `index.html` (minimo), test | MS3, MS6 | medio (file caldi) | Sonnet |
| MS8 | Prova di valore: tetto duro = budget (workspace + credito DeepSeek ≤ budget, conferma dei passi del capo prima di partire); gira solo nel server (lo script chiama le API e non spende); progetto campione; ogni giro è una missione propria con il suo `tetto_missione`; controlli del margine del mese, del giro e del `tetto_giorno`, taratura con `C1_vero`, ore di picco (sez. 12); in CI solo con modello finto | `scripts/prova_valore_squadre.py`, `tests/`, `docs/` | MS4, MS7 | alto (costi della prova vera) | Sonnet |

**Ordine: insieme a «Progetti», come ha scelto il capo (scelta 4).** Le PG restano nei loro turni
(`../progetti/progetti-spec.md`, sez. 11: T19 = PG1, T20 = PG2, T21 = PG3 ‖ PG4, T22 = PG5 ‖ PG8, T23 = PG6,
T24 = PG7, T25 = PG10, T26 = PG9). Le MS entrano accanto, nei turni con una sola PG e con file disgiunti:

| Turno | Progetti | Squadre | Perché non si pestano |
|---|---|---|---|
| T19 | PG1 | MS0 | MS0 tocca esecutore e scheduler; PG1 solo contratti e registro. |
| T20 | PG2 | MS1 | PG1 ha già chiuso il registro; PG2 non lo tocca. |
| T21 | PG3 ‖ PG4 | — | turno pieno |
| T22 | PG5 ‖ PG8 | — | turno pieno |
| T23 | PG6 | MS2 | PG6: `hub.py`, `rules.py`, `external_agent_*`; MS2: grafo e `lead_agent.py`. |
| T24 | PG7 | MS3 | PG7: `index.html`, `server.py`; MS3: `team_builder.py`, `split_advisor.py`. |
| T25 | PG10 | MS5 | PG10: `permissions.py`, `gate.py`, `server.py`; MS5: `mission.py`, `weave_gateway.py`, `external_agent_driver.py` (PG9 lo tocca in T26, dopo). |
| T26 | PG9 | MS4 | MS4 legge `project_intelligence/` e scrive solo `team_builder.py`. |
| T27 | — | MS6 | `server.py` e registro: da sola. |
| T28 | — | MS7 | `server.py`, `index.html`. |
| T29 | — | MS8 | prova di valore. |

- PG0 va prima di T19. MS6 non può andare prima di MS5 (T25), e T24–T26 hanno `server.py` occupato.

**Prova di valore (MS8):**
- **Stesso progetto, più giri:** un progetto campione nostro e finto, da 10 a 20 tappe (mai meno di 10), con lo stesso spec, `ContractSet` v1, commit e modelli. **3 giri per lato:** 3 con
  1 squadra e 3 con 2. Il ritmo 4 non si prova: con la soglia di costo 2 × C1 e la stima della sez. 7 (fino a 3,8 × C1)
  l'esito «non valgono» sul costo è atteso già prima; il piano lo dice.
- **Cosa si misura:**
  - **tempo di macchina:** dal `created_at` della transizione della radice verso `approved` alla prima verso
    `release_candidate` (`WorkflowStore.transitions`, `durable.py:655`). Le approvazioni le dà un approvatore
    automatico finto con ritardo 0, uguale nei due bracci; non si sottrae nulla (togliere le attese di un figlio
    toglierebbe il tempo in cui lavorano le altre squadre e favorirebbe il braccio a 2);
  - **costo:** dal ledger (`spent_since`, `ledger.py:214`);
  - **difetti del prodotto:** il progetto campione ha una **suite di accettazione nascosta**, scritta e congelata (hash
    nel ledger) prima dei giri da chi non partecipa ai giri, contro lo spec e il `ContractSet` v1: almeno 1 test per
    requisito e almeno 30 in tutto, mai mostrata agli agenti né messa nelle loro copie. **Difetti = test nascosti rossi
    sul prodotto finale, e basta** (è deterministica);
  - **revisore cieco** (secondaria, fuori soglia): modello fisso a contesto pulito, stesso prompt per i due bracci,
    temperatura 0, 3 letture per prodotto, mediana, senza sapere quale braccio ha scritto; criteri scritti prima dei giri
    e congelati con la suite. Un suo difetto entra nella soglia solo se diventa un test riproducibile aggiunto alla suite
    nascosta prima del confronto e rilanciato sui 6 prodotti;
  - **eventi di processo** (test di contratto rossi, CI intermedi rossi, conflitti git, attesa in coda test, tappe rifatte
    per rosso al merge): registrati a parte, fuori dalle soglie; più il numero di interventi del capo.
- **Soglie, scritte prima dei giri** (mediane dei 3 giri). **Le squadre valgono se il tempo scende di almeno il 30%
  (tempo_N ≤ 0,7 × T1), i difetti del prodotto non superano quelli di 1 squadra + 1 e il costo non supera 2 × C1.**
  Devono valere tutte e tre.
- **Non conclusivo:** se gli intervalli dei tempi dei due lati si sovrappongono, se quelli dei difetti si sovrappongono
  di più di 1, o se un giro si ferma per un errore estraneo e non si può rifare.
- **Se passa:** il ritmo predefinito diventa quello che il divisore consente, e le stime usano i rapporti misurati
  (nel quaderno).
- **Se fallisce o non è conclusivo:** il predefinito resta 1 squadra; il piano mostra ancora i ritmi 2 e 4 con i numeri
  misurati e la scritta «nella prova non ha reso: costa di più senza un guadagno misurato»; D1 e D2 si alzano (nel
  quaderno); una seconda prova solo su un progetto diverso e con un nuovo ok del capo sul budget.
- **Costo della prova, stima grezza.** Ipotesi: 10 chiamate per tappa, da 20.000 token in entrata e 2.000 in uscita;
  prezzi in USD per milione di token (`pricing.py:45-58`); 1 USD = 1 € (`usd_per_eur`, `cost_governor.py:229-230`).
  Sei giri = 3 × C1 con 1 squadra + 3 × 2 × C1 con 2 squadre = **9 × C1**, con C1 = tappe × costo di una tappa. Il
  revisore cieco: 18 letture da 60.000 in e 2.000 out, ≈ 0,18 € fuori picco e ≈ 0,37 € in picco. Non contano i tentativi
  di `max_retries`: li copre la taratura del giro 1.

  | Modello | Costo di una tappa | 10 tappe (9 × C1) | 14 tappe | 20 tappe |
  |---|---|---|---|---|
  | `deepseek-flash` fuori picco (`offPeak` 0,5) | ~0,042 € | ~3,78 € | ~5,29 € | ~7,56 € |
  | `deepseek-flash` in picco | ~0,084 € | ~7,56 € | ~10,6 € | — |
  | `claude-haiku-4-5-20251001` | ~0,30 € | ~27 € | ~38 € | ~54 € |
  | `claude-sonnet-5` | ~0,60 € | ~54 € | — | — |

  Con il revisore, 10 tappe costano ≈ 3,96 € fuori picco e ≈ 7,93 € in picco. Con i modelli Claude la prova non ci
  sta nel tetto API di 10 € al mese (`docs/idee/quaderno.md:18`). Prima dei giri MS8 rifà la stima con
  `cost_governor.estimate` (`:79`) e chiede l'ok in «Serve te». **Mai sotto 10 tappe:** se a 10 tappe la stima supera
  il budget, la prova si rimanda e si torna dal capo.

- **Tetto duro = budget (P6, limite del provider).** Ogni giro è una missione propria (`task_id` = `prova-<n>`).
  - **Limite del provider.** Anthropic: un workspace dedicato alla prova, con limite di spesa mensile; a limite
    raggiunto risponde 400 «workspace API usage limits» (https://anthropic.com/news/workspaces,
    https://platform.claude.com/docs/en/api/admin/spend_limits/create). DeepSeek: credito prepagato, a saldo zero
    risponde 402 «Insufficient Balance» (https://api-docs.deepseek.com/quick_start/error_codes). Il limite Anthropic
    è mensile, non per missione; il ritardo di contabilità del provider non è quantificato dalla documentazione.
  - **Divisione: limite del workspace + credito DeepSeek ≤ budget.** Il capo sceglie la quota DeepSeek q
    (0 ≤ q ≤ budget); il limite del workspace è budget − q. **Predefinito: tutto su un solo provider** (q = 0, prova e
    revisore cieco su Anthropic; oppure q = budget, nessun workspace e prova e revisore su DeepSeek, opzioni a e b
    della domanda 1). Un provider con quota zero è fuori dalla prova e senza chiave nel server. MS8 mostra in «Serve te»
    le due cifre e non parte senza la conferma della somma.
  - **Saldo DeepSeek.** Il saldo è unico per l'account: MS8 lo legge con `GET https://api.deepseek.com/user/balance`
    (gratuita, in `tests/uscite_approvate.json`) e non parte se supera q; lo mostra in «Serve te».
  - **Passi del capo** (nomi delle voci della Console da verificare sulle pagine citate): (1) crea il workspace
    dedicato e imposta il limite = budget − q; (2) crea la chiave dentro il workspace e configurala come **unica**
    chiave Anthropic del server (`ANTHROPIC_API_KEY`, `provider_executor.py:41`, e la credenziale degli agenti
    Anthropic di `Hub`); (3) carica sull'account DeepSeek al massimo q; (4) a prova finita revoca la chiave e chiudi il
    workspace. MS8 non parte finché il capo non conferma in «Serve te». La chiave non è verificabile dal codice
    (non dice a quale workspace appartiene).
  - **Il 402 ferma la squadra.** `Hub.backup_for` (`hub.py:1115`, usata a `:1201`) passa alla riserva sugli errori
    non transitori: in una missione a tetto **402 e «usage limits» non passano mai alla riserva**, il turno fallisce
    con l'errore e la squadra si ferma («non conclusivo, fermata dal limite del provider»); una riserva non
    misurabile è ignorata. Il 402 non si riprova: oggi `classify_failure` (`retry_policy.py:44`) lo classifica `PROVIDER`
    per la parola «provider» (`:68`), quindi retryable. Si aggiunge come **primo** controllo testuale, subito dopo
    `text = ...` (`:59`) e prima di TRANSIENT (`:60`), RATE_LIMIT e TOOL, il marcatore `402` / `insufficient balance` /
    `usage limits` → `AUTHORIZATION`. Test: `provider HTTP 402: ... req_503...` non è riprovato; un 503 sì.

- **Uscite ammesse (D9).** (a) **`Hub`**: provider e modello vengono dal record dell'agente
  (`providers.run`, `:1162-1177`); `misurabile` filtra al piano e anche in `Hub.run(who)`: se a missione aperta il
  record è stato cambiato e non passa, `ProviderError` con il motivo. (b) **`ProviderExecutor`**: usa il routing, non
  i record; la regola sta in `_request` (`provider_executor.py:157-158`): in una missione a tetto
  `routing.provider.strip().lower()` dev'essere `anthropic` o `deepseek` (il valore reale è `"DeepSeek"`), con
  `self.endpoints[provider] == _ENDPOINTS[provider]` (gli `endpoints` sono sovrascrivibili, `:79-95`), oppure la
  richiesta è gratuita; altrimenti `ProviderExecutionError`. `_openai_compatible` (`:229-245`) manda
  `max_tokens = max(256, min(prompt.token_budget, 8192))`, come `_anthropic` (`:260-265`). (c) **Riserva:** vedi sopra.
  (d) **Riassunto e compattazione:** `params.summarizer` è già filtrato da `misurabile`.

- **Conto per missione (P4/P5, contabile: `guard` arresta in anticipo e conta).** Senza `ContextVar` (si perde nei
  thread che il codice crea: `hub.py:1480`, `:1329`, `mission.py:899`, `:940`): la missione si ricava dai dati.
  1. **Filo e ordine → missione.** Chi crea il filo di una squadra o del giro MS8 e i suoi ordini scrive
     `id_missione:<id>` con `store.set_setting` (`store.py:855`; una chiave per filo, una per ordine), prima del primo
     turno. Il legame ordine-missione oggi nasce in `mission.start` (`mission.py:936-939`; ripresa `:897`); per le squadre
     lo scrive l'orchestratore di MS0. Le chiavi si tolgono nel `finally` di MS8, alla chiusura della squadra e, se
     orfane, al riavvio.
  2. **`guard` riceve il filo.** `GovernorRequest` (`cost_governor.py:30`) guadagna `task_id: str = ""`;
     `Hub._governor_check` (`hub.py:633`) lo riempie con `mission_thread`, `ProviderExecutor._cost_request`
     (`:181-191`) con `prompt.work_order_id`, la compattazione (`hub.py:771`: `_governor_check(writer, thread)`) col
     filo compattato e il riassunto di missione (`mission.py:689-692`) con il filo o `mission_id`; per compattazione e
     riassunto `tokens_out` = `maxTokens` (`request_for` usa oggi 400, `cost_governor.py:580`).
  3. **`_decide`** risolve `id_missione:<task_id>`; la spesa è `store.mission_spent` (`store.py:1150`) più le riserve
     in volo con lo stesso `mission_id` (campo nuovo di `Reservation`); `settle` legge il `mission_id` dalla
     `Reservation` e scrive `task_id = mission_id` in qualunque thread giri. Il tetto è `tetto_missione:<id>`, con
     ripiego sul globale (`estimate`, `cost_governor.py:126-131`).
  4. **P5.** Se esiste `tetto_missione:<id>` di una missione viva, `guard` nega ogni richiesta con `task_id` vuoto o
     non registrato («richiesta senza missione durante una missione a tetto», voce `senza-id`), e ogni richiesta con
     `provider` o `model` vuoti, salvo `is_free`. Il `tetto_missione` globale non attiva P5. Durante la prova le
     richieste a pagamento fuori dalla prova sono quindi negate (chat, FIM, embedding remoti); le gratuite passano. A
     prova finita le chiavi sono tolte e P5 è spento.
  5. **Test AST** `tests/test_governor_callsites.py`: percorre `ryzhuk_os/**/*.py` (`rglob`) e fallisce su ogni
     chiamata a `guard`, `_governor_check`, `GovernorRequest`, `request_for`, `Metered`, `providers.run` senza
     `task_id` (o con `task_id=""`), su alias e riferimenti non-chiamata, e su `ECCEZIONI` (chiave
     `file:funzione:indice`, con motivo) che non hanno più il loro punto. I punti noti senza id e le vie che non passano da
     `guard` sono nell'allegato (D2–D6), non sono promessa.
  6. **Sforamento contabile** ≤ chiamate in volo × (limite di token in uscita × prezzo in uscita) + l'errore della stima
     in ingresso (caratteri / 3). `Hub.run(who)` (`hub.py:1145`) inietta `maxTokens` = tetto se manca
     (`who = {**who, "params": {...}}`), per le sole missioni a tetto. Il tetto del mese è rigido dentro un processo
     (`_guard_lock`, `cost_governor.py:351-353`). Test `tests/test_provider_limit.py`: la richiesta in uscita porta
     `max_tokens` per `providers._anthropic`, `ProviderExecutor._anthropic` e `_openai_compatible`.

- **Controlli di MS8** (tutti contabili; la garanzia è il limite del provider):
  - **tetto del giro:** `tetto_missione:prova-<n>`, con stima del giro × 1,25 ≤ X ≤ residuo del budget; sotto, il giro
    non parte («non conclusivo»); il `tetto_missione` globale non si tocca;
  - **margine del mese:** parte solo se `month_headroom_eur(store)` (sez. 7) ≥ budget + margine dell'opzione scelta
    (domanda 1); se no aspetta il mese dopo e lo dice in «Serve te»;
  - **prima di ogni giro:** il residuo basta per il giro alla stima × 1,25 e il giro ci sta nel `tetto_giorno`
    (`cost_governor.py:120-124`);
  - **taratura:** il giro 1 misura `C1_vero`; la prova continua solo se `9 × C1_vero + revisore ≤ budget`;
  - **ore di picco:** `estimate` usa l'ora attuale (`cost_governor.py:82`); MS8 stima con `when` = ora di partenza e
    con l'opzione (a) un giro parte solo se finisce prima del picco (lun-ven 01-04 e 06-10 UTC, `pricing.py:52`);
  - **un solo processo:** la prova gira nel server; lo script chiama le API e non spende.
- **Limite onesto:** un progetto, 3 giri per lato. Il risultato vale per progetti simili e non è una legge.

## 13. Fuori dallo spec

- Più di 4 squadre, o squadre su macchine o cloud diversi.
- Agenti indipendenti senza capo-squadra né scheduler.
- La scelta tra squadre per strati e fette verticali come regola fissa. Non è verificata (ricerca): il costruttore
  propone dai legami della mappa, e la prova di valore dirà di più.
- Il cambio di ritmo automatico a metà lavoro: si propone, decide il capo.
- La grafica della plancia in React: la fa la riscrittura della plancia; qui ci sono solo rotta e lista.
- La scrittura automatica dei contratti senza approvazione.
- Nuove dipendenze, e nuovi stati in `TRANSITIONS`: si usano quelli di `durable.py:92`.

## 14. Criteri di accettazione

Ognuno ha un test o un comando che lo prova.

1. `SquadPlan` con `owned_paths` sovrapposti → `ContractValidationError` (test in `tests/contracts/`).
2. `SquadPlan` con `dependencies` cicliche → errore. Con un grafo a catena il divisore restituisce
   `rhythms_allowed == (1,)` e un motivo D1 (test di `split_advisor`).
3. «build the api» non produce il ruolo frontend (test di `team_builder`, contro il difetto di `team_builder.py:40`).
4. Con 12 tappe in 2 gruppi disgiunti, il piano offre i ritmi 1 e 2 ma non 4 (D2). Con una formula che dà N = 3, il
   ritmo diventa 2 (arrotondamento per difetto).
5. `critical_path` con durate restituisce il cammino più lungo in minuti, non in nodi (test di `graph_engineering`).
6. Una scrittura fuori dagli `owned_paths` viene rifiutata prima di toccare il disco, con un evento nel ledger, in quattro
   punti: `NativeEditor.apply` (`native_edit.py:238`, che copre `scrivi_file`, `files` e `agent_workspace`),
   `WeaveGateway`, un agente esterno finto con la cwd fuori ambito e il terminale di `ProviderExecutor`: una tappa
   di squadra che chiede `terminal` non lo apre (test con prompt ed esecutore finti). In più, una scrittura di
   una squadra in `.git/config`, in `.git/hooks/` o in `.gitattributes` viene rifiutata anche se `owned_paths`
   contiene `**`.
7. Un pezzo con hash del contratto diverso da quello congelato non entra in `integration_review` (test di
   integrazione).
8. Un pezzo con test di contratto rosso finisce in `returned`, e nasce un figlio nuovo per la squadra proprietaria
   (test).
9. Con la pausa del gate attiva nessuna squadra e nessun integratore partono (test con `Gate.paused`). Con un
   `contract_change` aperto, le tappe che ne dipendono non partono e le altre sì (test dello scheduler).
10. Un ritmo con stima (`cost_governor.estimate` × chiamate attese × moltiplicatore, in EUR) oltre `month_headroom_eur`
    viene rifiutato (test con `usd_per_eur` diverso da 1: `guard` e precontrollo vedono lo stesso residuo). Ogni tappa
    che parte ha una riserva di `guard` chiusa da `settle`.
11. `GET /api/projects/<id>/graph` restituisce nodi, frecce, cammino critico e stati ridotti ai quattro della plancia
    (test della rotta).
12. MS8 produce la tabella con 3 giri per lato, le mediane e l'esito («valgono», «non valgono», «non conclusivo») contro
    le soglie della sez. 12. Il tempo di macchina è letto dalle transizioni della radice con la stessa funzione per i due
    bracci e senza sottrazioni (con un `OwnerInbox` finto che ha voci aperte in un solo braccio il tempo non cambia); i
    difetti della soglia vengono **solo** dalla suite nascosta (un revisore finto che segnala 5 difetti non cambia
    l'esito). Gli eventi di processo compaiono a parte; il revisore cieco ha una colonna sua, con la mediana di 3 letture
    e i criteri con hash nel ledger prima del primo giro. La suite nascosta non compare in nessun prompt né nelle copie
    degli agenti. In CI gira con il modello finto, senza rete né token.
13. **Parallelo vero (MS0):** due tappe finte da 1 s, con ritmo 2, finiscono in meno di 1,5 s; con ritmo 1 in almeno 2 s.
    Dopo un crash simulato una tappa `execution_running` non riparte da sola e va in «Serve te» (anche con `max_retries`
    = 2 e crash al tentativo 2: una sola prenotazione); le mai partite ripartono. Con un `WorkOrderEngine` spia,
    l'adattatore non chiama `start`, `block`, `complete`, `fail`; `bridge.finalize` su un figlio pezzo `succeeded`
    non solleva `WorkOrderClaimError` e lascia l'ordine `in_progress`; un ciclo `blocked` porta l'ordine a `blocked`
    una volta sola. Un `WorkOrderEngine` su un'altra connessione SQLite fa fallire `execute`. 4 tappe finte in parallelo per
    50 giri non perdono stati. Con `ProviderExecutor` vero e senza `egress.outbound`, il test AST di PG0b è rosso.
14. Un figlio pezzo unito resta in `integration_review` con `IntegrationResult` `merged`; solo la radice passa a
    `release_candidate` (test sulle transizioni).
15. Su una cartella locale temporanea `squad_git` crea il commit di partenza filtrato nel clone di preparazione (solo
    indice, nessun `.env` su disco), poi il clone di integrazione e i cloni delle squadre; la preparazione non esiste
    più a fine partenza e ogni clone ha `.git/hooks` vuoto. Unisce il branch `ryzhuk/squad-<id>` con `merge --no-ff`,
    e l'hash del `.git` dell'originale è lo stesso prima e dopo; su una copia GitHub finta crea un worktree. Senza l'ok
    su `codice_progetto` non parte nessun comando. Con un file modificato e uno non tracciato la partenza si ferma e la
    voce li elenca in due liste, con le sole scelte «parto dall'ultimo commit» o «committa tu»; senza scelta non nasce
    nessun clone; con la prima nessun clone contiene la modifica né il file nuovo (`config/.env` non tracciato compreso).
    I test girano una volta sulla base; un rosso di partenza non apre una colpa. Il piano riporta il tempo di clone
    misurato e i cloni senza lavoro non unito sono tolti.
16. Due eventi `contract.changed` nello stesso progetto → proposta del ritmo inferiore in «Serve te» (D7, test).
17. Il raggruppamento di MS4 su una mappa finta dà gli stessi gruppi a ogni giro e manda i file ponte
    all'integratore.
18. Con un `.env` finto nel progetto campione, nessun prompt di architetti, squadre, integratori o revisori lo
    contiene (test di PG0, criterio 28 dello spec «Progetti», ripetuto in MS5 e MS6).
19. Su `main` la CI è verde in tutti i controlli `quality` (3.10–3.13), con il numero letto dall'output.
20. B2 dipende da B1: con B1 a `integration_review` B2 non parte; parte solo dopo che B1 ha `IntegrationResult`
    `merged` e il suo `WorkOrder` è `completed`. Un `contract_change` sblocca le tappe solo dopo l'ok di Carlo sulla
    v2 (test dello scheduler).
21. La radice passa a `self_checked` solo con tutti i pezzi `merged`, poi da `independent_review` (revisore diverso da
    autori e integratori, sul prodotto intero) e `integration_review` (CI finale) a `release_candidate`; un difetto della
    revisione la tiene in `independent_review` finché il figlio di correzione non è `merged` (test sulle transizioni).
22. Un pezzo `merged` non compare tra i lavori aperti né tra quelli fermi (`stale_items`, `durable.py:905`) (test).
23. Con Docker spento (sandbox finto che solleva `SandboxUnavailable`), una tappa di squadra con `terminal` negli
    `authorized_tools` non apre nulla: nessun `Terminal` creato e nessuna chiamata a `gate.check` come ripiego
    (test con esecutore finto). Con Docker acceso il comando gira nel wrap con la cwd uguale al clone della squadra
    e `strict=True`.
24. **Privacy dei cloni e dell'integrazione:** con un `.env` e un `config/.env` **tracciati** nella storia del progetto
    finto, dopo MS6 non sono nell'albero di nessun clone né in `git ls-tree -r` del commit di partenza, che non ha
    genitori. In ogni clone (la cwd dei test dell'integratore compresa) `git log --all -- .env config/.env` è vuoto,
    `git rev-list --count HEAD` prima dei merge vale 1, `git remote` è vuoto, `git fetch --unshallow` fallisce e il
    vecchio commit non c'è (`git cat-file -e` fallisce). Un `.env` o `secrets.yaml` **non tracciato** non entra mai in
    un clone. Con modifiche non committate la partenza si ferma e **nessun comando git ha scritto sul repo dell'utente**:
    albero, indice, `git stash list` e hash del `.git` sono identici prima e dopo. Con un lanciatore finto che registra
    la cwd, nessun comando ha come cwd la copia privata.
25. **Pezzi uniti nei cloni:** C2 dipende da B1; dopo il `merge --no-ff` di B1 il clone di C, al via di C2, contiene i
    file di B1 (fetch + rebase), fatto solo a tappa finita. Un rebase in conflitto si annulla, ferma la tappa e apre una
    voce in «Serve te». Il `git fetch` dell'integratore dopo un rebase riesce grazie al `+` del refspec. Il diff di una
    squadra, dal suo commit di partenza, contiene solo i suoi file e non tocca un `.env` tracciato (test di `squad_git`).
26. **Test di squadra e dipendenze:** a fine tappa il lanciatore finto lancia nel clone della squadra i test di contratto
    e dei suoi `owned_paths` **solo dentro `sandbox.wrap`** (con `--user <uid>:<gid>`), senza aprire nessun terminale
    dell'agente; due squadre li lanciano insieme, ognuna nel suo clone. **Con Docker spento** (sandbox finto che solleva
    `SandboxUnavailable`) o con un agente fuori dal wrap, il divisore offre solo 1 squadra (D8) con il motivo, nessun
    clone nasce e nessun `gate.check` è chiamato per i test; se Docker si spegne a metà nessun test parte e compare la
    voce in «Serve te». L'integratore lancia la suite completa nel clone di integrazione. Un test che scrive in un file
    di un'altra squadra non entra nel commit (il confronto di hash lo ripristina e il ledger lo registra; `git add --
    <owned_paths>`, mai `-A`). Le dipendenze sono montate in sola lettura, una cartella con un nome di
    `files.is_sensitive` non si monta, e senza dipendenze i test non partono e compare una voce in «Serve te».
27. **Budget della prova (MS8), con archivio e finto provider.**
    - **Conto (P4):** oggi una `Hub.ask` dentro la missione di prova, oltre il suo tetto, passa; dopo MS7 sono negate `Hub.ask`
      (anche da thread nuovo: `Hub.ask(wait=True)`, `threading.Thread`, stanze, `Mission.run`), `ProviderExecutor` e
      una `Metered` di un'altra via, e la voce di `cost_ledger` porta `task_id = prova-<n>`. Compattazione
      (`hub.py:771`) e riassunto (`mission.py:689`) sul filo registrato, oltre il tetto, sono negati. Un filo non
      registrato non cambia. Con due missioni a tetti diversi ciascuna ha il suo. Un giro con tetto 0, sopra il
      residuo o sotto la stima × 1,25 non parte.
    - **P5:** con `tetto_missione:<id>` di una missione viva una richiesta senza `task_id` o con modello vuoto è negata
      (voce `senza-id`); con il solo `tetto_missione` globale passa; a prova finita passa. Il test AST passa e
      fallisce con un punto nuovo senza id, `task_id=""`, un alias, un riferimento non-chiamata, una `providers.run`
      fuori da `Metered` non in `ECCEZIONI`.
    - **Uscita ammessa (HIGH 1).** `misurabile` e `ProviderExecutor._request` scartano: provider diverso da
      `anthropic`/`deepseek` (salvo gratuiti); **agente `deepseek` con `baseUrl` OpenRouter**; **agente `anthropic` con
      `baseUrl` verso un proxy**; **executor con `endpoints["DeepSeek"]` sovrascritto**; Ollama con `baseUrl` non
      locale; `terminal`/`browser`; modello vuoto; `summarizer`/`riserva` non misurabili. Con routing `"DeepSeek"`
      (valore reale) e con `Anthropic` passa, con un servizio gratuito passa, senza tetto nulla cambia. Un record
      cambiato a missione aperta (`provider` → `openai`) è rifiutato da `Hub.run(who)`.
    - **Tetto duro (HIGH 2).** Un **finto provider risponde 402** (e un altro 400 «usage limits»): il turno fallisce
      con il motivo, **nessuna chiamata alla riserva**, la squadra si ferma, MS8 chiude «non conclusivo, fermata dal
      limite del provider»; il 402 non è riprovato (`req_503` nel corpo compreso). MS8 non parte se la somma
      workspace + quota DeepSeek supera il budget, se il saldo letto da `user/balance` supera la quota, senza la
      conferma dei passi, o con `month_headroom_eur` < budget + margine. Predefinito: un solo provider.
    - **Sforamento contabile:** `max_tokens` nella richiesta in uscita per `providers._anthropic`,
      `ProviderExecutor._anthropic` e `_openai_compatible`; N + 2 chiamate in parallelo a 1 centesimo dal tetto
      sforano al massimo Σ (tetto in uscita × prezzo in uscita) delle chiamate in volo. Dopo il giro 1, con 20% di
      sforamento che non lascia più `9 × C1_vero + revisore`, ci si ferma; un giro fuori dal `tetto_giorno` si rimanda;
      con l'opzione (a) un giro che entra nel picco non parte. Lo script non importa `Hub`, `Metered` né
      `cost_governor`.
28. **Git difeso e hook:** con Docker acceso uno script che scrive `.git/hooks/post-rewrite` fallisce (`.git` in sola
    lettura nel wrap); un hook piantato a mano in un clone non gira (`.git/hooks` vuoto alla creazione, `core.hooksPath`
    vuoto; su `git clone` reale non ci sono i `*.sample`). Un `filter.x.clean` (o `filter.x.process`, `merge.x.driver`,
    `diff.external`, `include.path`) in `.git/config` insieme a `.git/info/attributes` con `* filter=x`, o un
    `.gitattributes` cambiato, **non gira** a `add`, `merge`, `rebase`: `squad_git` non lancia git e la voce va in «Serve
    te» (lista bianca di `progetti-design.md:213-216`). Un `.git/config` con le sole chiavi ammesse passa.
29. **Privacy delle vie del contesto (P1):** con una spia sul provider finto, nessuna di queste richieste porta al
    provider un file o un testo sensibile: un artefatto o un estratto di `files.is_sensitive` nel contesto della tappa
    (`ContextBroker`); un passaggio del bus in copia con un esito lungo; una chat di squadra con elenchi di «Serve te»
    (la spia su `add_message` non vede mai un elenco nel filo `room:<id>`); un post di bacheca col contenuto di un file
    sensibile e una chiave finta `sk-...` (`board_block`, `context_builder.py:117`, scarta il testo libero; test in
    `tests/test_context_builder.py`: il post con `ref` ed esito passa, un `ref` di commit di 40 caratteri esadecimali
    arriva intatto, un `ref` fuori formato scarta il post). **Conoscenza e indice:** con un documento `.env` nella
    base di conoscenza e un simbolo in `.env` nell'indice del codice, il `system` di un turno di squadra non li contiene
    (filtro in `code_index.context_for` e `knowledge.context_for`; permessi `conoscenza` e `indice_codice` OFF sui
    fili di squadra, e nessuna chiamata all'embedder remoto dalla spia). Una variabile `*_API_KEY` finta nell'ambiente
    dell'host è assente dall'output di un test nel wrap. **Segreti in file con nome non sensibile:** una chiave finta
    `sk-...` in `config.py` letta con `leggi_file` non arriva alla spia (`redact` in `egress.outbound`).
## 15. Domande aperte per il capo

Solo decisioni sue. Le scelte tecniche (via git o Weave, archivio del grafo, stati dei figli) le fissa lo spec.


1. **Budget della prova di valore (MS8).** Sono 6 giri veri, dentro il tetto API di 10 € al mese
   (`docs/idee/quaderno.md:18`). Le cifre vengono dalla stima grezza della sez. 12 (9 × C1, revisore cieco compreso);
   la cifra esatta la ricalcola MS8 con `cost_governor.estimate`, e se a 10 tappe la stima supera il budget la prova si
   rimanda e si torna da te. **Il budget è un tetto duro unico:** limite del workspace Anthropic + credito DeepSeek
   dedicato ≤ budget; di predefinito tutto su un solo provider (sez. 12, «Tetto duro»). Il tetto di ogni giro è un
   valore della missione scritto da MS8, e `tetto_missione` non cambia. **Durante la prova le
   richieste a pagamento fuori dalla prova sono negate: chat, FIM, embedding remoti; le gratuite passano.**
   - (a) Fino a 6 €, `deepseek-flash` solo fuori picco, credito DeepSeek = 6 €: 10–14 tappe (≈ 4,0 € a 10 tappe, ≈ 5,5 €
     a 14). Si parte solo se nel mese restano almeno 8 €.
   - (b) Fino a 9 €, `deepseek-flash` a qualunque ora, credito DeepSeek = 9 €: 10 tappe (≈ 7,9 € in picco, ≈ 4,0 €
     fuori). Si parte solo se nel mese restano almeno 10 €.
   - **Con modelli Anthropic:** workspace dedicato con limite = budget − quota DeepSeek (predefinito, quota 0), chiave come
     unica chiave Anthropic del server; con Haiku 10 tappe costano ≈ 27 €, fuori da (a) e (b).
   - (c) 0 €, solo modelli locali, almeno 10 tappe: misura tempo e conflitti, non la qualità.
   **Tuoi passi:** sez. 12. Se il saldo DeepSeek è già sopra la quota scelta, MS8 non parte.

**Già deciso, non è una domanda:** chi approva i contratti a inizio lavoro. Li approva Carlo, perché fanno parte del
piano: «Carlo approva i piani di esecuzione (chiude la domanda aperta 2)» (`docs/idee/quaderno.md:23-24`). Il capo
vede solo i cambi che toccano lo spec approvato (sez. 5).


## Allegato: debiti preesistenti


Falle che esistono già con **una squadra sola** (repo `73dcfbb`). La spec non le promette. Le sistema una tappa futura, **«Spesa e privacy» (SP)**, fuori da questa spec. Una falla resta nella spec solo se le squadre la moltiplicano: allora l'ultima colonna dice come.

| # | Falla | File:riga | Correzione minima | Le squadre la moltiplicano? |
|---|---|---|---|---|
| D1 | Embedding remoti della query: dato (la query contiene codice) e spesa, fuori da `egress.outbound` e da `guard` | `hub.py:1601`, `:1606` → `embeddings.py:70` → `openai_embedder` `:142-147` (`httpx.post`); ripiego hash `:74-86` | `egress.outbound` e `redact` sulla query in `openai_embedder`; `task_id` nella `GovernorRequest` dell'embedding; con missione a tetto, ripiego sull'hash | Sì, in chiamate (un turno per agente): la spec spegne `conoscenza` e `indice_codice` sui fili di squadra (sez. 9, tabella), quindi la query non parte |
| D2 | `assistant_adapter` chiama `providers.run` senza `guard`, riserva né `settle` | `assistant_adapter.py:1182-1213` (costo scritto a `:1217-1233`) | Passare da `Metered` con `task_id` | No. Passo del capo: durante la prova niente Assistant Adapter a pagamento |
| D3 | `Metered(None)`, `request_for` che torna `None`, `_governor_check` che torna `""` con provider o modello vuoti; `claude-sonnet-5` di nascosto con modello vuoto | `cost_governor.py:585-587`, `:628-629`; `hub.py:638-640`; `providers.py:338` | Negare di default salvo `is_free` | Sì: con P5 attivo negano (sez. 12); il resto resta debito |
| D4 | Agenti DeepSeek di `Hub` senza `max_tokens` (chat, capo-squadra) | `providers.py:637-660` (`_openai_compat`) | `max_tokens` da `params.maxTokens` quando `provider == "deepseek"` (una riga) | Sì: in missione a tetto `Hub.run(who)` inietta `maxTokens` (sez. 12) |
| D5 | Vie senza id e fuori da missione: FIM, motori esterni, playground e uffici | `completion.py:99`, `:131`; `external_engines.py:118`, `:124`; `server.py:4443`, `:4445`, `:6326`, `:6330` | `task_id` esplicito o eccezione motivata nel test AST | Con P5 sono negate durante una missione a tetto |
| D6 | Altri processi che spendono (CLI, secondo server, script con `Metered`) non vedono il lucchetto né le riserve in volo | `cost_governor.py:341`, `:351-353` (`_guard_lock` per `id(store)`, `_OPEN` in memoria) | Lucchetto o riserve nello `Store` | No: la garanzia è il limite del provider |
| D7 | `custom` locale che fa da proxy a pagamento passa da `is_free` | `cost_governor.py:174`, `:283-295` | `is_free` solo con `is_local_url` e senza proxy | Chiusa per le squadre da `misurabile` (sez. 4 punto 6) |
| D8 | `baseUrl` personalizzato e `endpoints` sovrascrivibili mandano un provider ufficiale verso un servizio a consumo | `providers.py:357`, `:637`; `provider_executor.py:79-95` | Lista dei `baseUrl` ufficiali per provider | Chiusa per le squadre da `misurabile` e `ProviderExecutor._request`; per la chat resta |
| D9 | Riserva di `Hub` su errori non transitori (400 usage limits, 402) | `hub.py:1115` (`backup_for`), `:1201` | Non passare alla riserva su 402 e «usage limits» | Chiusa per le missioni a tetto (sez. 12) |
| D10 | 402 classificato `PROVIDER` e riprovato; i marcatori testuali vengono dopo TRANSIENT, RATE_LIMIT e TOOL | `retry_policy.py:44`, `:59-70` | `402` / `insufficient balance` / `usage limits` → `AUTHORIZATION` come primo controllo testuale | Sì: corretto in MS7 (la correzione vale per tutti) |
| D11 | La chiave del workspace non è verificabile dal codice; il provider può applicare il limite con ritardo non quantificato | n/d | Dichiarazione del capo in «Serve te» | Sì: dichiarata come passo del capo (sez. 12), non promessa |
| D12 | Compattazione e riassunto senza filo né `tokens_out` reale (usa 400) | `hub.py:771`; `mission.py:689-692`; `cost_governor.py:580` | `task_id` e `tokens_out` = `maxTokens` | Sì: corretti in MS7 (sez. 12) |

## Domande aperte (critica 12, voto 5/10)

HIGH (6):

1. **Dove:** 1-bis promessa 1; sez. 9 «PG0a ... copre già il terminale degli agenti (`hub.py:953`); con Docker spento `strict=True` solleva»; codice `hub.py:953`, `:924-935`. **Problema:** È falso: `Hub._terminal_for` chiama `sandbox.wrap(["sh"], cwd, interactive=True)` senza `strict`. Con Docker spento torna `None`, la shell parte sull'host e ogni comando passa solo dal gate `fuori_recinto` (`hub.py:924-935`). Vale lo stesso per gli agenti `terminal` in `enclosure.prepare` (`enclosure.py:371-382`). D8 si controlla solo alla partenza.
2. **Dove:** 1-bis promesse 1 e 2; sez. 9 «il piano non mette `terminal` negli `authorized_tools`»; `provider_executor.py:129-137`, `:140-141`; `agent_orchestrator.py:173-177`, `:252-254`; `execution_engine.py:148-152`. **Problema:** `_terminal_authorized` cerca con una regex il testo `AUTHORIZED TOOLS:\n- terminal` nel `task_prompt` e prende la prima occorrenza. Il blocco vero ha la forma `AUTHORIZED TOOLS: - x`, con lo spazio, quindi la regex non lo riconosce mai. `OBJECTIVE` viene prima, e il campo strutturato `authorized_tools` (`execution_engine.py:150`) non si legge. Il terminale quindi si accende solo se il testo dell'obiettivo contiene quella stringa. Poi `_run_terminal` apre `Terminal(cwd=RYZHUK_AGENT_WORKDIR)` sull'host, senza wrap e con una cwd comune a tutte le squadre.
3. **Dove:** 1-bis promessa 2 (meccanismo `NativeEditor.apply`); sez. 12 MS0 («`ProviderExecutor`»); `provider_executor.py:97-127`; `native_edit.py:238`; `agent_workspace.py:185`. **Problema:** Nessuna tappa scrive file nel clone. L'esecutore di MS0 è `ProviderExecutor.execute`, che restituisce solo testo: non ha un'azione di scrittura e il terminale è escluso. Oggi `NativeEditor` lo raggiungono solo `Mission._write_file` e `files`. `agent_workspace` non ha chiamanti in produzione. La spec non dice da dove passano le scritture delle squadre, né con quale radice (il clone).
4. **Dove:** 1-bis promessa 3; sez. 6 «copia GitHub (nostra): ogni squadra lavora nel suo worktree (`:329`)»; crit. 15 «su una copia GitHub finta crea un worktree»; `progetti-design.md:324-326`. **Problema:** La copia GitHub è un `clone --filter=blob:none` con tutta la storia (`progetti-design.md:324-326`). Un worktree condivide quel `.git`: ha la storia e fa il checkout dei `.env` tracciati, senza filtro né commit orfano. Il crit. 24 prova solo la cartella locale.
5. **Dove:** 1-bis promessa 4; tabella privacy sez. 9, righe «Codice letto...» e «Conoscenza e indice»; allegato D1 («la spec spegne `conoscenza` e `indice_codice` sui fili di squadra»); sez. 12, file di MS0 e MS5. **Problema:** I meccanismi della promessa 4 non sono in nessuna tappa. `hub.py:1599`, `:1604`, `code_index.py`, `knowledge.py`, `context_builder.py:117` (oggi `board_block` passa `post.text`, `:138-143`), `organization.py` e `agent_inbox.py` non sono nei file di MS0 né di MS5, e il crit. 29 non ha una tappa. Inoltre i permessi sono per agente (`permissions.py:706-719`, `params.permessi`), non per filo: l'«OFF sui fili di squadra» non ha un punto nel codice.
6. **Dove:** Controllo fisso privacy; tabella sez. 9, riga «Codice verso gli agenti esterni (CLI)». **Problema:** Il percorso non è verificato: `external_agent_driver.py` ed `ExternalAgentRun` non esistono nel repo (grep: nessun risultato). La via che esiste oggi per gli agenti `terminal` è `enclosure.prepare` (`enclosure.py:355-382`), con wrap non `strict` e ripiego sull'host. La tabella non la cita.

MED (4):
- MS0 (c): `require_shared_storage` sta in `durable.py:339`, non in `store.py:673-674`.
- Sez. 12: `Hub.run` non esiste; `run(who)` è interna a `Hub._provider_call` (`hub.py:1173`), `providers.run` è a `hub.py:1179`.
- Crit. 23 contraddice crit. 6 e sez. 9 (terminale di squadra acceso contro terminale escluso).
- Allegato D1: `openai_embedder` passa già da `Metered` (`embeddings.py:146`); manca il `task_id`.

LOW (4):
- Allegato D5: righe da correggere (`completion.py:134`; `server.py:4450`, `:4452`, `:6334`, `:6338`).
- Sez. 12 P4: numeri di riga da correggere (`store.py:863`, `:1158`; `hub.py:1509`, `:1358`; `mission.py:901`, `:942`).
- Sez. 9: riferimenti a `files.py:199-202`, `guardrails.py:21`, `project_files.read_for_model`.
- Sigle D1–D9 doppie (condizioni del divisore e debiti): rinominare i debiti in `DB1`–`DB12`.
