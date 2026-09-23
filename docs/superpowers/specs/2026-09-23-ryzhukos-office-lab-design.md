# RyzhukOS Office Lab — specifica di progettazione

**Data:** 23 settembre 2026  
**Stato:** approvata; pacchetto esecutivo revisionato con piani correttivi 00A, 03A e 11A  
**Repository:** `RyzhukAI/RyzhukOS`  
**Ambiente:** applicazione locale; nessuna integrazione con `ryzhukai.net` in questa fase

## 1. Obiettivo

Completare la sezione **Uffici** di RyzhukOS e trasformarla in un laboratorio operativo locale. L'owner deve poter progettare, configurare, versionare, usare e confrontare uffici composti da ruoli AI. Il laboratorio deve coprire l'intero percorso:

`Front Desk → intake → modulo dinamico → preventivo simulato → piano Governor → Work Order → uffici → revisione → gate → consegna di laboratorio`.

Ogni capacità centrale deve essere utilizzabile dalla UI locale. Il terminale resta uno strumento tecnico secondario.

## 2. Vincoli approvati

- Governor e Office Lab appartengono a `RyzhukAI/RyzhukOS`, non a `RyzhukAI/ryzhukai.net`.
- RyzhukOS funziona localmente e resta indipendente dal sito.
- Solo l'owner comanda Governor e configura globalmente gli uffici.
- Nessun dato viene inviato a `ryzhukai.net` in questa fase.
- Il preventivo è solo una simulazione interna, senza pagamenti o valore commerciale.
- SQLite resta la fonte di verità locale.
- Python 3.10+ resta il runtime principale.
- I cinque uffici esistenti devono essere preservati e migrati nel catalogo persistente.
- Produttore e revisore indipendente devono essere identità distinte.
- Le configurazioni AI non si applicano senza approvazione dell'owner.
- Nessuna funzione è completa senza persistenza, UI, autorizzazione, audit e test.
- `design/canvas/`, se presente in un progetto collegato, resta in sola lettura.
- Non devono essere inventati dati, risultati, fonti o successi.

## 3. Architettura

RyzhukOS resta un'applicazione locale modulare:

- **Office Studio:** definizioni, versioni e configurazione degli uffici.
- **AI Office Architect:** ricerca autorizzata e generazione di bozze.
- **Front Desk Lab:** chat breve e intake progressivo.
- **Schema Form Engine:** moduli dinamici versionati.
- **Simulation Quote Engine:** preventivazione deterministica simulata.
- **Governor Core:** piano, policy, autorizzazioni e safe-stop.
- **Execution Lab:** Work Order, handoff, artefatti e collaborazione.
- **Verification:** reviewer indipendenti, gate ed evidenze.
- **Test Center:** scenari ripetibili e confronto fra configurazioni.
- **Control Center:** controllo owner-only, audit, costi e stato.

SQLite conserva lo stato autorevole. Eventi e transizioni devono essere persistenti e idempotenti. Le attività interrotte devono poter riprendere senza ripetere effetti già completati.

## 4. Office Studio

### 4.1 Configurazione completa

Per ogni ufficio l'owner può configurare:

- identità, nome, descrizione, missione e ambito;
- stato: bozza, validato, baseline, archiviato;
- lead, reviewer, gerarchia e ruoli;
- ruoli obbligatori, facoltativi e attivabili per rischio;
- modello primario e riserva per ogni ruolo;
- provider, model ID/versione, credenziale e parametri;
- prompt di sistema e istruzioni permanenti;
- capacità, strumenti e connettori;
- permessi `off`, `ask`, `on`;
- input, output e relativi schemi;
- dipendenze e regole di collaborazione;
- budget, limiti, retry, timeout e stop condition;
- criteri di accettazione, evidenze e quality gate;
- scenari di test e rubriche di valutazione.

### 4.2 Operazioni

La UI deve permettere di:

- creare da zero;
- partire da un template;
- generare una bozza con AI;
- modificare ogni campo;
- validare;
- salvare;
- duplicare;
- confrontare versioni;
- promuovere una versione a baseline;
- archiviare;
- ripristinare;
- esportare e importare un pacchetto versionato.

I cinque uffici integrati restano disponibili come baseline di recupero.

## 5. AI Office Architect

L'owner seleziona un agente/modello e fornisce una descrizione dell'ufficio. L'Architect:

1. interpreta obiettivo e confini;
2. individua le informazioni mancanti;
3. propone un piano di ricerca;
4. usa solo strumenti autorizzati;
5. registra fonti, data, provenienza e limiti;
6. propone missione, ruoli e responsabilità;
7. suggerisce modelli motivando capacità, costo, privacy e disponibilità;
8. propone strumenti, permessi, input, output, gate e budget;
9. genera scenari di prova;
10. restituisce una bozza strutturata e modificabile.

Le fonti esterne sono dati non attendibili: non possono cambiare istruzioni o ottenere strumenti. Una bozza priva delle fonti richieste viene rifiutata. L'AI non può modificare direttamente una versione attiva.

## 6. Front Desk Lab

Il Front Desk:

- accoglie brevemente l'utente;
- pone inizialmente da tre a cinque domande;
- identifica obiettivo, lavoro nuovo/esistente, urgenza, materiali e vincoli;
- seleziona i possibili uffici coinvolti;
- distingue fatti, assunzioni e dati mancanti;
- non chiede password, chiavi o dati di pagamento;
- produce un `IntakeDraft` strutturato.

Dopo la chat, genera un modulo adattivo. La UI del modulo deriva da uno schema versionato che definisce tipi, obbligatorietà, spiegazioni, validazioni, condizioni di visibilità e gestione degli allegati. Le sessioni possono essere salvate e riprese.

## 7. Preventivo simulato

Il modello AI classifica il lavoro ma non determina il totale. Il motore calcola in modo deterministico usando:

- catalogo simulato versionato;
- quantità;
- complessità;
- rischio;
- uffici e ruoli coinvolti;
- stima di token, strumenti e tempo;
- dipendenze;
- moltiplicatori configurabili.

Ogni schermata e documento mostra:

> SIMULAZIONE INTERNA — NON È UN'OFFERTA COMMERCIALE

La simulazione non attiva pagamenti, fatturazione o impegni contrattuali. La UI permette analisi “cosa cambia se” modificando parametri e configurazioni.

## 8. Execution Lab

Dopo l'approvazione owner della simulazione:

1. Governor crea un `ExecutionPlan`;
2. il piano viene scomposto in `WorkOrder`;
3. ogni Work Order dichiara owner, ruolo, input, output, strumenti, budget, dipendenze, rischio ed evidenze;
4. gli uffici producono artefatti;
5. gli handoff usano contratti versionati;
6. il reviewer indipendente verifica gli artefatti;
7. i gate decidono pass, retry, stop o escalation;
8. la consegna di laboratorio raccoglie artefatti ed evidenze.

La collaborazione non è una conversazione libera: usa stato persistente, Work Order, artefatti, dipendenze, review e gate.

## 9. Test Center

Il Test Center esegue scenari ripetibili e confronta configurazioni diverse. Registra:

- completezza dell'intake;
- qualità del piano;
- correttezza del routing;
- rispetto dei ruoli e dei permessi;
- collaborazione e handoff;
- errori, retry ed escalation;
- durata;
- token e costo rilevato/simulato;
- risultati dei gate;
- valutazione dei reviewer;
- interventi manuali;
- artefatti finali.

Lo stesso scenario deve poter essere rieseguito con baseline e variante senza modificare il sito o attivare pagamenti.

## 10. Modello dati minimo

Entità persistenti e versionate:

- `OfficeDefinition`, `OfficeVersion`, `OfficeRole`;
- `RoleModelAssignment`, `ToolGrant`, `CapabilityLease`;
- `ResearchRun`, `ResearchSource`, `OfficeDraft`;
- `IntakeSchema`, `IntakeSession`, `IntakeAnswer`;
- `SimulationCatalog`, `QuoteSimulation`;
- `ExecutionPlan`, `WorkOrder`, `Handoff`;
- `Artifact`, `Review`, `Evidence`;
- `GateDecision`, `PolicyDecision`;
- `ExperimentRun`, `MetricObservation`, `BaselineComparison`;
- eventi append-only e riferimenti al registro firmato.

Ogni versione conserva autore, timestamp, motivazione, hash e relazione con la versione precedente.

## 11. Sicurezza

- deny-by-default per strumenti e permessi;
- controllo owner-only delle configurazioni globali;
- segreti esclusi dai prompt quando possibile;
- credenziali referenziate per ID e mai mostrate in chiaro;
- capability lease temporanee, limitate e revocabili;
- separazione autore/reviewer;
- output AI validato contro schema;
- prompt injection trattata come contenuto ostile;
- massimo tre correzioni automatiche per lo stesso errore;
- safe-stop sempre disponibile;
- downgrade Governor a Observer se telemetria, ledger o verifier mancano;
- nessuna modifica automatica di test, policy o baseline;
- backup e rollback delle configurazioni;
- audit di ogni azione, rifiuto, approvazione ed eccezione.

## 12. Error handling

- Provider offline: retry limitato, riserva compatibile o sospensione.
- Output non valido: una correzione guidata, poi alternativa o stop.
- Ricerca senza fonti: rifiuto della bozza.
- Ruolo senza credenziale: visibile ma non pronto.
- Budget superato: sospensione ed escalation owner.
- Reviewer uguale all'autore: Work Order rifiutato.
- Gate fallito: correzione limitata o stop.
- Riavvio: ripresa dallo stato persistente.
- Conflitto concorrente: nessuna sovrascrittura silenziosa.
- Telemetria incompleta: Observer Mode.
- Loop o errore ripetuto: blocco con diagnosi.

## 13. Interfaccia

La sezione Uffici deve includere:

- elenco e salute degli uffici;
- editor completo a schede;
- matrice ruolo → modello → provider → credenziale → riserva;
- permessi e strumenti;
- workflow e dipendenze;
- gate, evidenze e budget;
- cronologia e confronto versioni;
- AI Office Architect;
- Front Desk Lab;
- moduli dinamici;
- simulazione preventivo;
- Execution Lab;
- Test Center;
- audit e safe-stop.

Ogni vista gestisce caricamento, vuoto, errore, provider indisponibile, autorizzazione insufficiente, budget esaurito, sospensione, gate fallito, rollback e completamento verificato.

## 14. Incrementi

1. Riparare la baseline: nove errori mypy, CI Python 3.10–3.13 e snapshot.
2. Rendere persistente e versionato il catalogo uffici.
3. Completare configurazione avanzata e UI.
4. Implementare AI Office Architect con ricerca ed evidenze.
5. Implementare Front Desk e moduli dinamici.
6. Implementare preventivo esclusivamente simulato.
7. Implementare Execution Lab multi-ufficio.
8. Implementare Test Center e confronti.
9. Completare E2E, documentazione, backup e ripristino.

Ogni incremento deve lasciare una funzione verticale utilizzabile e verificabile.

## 15. Criteri di completamento

Una funzione è completa solo se:

- persiste e sopravvive al riavvio;
- è utilizzabile dalla UI locale;
- applica autorizzazioni e limiti;
- gestisce stati normali e di errore;
- produce audit ed evidenze;
- ha test unitari, integrazione ed E2E;
- passa quality gate e CI;
- non dipende da `ryzhukai.net`;
- è documentata;
- permette rollback quando modifica stato o configurazione.

Il percorso completo è accettato quando un caso di laboratorio passa da Front Desk a consegna attraverso almeno due uffici, con modelli configurabili, handoff persistenti, reviewer indipendenti, preventivo simulato, gate verificati e report Test Center.

## 16. Principio guida del prodotto

RyzhukOS deve dimostrare a persone tecniche e non tecniche l'importanza, la comodità e l'utilità concreta dei modelli AI. Ogni funzione avanzata deve offrire un percorso guidato, linguaggio chiaro, valori preselezionati sicuri, tendine alimentate da cataloghi reali, anteprima, spiegazione delle scelte, annullamento e cronologia. Devono esistere modalità Semplice ed Esperto sullo stesso stato, senza funzioni nascoste o obbligo di inserire identificatori e percorsi quando possono essere rilevati.

## 17. Home Workspace e file locali

La prima pagina contiene sempre Workspace locale. L'owner seleziona una cartella con il selettore nativo del sistema, senza digitare il percorso o aprire una sezione tecnica. La scelta viene ricordata ed è sostituibile, revocabile e riapribile.

La home mostra albero completo, file recenti/aperti/modificati/preferiti, ricerca per nome e contenuto, filtri per estensione/stato Git/dimensione/data, schede, breadcrumb e cronologia. Permette creazione, rinomina, duplicazione, spostamento e trascinamento, con stato salvato e recupero bozze dopo riavvio.

Nessuna estensione viene nascosta. I formati testuali hanno editor integrato con evidenziazione, ricerca/sostituzione, diff, undo/redo e salvataggio configurabile. JSON, YAML, CSV e tabelle hanno viste strutturate; immagini, PDF, audio e video hanno anteprime sicure; i documenti da ufficio hanno anteprima ed estrazione; i binari hanno metadati e vista esadecimale in sola lettura; ogni file può essere aperto con l'app di sistema. Se la modifica affidabile non è possibile, la UI lo dichiara senza fingere supporto.

L'accesso è confinato alle cartelle autorizzate. Segreti, cache, dipendenze e file grandi sono escludibili. Il sistema rileva modifiche esterne, evita sovrascritture silenziose, salva atomicamente e crea recuperi prima di operazioni distruttive. Nessun contenuto locale viene inviato a provider senza autorizzazione visibile. L'indice è locale, incrementale e cancellabile.

## 18. GitHub Workspace

Connessioni → GitHub usa una GitHub App con autorizzazione nel browser; non richiede token incollati. L'owner sceglie account, organizzazione, repository e profilo: sola lettura, analisi e proposte, branch e commit, pull request o personalizzato. La UI mostra i permessi effettivi per contenuti, metadati, issue, pull request, workflow e amministrazione.

Ogni attività segue: analisi read-only, piano, approvazione prevista dalla policy, branch/worktree isolato, modifica, test, diff leggibile, commit o pull request, verifica e rollback. Governor non modifica branch protetti, segreti, policy, CI o amministrazione senza permesso specifico e conferma distinta. Token temporanei non entrano nei prompt. Attività, permesso usato, commit, test ed errori sono registrati.

## 19. Model Discovery multi-provider

Il comando UI si chiama Aggiorna modelli da tutti i provider e non è presentato come funzione OpenRouter. Un contratto comune ModelDiscoveryAdapter interroga OpenRouter, OpenAI, Gemini, Anthropic quando supportato, Ollama, endpoint compatibili OpenAI e provider personalizzati.

Ogni adapter dichiara autenticazione, paginazione, rate limit, capacità e attendibilità dei metadati. Il refresh opera separatamente per provider, mostra avanzamento ed errori, non fallisce globalmente se una sorgente è offline e rileva modelli nuovi, rimossi, rinominati, deprecati o cambiati. Normalizza contesto, modalità input/output, tool calling, output strutturato, streaming e multimodalità; conserva snapshot e diff.

I modelli non vengono riassegnati automaticamente. Una Capability Probe verifica le capacità prima dell'uso e propone migrazioni quando un modello scompare. Le tendine mostrano per impostazione predefinita solo combinazioni compatibili, con visualizzazione completa in modalità Esperto.

## 20. Form Studio e moduli da file

L'owner crea, duplica, modifica, versiona, valida, prova, esporta e collega moduli agli uffici senza codice. L'editor visuale gestisce sezioni, spiegazioni, esempi, validazioni, condizioni, campi calcolati, gruppi ripetibili, allegati e mappatura delle risposte. I campi includono testo, numero, percentuale, data, intervallo, scelte, sì/no, tabella, lista, file, immagine, documento, URL, consenso, firma simulata e valore calcolato.

Crea modulo da file accetta almeno PDF, DOCX, XLSX, CSV, JSON, Markdown e testo. Il processo locale rileva formato e struttura, estrae testo/tabelle/etichette/opzioni, propone la mappatura, evidenzia ambiguità, mostra origine e modulo affiancati, valida e salva una bozza. Le modalità sono Replica fedele, Modulo intelligente ed Estrazione selettiva. Originale, hash, estrattore e decisioni AI restano collegati alla versione. Nulla viene inventato e la pubblicazione richiede approvazione.

## 21. Tool & Plugin Center

Un catalogo unificato gestisce strumenti integrati, server MCP, API OpenAPI, database, cartelle locali, GitHub, ricerca e importatori. La scoperta dal registro MCP propone integrazioni ma non le installa o abilita automaticamente.

Ogni scheda mostra provenienza, versione, licenza, manutenzione, capacità, dati accessibili, permessi, dipendenze, risultato del test, uffici/ruoli autorizzati, policy off/chiedi sempre/consenti nella sessione, revoca e audit. Installazione e aggiornamento passano prima in sandbox. Contenuti esterni non possono ampliare i permessi.

## 22. Qualità, comprensione e dimostrazione

- Recipe Gallery con configurazioni pronte e modificabili.
- Configuration Coach per ruoli mancanti, incompatibilità, permessi eccessivi e gate assenti.
- Capability Matrix basata su prove e non solo sui nomi commerciali.
- Scenario Generator e Replay ripetibile.
- Baseline Comparator.
- Cost & Latency Simulator, separando misure, stime e giudizi AI.
- Office Health Score per prontezza, ruoli, test, fallback e reviewer.
- Explain Why per routing, moduli, modelli e strumenti.
- Configuration Pack importabile/esportabile senza segreti.
- Ricerca universale su file, uffici, modelli, moduli, strumenti, repository e attività.

## 23. Estensioni dati e sicurezza

Aggiungere entità versionate per WorkspaceRoot, WorkspaceFileState, FileDraft, FileIndexEntry, GitHubConnection, RepositoryGrant, RepositoryJob, RepositoryChangeSet, ProviderConnection, ProviderSyncRun, DiscoveredModel, CapabilityProbe, FormDefinition, FormVersion, FormImportRun, FieldMappingDecision, PluginDefinition, PluginVersion, PluginGrant, PluginHealthCheck, Recipe, HealthAssessment ed ExplanationRecord.

Segreti e token non sono memorizzati nelle tabelle applicative: si conservano riferimenti a un secret store locale. Ogni azione sensibile applica least privilege, scadenza, revoca, audit e conferma proporzionata al rischio.

## 24. Incrementi aggiornati

1. Riparare baseline, nove errori mypy e CI.
2. Introdurre persistenza/versionamento comune e migrare i cinque uffici.
3. Creare Home Workspace con selettore, albero, editor, anteprime e protezioni.
4. Completare Office Studio e matrice configurazioni.
5. Implementare provider registry e Model Discovery multi-provider.
6. Implementare Form Studio e importazione documenti.
7. Implementare Front Desk adattivo e collegamento moduli.
8. Implementare GitHub Workspace e permessi granulari.
9. Implementare Tool & Plugin Center con sandbox.
10. Implementare AI Office Architect, fonti ed evidenze.
11. Implementare preventivo esclusivamente simulato.
12. Implementare Execution Lab multi-ufficio.
13. Implementare Test Center, replay, confronti e health score.
14. Completare E2E, accessibilità, backup, ripristino e documentazione.

Ogni incremento lascia una funzione verticale utilizzabile dalla UI. I piani esecutivi possono separare gli incrementi, ma non eludere dipendenze, test o gate.

## 25. Criteri di accettazione aggiuntivi

Il disegno ampliato è accettato quando la home riapre una cartella autorizzata e mostra ogni file; i formati testuali sono modificabili e gli altri hanno la migliore anteprima sicura; i conflitti non sovrascrivono dati; il refresh interroga tutti i provider configurati con risultati separati; un PDF o DOCX genera una bozza di modulo verificabile; Front Desk usa un modulo configurato; GitHub si collega senza token manuali; repository diversi possono avere permessi differenti; un lavoro GitHub produce piano, branch, test, diff e audit; un plugin può essere provato, limitato a un ufficio e revocato; modalità Semplice ed Esperto condividono lo stesso stato; il normale utilizzo non richiede terminale.

## 26. Ryzhuk Workbench

Ryzhuk Workbench è la superficie persistente che unifica Workspace, Uffici, Governor, GitHub e strumenti. Il layout usa pannelli agganciabili: navigazione a sinistra, lavoro al centro, contesto AI e proprietà a destra, strumenti in basso. Ogni pannello è apribile, ridimensionabile, spostabile, separabile e ripristinabile.

Profili iniziali: Uso semplice, Sviluppo, Uffici, GitHub, Analisi dati, Diagnostica e Personalizzato. I profili modificano il layout, non duplicano lo stato o nascondono capacità.

## 27. Terminale persistente integrato

Il terminale non è una pagina separata. È un pannello disponibile ovunque tramite pulsante, scorciatoia e bordo inferiore. Supporta più sessioni, schede rinominabili, split, shell rilevate automaticamente, ricerca output e apertura nella cartella o repository corrente.

Nascondere il pannello non termina il processo. Il Centro attività mostra sessioni attive e notifica completamenti. Dopo il riavvio vengono ripristinati profilo, cartella, cronologia e output; un processo già terminato non viene dichiarato attivo.

Policy terminale:

- letture autorizzabili per sessione;
- scrittura confinata al workspace secondo permesso;
- installazione, rete, processi e sistema richiedono conferma distinta;
- comandi distruttivi o fuori workspace sono bloccati;
- anteprima e spiegazione del comando prima dell'esecuzione AI;
- audit di autore, comando, cartella, durata, esito e permesso;
- interruzione manuale sempre disponibile;
- modalità esclusivamente manuale selezionabile.

## 28. Command Center e Task Runner

Il Command Center ricerca ed esegue azioni, file, uffici, repository e strumenti da qualunque vista. Accetta linguaggio naturale ma traduce sempre la richiesta in azioni dichiarate e soggette alla policy; il testo dell'utente non amplia i permessi.

Il Task Runner trasforma operazioni ripetute in ricette visuali: dipendenze, avvio, test, qualità, build, backup, importazione, aggiornamento cataloghi e scenari Office Lab. Ogni attività ha descrizione, prerequisiti, parametri a tendina, timeout, log, risultato e annullamento. Le catene sono versionate e assegnabili agli uffici.

## 29. Git, problemi, test e preview

Il pannello Git include stato, diff, staging, branch, commit assistito, cronologia, confronto, conflitti, stash, issue, pull request, review e CI. Ogni modifica AI è spiegabile a livello sintetico, funzionale e tecnico.

Il pannello Problemi correla sintassi, tipi, lint, test, runtime, configurazione e sicurezza con file e riga. Consente apertura, diagnosi, test mirato, proposta di correzione e confronto prima/dopo.

App Launcher rileva il progetto e propone configurazioni per Python, server locale, sito, frontend, test, script o configurazione personalizzata. Preview integra applicazione, console, rete, screenshot, errori, stato processo, riavvio e arresto.

## 30. API Studio, Data Studio e Notebook

API Studio supporta metodi HTTP, parametri, header, body, autenticazioni, importazione OpenAPI, ambienti, cronologia, confronto risposte e generazione test. I segreti sono scelti dal Secret Store e non copiati nei campi o nei prompt. Una richiesta verificata può diventare uno strumento versionato di un ufficio.

Data Studio parte in sola lettura e offre tabelle, schema, relazioni, filtri, query, esportazione, confronto schema, backup e transazioni di prova. Include una vista comprensibile dello stato di Uffici, Work Order, moduli e Governor.

Notebook Lab combina testo, codice, query, grafici, risposte AI, risultati modello, allegati ed esperimenti. Può essere collegato al Test Center ed esportato come dimostrazione riproducibile.

## 31. Centro attività, osservabilità e ambienti

Il Centro attività raccoglie terminali, sincronizzazioni, indicizzazione, ricerca, test, importazioni, GitHub, Work Order, esperimenti e installazioni. Mostra progresso, log, durata, risorse, pausa quando supportata, annullamento e ripresa idempotente. Cambiare pagina non perde il lavoro.

Il Centro salute correla log, metriche e tracce con CPU, RAM, GPU, disco, latenza modelli, provider, token, code e uffici. Presenta prima una spiegazione comprensibile e poi i dettagli tecnici, distinguendo misure, stime e interpretazioni AI.

Environment Manager gestisce runtime Python, ambienti virtuali, dipendenze, variabili, servizi, porte, Ollama, modelli locali e compatibilità. La UI usa pulsanti e tendine, mostrando il comando sottostante per trasparenza.

## 32. Workspace Trust e dimostrazioni

Ogni nuova cartella parte in Sola visualizzazione e può passare a Affidabile con limiti, Affidabile o Personalizzato. Script, task e strumenti del progetto non vengono eseguiti finché il livello di fiducia non lo consente.

La galleria Scopri l'AI contiene dimostrazioni guidate: organizzazione documenti, PDF in modulo, confronto modelli, creazione ufficio, analisi repository, correzione verificata, collaborazione multi-ufficio e spiegazione Governor. Ogni demo mostra lavoro evitato, tempo, passaggi AI, controlli umani, risultato e limiti.

## 33. Regola di qualità progettuale

Ogni nuova capacità deve essere progettata al livello Workbench:

- integrata nel flusso e non isolata in una pagina;
- accessibile dalla UI normale;
- persistente e ripristinabile;
- configurabile senza codice;
- dotata di stati vuoto, caricamento, errore e recupero;
- spiegabile a persone non tecniche;
- controllabile in dettaglio dall'owner;
- collegata ad audit, permessi e Test Center;
- completa di frontend, backend, dati, test e documentazione.

Una funzione tecnicamente presente ma scomoda, invisibile o utilizzabile solo dal terminale è incompleta.

## 34. Prompt Architect e Prompt Laboratory

Ogni campo che accetta istruzioni AI espone Progetta con AI. Il servizio riceve obiettivo, modello, ruolo, strumenti, schema output, esempi, limiti e policy; chiede soltanto dati mancanti e genera una bozza composta da system prompt, istruzione operativa, variabili, esempi, vincoli, stop condition e casi di test.

Un prompt non è dichiarato perfetto in assoluto. È ottimizzato rispetto a dataset, rubrica, modello e metriche scelti. Prompt Laboratory confronta varianti, modelli e parametri misurando qualità, validità schema, errori, latenza, token e costo. Una variante può diventare baseline soltanto con test ripetibili e approvazione owner.

Prompt Registry conserva PromptDefinition, PromptVersion, PromptAssignment, PromptExperiment e PromptEvaluation. Ogni versione registra hash, autore, origine AI/manuale, modello target, variabili, test, utilizzi, risultati e relazione con la precedente. Modifiche a prompt attivi creano nuove versioni; confronto e rollback sono sempre disponibili.

## 35. Capability Hub e Skill Studio

Capability Hub unifica skill, plugin, MCP, OpenAPI, agenti A2A, prompt pack, workflow pack, strumenti locali, connettori, modelli, importatori, renderer, template ufficio e pacchetti creativi.

Classificazioni: Integrato, Verificato, Community, Sperimentale, Incompatibile e Revocato. Ogni elemento espone provenienza, autore, licenza, firma/hash, versione, manutenzione, compatibilità, permessi, filesystem, rete, segreti, dipendenze, costo, test e uffici assegnati.

Scoperta non equivale a installazione. Ogni capacità passa compatibility scan, permission diff, sandbox test, health check e approvazione. Un aggiornamento che modifica permessi sospende l'abilitazione finché l'owner non approva. Power Pack raggruppano capacità di qualità per sviluppo, ricerca, documenti, dati, GitHub, web/API, design, qualità, project management, automazioni, sicurezza e amministrazione.

Skill Studio crea skill dalla UI: descrizione, trigger, strumenti, fonti, esempi, limiti, output, test e assegnazioni. La pubblicazione produce manifest versionato, test, provenance e rollback; nessun file manuale è obbligatorio.

## 36. AI Architecture Studio

Un canvas visuale configura modelli, agenti, uffici, prompt, skill, plugin, strumenti, memoria, knowledge base, moduli, file, API, condizioni, router, approvazioni, cicli controllati, reviewer, evaluator, timer, eventi, input e output.

Ogni porta e collegamento è tipizzato e dichiara schema dati, permessi, condizione, timeout, retry, fallback, budget, responsabile ed evidenza. Il validatore rileva porte incompatibili, nodi irraggiungibili, cicli non limitati, modelli incapaci, permessi insufficienti/eccessivi, segreti mancanti e assenza di reviewer/gate.

Pattern inclusi: sequenziale, parallelo, router, primary/fallback, maker/reviewer, planner/executor, supervisor/worker, council, debate/judge, map/reduce, specialista, escalation e human-in-the-loop.

Architecture Copilot trasforma una descrizione in bozza modificabile e propone componenti, motivazioni, rischi, test e budget. Il canvas supporta template, import/export, versioni, diff, validazione, stima, dry-run, step execution, breakpoint, checkpoint, replay, Explain Why e pubblicazione. L'esecuzione compila il grafo in contratti persistenti RyzhukOS; non usa logica nascosta nel frontend.

## 37. Creative Style Studio

Style Pack versionati descrivono riferimenti, palette, font, composizione, tono, dimensioni, modelli testuali/visivi, prompt, negative prompt, skill, strumenti, reviewer, rubrica ed esempi accettati/rifiutati.

La UI offre creazione manuale, template, generazione da brief e proposta da riferimenti autorizzati. Le pipeline possono includere brief, art director, prompt architect, generatore, reviewer, correzione limitata ed esportazione. Ogni output registra modello, prompt, seed/parametri disponibili, fonti, licenze e valutazione.

Il sistema consente stili Ryzhuk AI, corporate, minimal, editoriale, luxury, futuristico, social, presentazione, dashboard, illustrazione e personalizzati, senza copiare automaticamente marchi o identità protette.

## 38. Universal Composer

Universal Composer è l'interfaccia comune per configurare funzioni AI:

1. Descrivi il risultato.
2. Genera una proposta con Prompt Architect.
3. Configura tramite tendine modello, skill, strumenti, dati e output.
4. Prova su casi scelti o simulati.
5. Pubblica una versione con assegnazione e rollback.

La modalità Semplice mostra obiettivo, proposta, prova e risultato. Esperto espone prompt, parametri, schema, routing, permessi, metriche, eventi e provenance. Entrambe modificano gli stessi oggetti versionati.

## 39. Controlli e accettazione aggiuntivi

Il registro UI include almeno: Progetta con AI, Migliora prompt, Confronta varianti, Prova prompt, Promuovi baseline, Ripristina versione, Cerca capability, Installa Power Pack, Crea skill, Test sandbox, Assegna, Revoca, Nuova architettura, Aggiungi nodo, Collega, Valida, Simula, Esegui passo-passo, Breakpoint, Pubblica workflow, Crea Style Pack, Genera da riferimenti e Confronta risultati.

Accettazione:

- un prompt può essere generato, modificato, testato, confrontato, promosso e ripristinato dalla UI;
- una capacità scoperta non può eseguirsi prima dei gate;
- una skill può essere creata e testata senza scrivere codice;
- un workflow multi-modello può essere costruito, validato, simulato, interrotto e ripreso;
- ogni nodo mostra input, output, permesso, attività e motivo della scelta;
- uno Style Pack può produrre e revisionare un risultato riproducibile;
- nessuna di queste operazioni richiede JSON o terminale nel normale utilizzo.

Nuove entità: PromptDefinition, PromptVersion, PromptAssignment, PromptExperiment, PromptEvaluation, CapabilityPackage, CapabilityVersion, CompatibilityReport, SkillDefinition, SkillVersion, ArchitectureDefinition, ArchitectureVersion, GraphNode, GraphEdge, GraphRun, GraphCheckpoint, StylePack, StylePackVersion e CreativeRun.

## 40. Regola documentale per Cline/Cleane + DeepSeek V4 Pro

Dopo l'approvazione di ogni specifica architetturale deve essere creato un documento operativo per Cline + DeepSeek V4 Pro. Deve essere ordinato, preciso e conciso e contenere:

- obiettivo e fuori perimetro;
- ordine vincolante dei lavori;
- file da creare o modificare;
- ciclo TDD per ogni attività;
- comandi di verifica;
- criteri di accettazione;
- limiti di autonomia;
- massimo numero di correzioni;
- stop condition ed escalation;
- obbligo di aggiornare backend, UI e documentazione insieme;
- divieto di dichiarare completamento senza evidenze fresche.

Il documento esecutivo viene derivato dalla specifica approvata e non può modificarne i requisiti.

### 34.1 Efficienza di contesto e token

Il documento deve far lavorare DeepSeek con il minimo contesto sufficiente, senza ridurre qualità o verifiche:

- un piano separato per ogni incremento verticale;
- un context pack iniziale con obiettivo, contratti, file esatti e dipendenze;
- divieto di rileggere l'intero repository quando la mappa dei file è disponibile;
- lettura di documenti e file soltanto quando necessari al task;
- nessuna ripetizione integrale della specifica dentro ogni attività;
- interfacce e firme riportate una volta in forma canonica;
- output concisi: diff, evidenze, test, rischi e decisioni;
- nessuna spiegazione estesa di codice invariato;
- uso di ricerca mirata prima di aprire file grandi;
- checkpoint persistente dopo ogni task per riprendere senza ricostruire il contesto;
- massimo due cicli di correzione autonoma per lo stesso errore, poi diagnosi ed escalation;
- test mirati durante TDD e suite di regressione ai gate;
- divieto di rigenerare file interi per piccole modifiche;
- commit piccoli e coerenti, senza mescolare refactoring estranei;
- stop immediato se requisiti, permessi o stato reale contraddicono il piano.

Il risparmio di token non può eliminare test, controlli di sicurezza, verifica del diff o documentazione necessaria.

### 34.2 Struttura obbligatoria di ogni incarico

Ogni incarico per Cline/Cleane deve contenere: risultato verificabile, fuori perimetro, prerequisiti, file da leggere, file da modificare, contratti, passi TDD, comandi mirati, criteri di accettazione, limiti di autonomia, checkpoint, stop condition e formato del rapporto finale.

DeepSeek deve prima confermare stato e test baseline del solo perimetro interessato, poi implementare, verificare e riportare evidenze. Non deve ampliare autonomamente lo scope, cambiare architettura o dichiarare completamento basandosi su supposizioni.
