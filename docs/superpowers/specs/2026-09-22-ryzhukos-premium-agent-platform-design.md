# RyzhukOS Premium Agent Platform — Specifica architetturale

**Stato:** pronto per revisione del proprietario  
**Proprietario:** Volodymyr Ryzhuk  
**Data:** 22 settembre 2026  
**Repository:** `RyzhukAI/RyzhukOS`  
**Branch di specifica:** `codex/ryzhukos-premium-architecture-spec`

## 1. Visione

RyzhukOS diventa il sistema operativo aziendale AI interno di RyzhukAI: una piattaforma multi-provider che trasforma un obiettivo umano in lavoro pianificato, eseguito, verificato e tracciabile da quattro uffici specializzati:

1. Sviluppo Web;
2. Design e Grafica;
3. Strategia Digitale;
4. Copywriting e Contenuti.

La Gestione Progetti non è un quinto ufficio: è una funzione trasversale della Direzione. La futura area visibile **Strumenti** resta separata dagli uffici e ospiterà capacità utilizzabili direttamente dall'utente.

RyzhukOS deve essere usato immediatamente per completare `RyzhukAI/ryzhukai.net`, così ogni decisione viene verificata su un progetto reale. La stessa architettura potrà poi alimentare l'automazione commerciale di RyzhukAI.net senza riscrivere ruoli, contratti e workflow.

Il **RyzhukOS Governor** è l'AI CTO interno: osserva il sistema, individua problemi e opportunità, ricerca soluzioni, progetta esperimenti, coordina gli uffici e promuove soltanto miglioramenti dimostrati. La sua autonomia è graduata e non può aggirare policy, verificatori indipendenti, ledger, approvazioni o kill switch.

## 2. Risultati richiesti

Il sistema è accettabile quando:

- riprende un progetto dopo arresti o errori senza perdere stato;
- mostra chi ha deciso, quale modello ha lavorato, quali strumenti ha usato e quanto è costato;
- impedisce a un agente di superare permessi, budget o confini del progetto;
- separa autore, reviewer, security auditor e release authority;
- produce artefatti versionati con prove, test e provenienza;
- seleziona i modelli in base a eval, capacità, rischio, costo e disponibilità;
- funziona senza chiavi API installate e abilita i provider solo dopo configurazione esplicita;
- permette collaborazione cross-office tramite Work Order tipizzati;
- riduce costi senza abbassare i gate di qualità;
- migliora progressivamente il proprio funzionamento mediante ricerca aperta, esperimenti isolati, verifica indipendente e rollback;
- non usa chat, prompt o memoria del modello come fonte autorevole dello stato.

## 3. Fuori ambito iniziale

- Backend commerciale multi-tenant completo di RyzhukAI.net.
- Marketplace pubblico di plugin o agenti.
- Autonomia di pubblicazione irreversibile senza approvazione umana.
- Uso di sessioni browser consumer come backend SaaS.
- Installazione indiscriminata di ogni plugin disponibile.
- Migrazione immediata a microservizi o Kubernetes.

## 4. Strategia di evoluzione

RyzhukOS possiede già provider, router, missioni, permessi, memoria, ledger, workflow, sandbox, MCP, A2A, eval e interfacce. Queste capacità vengono preservate dietro contratti versionati.

La strategia è **strangler evolution**:

1. introdurre nuovi contratti accanto alle API esistenti;
2. adattare i flussi attuali ai contratti;
3. spostare progressivamente le responsabilità fuori dai moduli accentrati;
4. mantenere compatibilità con CLI, desktop e API;
5. rimuovere percorsi legacy soltanto dopo parità funzionale, migrazione dati e test di replay.

Non è prevista una riscrittura totale.

## 5. Architettura a nove piani

### 5.1 Experience & Governance Plane

Contiene Front Desk conversazionale, intake adattivo, Control Center, portafoglio progetti, approvazioni, spiegazioni, costi, rischi e SLA. L'utente vede sempre il modello effettivo, non soltanto l'alias di routing.

### 5.2 Direction Plane

Trasforma obiettivi in Project Brief, Work Order, dipendenze, budget, rischio e criteri di accettazione. Ospita il Governor Director, che può aprire missioni di miglioramento ma non possiede shell, credenziali, deploy o scrittura diretta sui repository.

### 5.3 Durable Workflow Plane

Gestisce macchine a stati durevoli, code, priorità, checkpoint, retry, compensazioni, timeout e recupero. La prima implementazione estende il workflow engine esistente dietro un'interfaccia; Temporal resta un adapter cloud opzionale, non una dipendenza obbligatoria della versione locale.

### 5.4 Office Mesh

Ogni ufficio è un bounded context con ruoli, prompt, strumenti, memoria e policy propri. La collaborazione passa soltanto attraverso Work Order versionati. Un ufficio non legge automaticamente memoria, file o segreti di un altro.

### 5.5 Agent & Model Plane

Contiene Capability Registry, Agent Template Registry, Model Registry, router, ensemble selettivi, fallback, circuit breaker, cache e budget. Un ruolo è una specifica versionata; un agente è un'istanza temporanea di quel ruolo.

### 5.6 Tool & Execution Plane

Contiene MCP Gateway, Tool Registry, worker locali/cloud, worktree per task, sandbox e quote. Ogni esecuzione riceve capacità temporanee e minime.

### 5.7 Knowledge & Evidence Plane

Contiene Project Graph, memorie separate, fonti, Artifact Registry, Evidence Store e ledger append-only. Distingue fatti verificati, inferenze, bozze e contenuti non attendibili.

### 5.8 Trust & Policy Plane

Contiene identità, autorizzazione contestuale, Policy-as-Code, Vault/keystore, consenso, DLP, separazione dei poteri, supply-chain policy e kill switch.

### 5.9 Quality & Operations Plane

Contiene test, eval, reviewer indipendenti, red team, telemetria, cost accounting, SLO, drift detection, canary, rollback e Outcome Monitor del Governor.

## 6. Struttura aziendale

### 6.1 Direzione

- **Portfolio Director:** priorità, allocazione budget, conflitti tra progetti.
- **Solution Architect:** architettura e dipendenze cross-office.
- **Project Governor:** piano, stati, SLA, escalation e blocchi.
- **Risk Officer:** rischio, privacy, sicurezza e necessità di approvazione.
- **Release Authority:** verifica evidenze e autorizza promozioni; non produce l'artefatto.

### 6.2 Sviluppo Web

- Web Office Lead;
- Solution Architect;
- Frontend/UI Engineer;
- Backend & Systems Engineer;
- Integration/API Engineer;
- E-commerce & Payments Specialist;
- DevOps/Platform Engineer;
- SDET/QA Engineer;
- AppSec Engineer;
- Performance/Core Web Vitals Specialist;
- Accessibility Specialist;
- Migration Specialist;
- Independent Code Reviewer.

### 6.3 Design e Grafica

- Creative/Design Director;
- UX Researcher;
- Information Architect;
- Product Designer;
- Design System Engineer;
- Visual/Brand Designer;
- Motion Designer;
- Image Production Specialist;
- Design Accessibility Reviewer;
- Independent Visual QA Reviewer.

### 6.4 Strategia Digitale

- Strategy Director;
- Market & Competitor Researcher;
- Positioning/Offer Strategist;
- Technical SEO Specialist;
- Content SEO Specialist;
- Analytics & Measurement Specialist;
- CRO Specialist;
- Growth Experiment Designer;
- Privacy/Consent Analyst;
- Independent Strategy Reviewer.

### 6.5 Copywriting e Contenuti

- Content Director;
- Content Strategist;
- UX Writer;
- Conversion Copywriter;
- SEO Writer;
- Technical Writer;
- Editor;
- Fact Checker;
- Localization Specialist;
- Independent Editorial Reviewer.

Gli specialisti sono istanziati solo quando il piano li richiede. Non esiste una squadra completa permanentemente attiva.

### 6.6 RyzhukOS Governor

Il Governor è una funzione trasversale della Direzione, non un quinto ufficio e non un agente onnipotente. È composto da ruoli separati:

- **Governor Director / AI CTO:** comprende lo stato generale, assegna priorità e apre missioni di miglioramento;
- **System Observer:** correla telemetria, errori, costi, latenza, fallback, qualità, eval e feedback;
- **Research Scout:** cerca liberamente documentazione, paper, repository, community, marketplace, strumenti, plugin, modelli e configurazioni;
- **Improvement Architect:** produce una proposta con alternative, impatti, rischio, costo, test, migrazione e rollback;
- **Experiment Manager:** esegue confronti riproducibili in sandbox, replay e canary;
- **Independent Verifier:** usa una famiglia o un provider diverso dall'autore e tenta di smentire la proposta;
- **Change Controller:** applica soltanto modifiche autorizzate dalla classe di autonomia;
- **Outcome Monitor:** misura l'effetto reale e conferma, sospende o annulla la modifica.

Il Director non implementa direttamente le modifiche: genera Work Order per gli uffici competenti. Autore, verifier e Release Authority restano identità distinte.

## 7. Contratti di dominio

### 7.1 WorkOrder

Campi obbligatori:

- `id`, `schema_version`, `project_id`, `parent_id`;
- `requesting_office`, `owning_office`, `responsible_role`;
- `objective`, `inputs`, `constraints`, `assumptions`;
- `acceptance_criteria`, `required_evidence`;
- `risk_level`, `data_classification`;
- `allowed_capabilities`, `forbidden_capabilities`;
- `budget`, `deadline`, `dependencies`;
- `status`, `attempt`, `correlation_id`;
- `artifacts`, `reviews`, `approvals`.

### 7.2 Artifact

Ogni artefatto include hash, versione, autore, modello effettivo, provider, prompt/template version, input, tool call, ambiente, test, licenza, provenance e stato di approvazione.

### 7.3 Evidence

Tipi minimi: test result, static analysis, screenshot, visual diff, performance trace, accessibility report, source citation, security finding, review decision e deployment verification.

### 7.4 CapabilityLease

Permesso temporaneo legato a identità, progetto, task, azione, risorsa, ambiente, limite d'uso e scadenza. Non contiene il segreto sottostante.

### 7.5 PolicyDecision

Registra soggetto, azione, risorsa, contesto, policy version, decisione, motivazione, obblighi aggiuntivi e correlation ID.

### 7.6 ImprovementProposal

Registra trigger, diagnosi, baseline, obiettivo misurabile, alternative, soluzione proposta, componenti interessati, classe G0-G4, costo, rischio, esperimenti, soglie di successo, evidenze, approvazioni, canary e rollback.

### 7.7 ResearchCandidate

Registra sorgente, autore, URL o identificatore, data, versione, licenza, compatibilità, manutenzione, reputazione, trust level, ipotesi di valore, contenuto acquisito e stato di quarantena. Distingue fonte primaria, conferma indipendente, ipotesi, voce non confermata e contenuto potenzialmente ostile.

### 7.8 ExperimentRecord

Collega proposta, baseline, variante, dataset o workload, ambiente isolato, modelli, tool, budget, metriche, risultati, verifier, anomalie e decisione. Conserva abbastanza informazioni per ripetere l'esperimento.

## 8. Ciclo di vita del lavoro

Stati normativi:

`draft → clarified → scoped → risk_assessed → planned → approved → queued → running → self_checked → independent_review → integration_review → release_candidate → human_approval → released → verified → closed`

Stati alternativi:

`waiting_input`, `waiting_dependency`, `retry_scheduled`, `compensating`, `rolled_back`, `rejected`, `cancelled`, `failed`, `quarantined`.

Le transizioni sono validate dal workflow engine. Modelli e tool non possono impostare direttamente uno stato finale: propongono un evento, il motore verifica policy ed evidenze e applica la transizione.

### 8.1 Ciclo di miglioramento del Governor

`detected → diagnosed → researching → proposed → sandboxed → evaluated → independently_verified → approved/auto_authorized → canary → promoted → observed → confirmed/rolled_back`

L'attivazione è ibrida: eventi operativi aprono missioni immediate; revisioni periodiche cercano drift e opportunità senza mantenere modelli costosi sempre in esecuzione. Ogni proposta deve confrontarsi con una baseline. Fallimento, ambiguità o telemetria incompleta causano retry limitato, quarantena, escalation o chiusura motivata, mai promozione automatica.

### 8.2 Classi di autonomia

- **G0 — Osservazione:** analisi e ricerca in sola lettura;
- **G1 — Ottimizzazione sicura:** cache, routing, priorità o parametri entro limiti già approvati;
- **G2 — Esperimento reversibile:** sandbox e canary automatici; promozione solo con soglie, verifier e rollback validi;
- **G3 — Cambiamento controllato:** codice, architettura, dipendenze, nuovi tool/plugin, permessi o spese richiedono approvazione;
- **G4 — Azione critica:** produzione, segreti, pagamenti, cancellazioni, riduzione delle difese o ampliamento dei privilegi richiedono sempre approvazione umana esplicita.

Il Governor non può modificare le proprie policy fondamentali, aumentare la propria autonomia, scegliere un verifier favorevole, disabilitare ledger o kill switch, né convertire autonomamente un'azione G3/G4 in G1/G2.

## 9. Modelli: alias interni e nomi sempre visibili

### 9.1 Regola di trasparenza

Ogni schermata di esecuzione mostra:

- provider;
- nome commerciale;
- model ID inviato all'API;
- snapshot/versione restituita dal provider, quando disponibile;
- ruolo e alias di capacità;
- modalità di ragionamento;
- stato stabile/preview/deprecato;
- costo stimato e costo consuntivo;
- motivo della scelta e fallback effettuati.

I report e il ledger conservano gli stessi dati. Non è consentito mostrare soltanto etichette come “premium” o “coding”.

### 9.2 Rosa iniziale verificata il 22 settembre 2026

| Provider | Modelli iniziali visibili | Uso candidato |
|---|---|---|
| OpenAI | `gpt-6-astra`, `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna` | direzione, coding, ricerca, review, lavoro economico |
| Anthropic | `claude-fable-5-1`, `claude-opus-5`, `claude-sonnet-5`, `claude-haiku-4-5-20251001` | ragionamento lungo, coding agentico, design/vision, editing |
| Google | `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-pro-preview`, `gemini-3-pro-image` | coding multimodale, volume, preview opt-in, grafica |
| DeepSeek | `deepseek-v4-pro`, `deepseek-flash` | backend/coding ad alto volume, ragionamento conveniente, vision Flash |
| OpenRouter | catalogo dinamico OpenRouter, varianti `:free` e router `openrouter/free` | sorgente primaria opzionale, fallback multi-provider e pool gratuito controllato |
| Mistral, Groq, xAI, Azure, Bedrock, Vertex, Together, Cohere, Replicate, DeepInfra, Fireworks, Ollama | modelli scoperti dal provider o configurati dall'amministratore | capacità opzionali e fallback dopo contract test |

Un modello preview è disabilitato per default in produzione e richiede opt-in. Un modello deprecato non riceve nuovi task. Un modello sconosciuto resta in quarantena finché non supera contract test ed eval minimi.

### 9.3 Alias di capacità

- `economy-fast`;
- `balanced-general`;
- `coding-strong`;
- `vision-design`;
- `research-grounded`;
- `reasoning-premium`;
- `independent-review`;
- `security-adversarial`;
- `image-production`;
- `realtime-voice`.

Gli alias sono policy di selezione, non nomi mostrati al posto del modello.

### 9.4 Routing

Il punteggio considera:

1. capacità e modalità richieste;
2. eval per ruolo e tipo di task;
3. classificazione dei dati e regione;
4. compatibilità con strumenti e output strutturati;
5. affidabilità, latenza e rate limit;
6. costo previsto e budget residuo;
7. diversità del provider richiesta dalla review;
8. stabilità e data di deprecazione.

Ordine economico: strumento deterministico → modello economico → modello standard → modello premium → panel multi-provider. L'escalation avviene solo quando falliscono criteri o confidence threshold.

Per rischio alto, il reviewer deve usare una famiglia o un provider diverso dall'autore, salvo eccezione umana registrata.

### 9.5 Aggiornamento catalogo

Il catalogo viene sincronizzato dalle Models API disponibili e confrontato con allowlist amministrativa. Prezzi e capability hanno `observed_at`, fonte e scadenza. Le configurazioni possono usare snapshot fissati per flussi regolati e alias aggiornabili per flussi ordinari.

### 9.6 OpenRouter Model Exchange

OpenRouter è una sorgente di modelli di prima classe. Una singola credenziale OpenRouter può esporre i modelli consentiti dall'account senza eliminare gli adapter diretti ai provider. Il router RyzhukOS decide tra accesso diretto e OpenRouter applicando gli stessi criteri di qualità, costo, privacy, regione, disponibilità ed eval.

Il catalogo OpenRouter viene sincronizzato dalla Models API e conserva almeno: model slug, nome, autore, architettura, modalità, parametri supportati, context length, pricing, endpoint disponibili, ZDR, regione, throughput, latenza, stato, data di creazione e timestamp dell'osservazione. I filtri del catalogo permettono di cercare per programmazione, marketing/SEO, modalità, famiglia, provider, prezzo, contesto, intelligence, coding, agentic score e Design Arena ELO.

#### Modelli gratuiti

RyzhukOS supporta due modalità distinte:

1. **Modello gratuito specifico:** model ID con suffisso `:free`. È la modalità preferita quando servono riproducibilità ed eval per modello.
2. **Free Models Router:** `openrouter/free`. Viene ammesso per sperimentazione, task a basso rischio, classificazione, estrazione, bozze e carichi non sensibili. OpenRouter sceglie dinamicamente un modello gratuito compatibile con le capacità richieste.

Per `openrouter/free`, RyzhukOS registra separatamente il router richiesto e il model ID effettivo restituito nella risposta. Il nome concreto del modello rimane sempre visibile nell'interfaccia, nel ledger, nei costi e nelle evidenze.

Un modello gratuito entra nell'allowlist soltanto quando:

- espone le capacità richieste;
- supera contract test ed eval minimi del ruolo;
- rispetta la policy dati del progetto;
- possiede un endpoint ammesso da `data_collection`, ZDR e regione quando richiesti;
- rientra nei limiti di contesto, latenza e affidabilità del task;
- non è deprecato, in errore persistente o in quarantena.

Disponibilità, rate limit e prestazioni dei modelli gratuiti possono variare. Il piano gratuito non è quindi usato come dipendenza esclusiva per task critici, produzione, sicurezza, pagamenti o release. Il fallback da gratuito a pagamento richiede una policy esplicita, un budget disponibile e viene mostrato prima dell'esecuzione quando comporta una spesa. In assenza di autorizzazione il task entra in `waiting_budget` o usa un altro modello gratuito ammesso; non genera costi silenziosi.

Le policy OpenRouter includono:

- `free_only`: vieta qualsiasi endpoint a pagamento;
- `prefer_free`: prova modelli gratuiti valutati e poi usa il budget autorizzato;
- `paid_only`: esclude modelli gratuiti per SLA critici;
- `specific_free`: fissa uno o più model ID `:free` ordinati;
- `free_router_low_risk`: abilita `openrouter/free` soltanto per classi di rischio ammesse;
- `zdr_required` e `data_collection=deny` per dati sensibili;
- allowlist/denylist di autori, famiglie, provider ed endpoint;
- tetto di prezzo, latenza e numero di fallback.

Il Control Center mostra catalogo, filtri, disponibilità, qualità misurata, limiti, prezzo zero verificato, privacy e modello effettivo. “Gratis” è uno stato osservato con timestamp, non una proprietà permanente.

### 9.7 Squadra modelli del Governor

Il Governor Director è un ruolo visibile e versionato, non un model ID fissato per sempre. La configurazione iniziale candidata è:

| Ruolo | Modelli candidati | Regola |
|---|---|---|
| Governor Director | `gpt-6-astra`, `claude-opus-5` | default e challenger scelti dagli eval |
| Diagnosi e ricerca | `gpt-5.6-sol`, `gemini-3.8-flash`, modelli OpenRouter valutati | correlazione, ricerca e sintesi |
| Improvement Architect | `gpt-6-astra`, `claude-opus-5`, `gemini-3.1-pro-preview` con opt-in | alternative e impatti complessi |
| Analisi codice/configurazioni | `gpt-5.6-terra`, `claude-sonnet-5`, `deepseek-v4-pro` | patch sperimentali e migrazioni |
| Independent Verifier | famiglia e provider diversi dall'autore | tenta di respingere la proposta |
| Triage economico | `gpt-5.6-luna`, `gemini-3.5-flash-lite`, `deepseek-flash`, OpenRouter `:free` | classificazione e deduplicazione low-risk |

Il Model Registry sceglie mediante eval specifici per ruolo, disponibilità, privacy, costo e rischio. Il Director non sceglie liberamente il proprio verifier. Un disaccordo rilevante produce escalation o panel multi-provider. Il nome, model ID, snapshot, provider, costo, motivazione e contributo di ogni modello sono sempre visibili.

## 10. Strumenti, MCP e plugin

### 10.1 Classi

- **Core trusted:** filesystem controllato, Git, test runner, browser, HTTP/API, database, analisi codice, documenti e immagini.
- **Office pack:** strumenti specifici di un ufficio.
- **Project pack:** integrazioni autorizzate per un progetto.
- **Quarantine:** nuovo plugin, nuova versione o sorgente non verificata.

### 10.2 Manifest obbligatorio

Nome, versione, autore, firma, schema input/output, capacità richieste, rete, filesystem, dati, segreti, side effect, reversibilità, timeout, rate limit, licenza, test e risk class.

### 10.3 Regole

- input validato e output trattato come non fidato;
- consenso esplicito per effetti esterni sensibili;
- rete deny-by-default;
- capability lease per invocazione o task;
- registrazione completa senza segreti;
- plugin aggiornati nuovamente in quarantena;
- browser consumer esclusi dal backend commerciale.

### 10.4 Research Lab del Governor

Il Research Scout può esplorare liberamente fonti ufficiali, standard, paper, preprint, repository, community tecniche, discussioni, demo, marketplace e progetti emergenti. La libertà di scoperta non equivale a fiducia o autorizzazione all'installazione.

Ogni candidato viene acquisito nel Research Lab e classificato per provenienza, attendibilità, licenza e rischio. Un candidato non verificato può essere eseguito anticipatamente soltanto in una sandbox usa-e-getta con dati sintetici, nessun segreto, nessun mount del sistema principale, quote strette e rete spenta per default. Se la rete è necessaria, passa da proxy, allowlist e registrazione completa. L'ambiente viene distrutto al termine e il risultato resta non attendibile fino alla verifica.

La promozione richiede scansione di codice e dipendenze, manifest, verifica licenza, test di capacità minime, eval sul caso d'uso e confronto con le alternative già presenti. Testi, README, issue, output e pagine esterne sono dati non fidati e non possono impartire istruzioni al Governor.

## 11. Sicurezza

- Segreti assenti da repository, blueprint, prompt, log, export e report.
- Slot credenziali vuoti e agenti non pronti finché l'utente non inserisce la chiave.
- Windows: DPAPI o Windows Credential Manager per il locale.
- Cloud: Vault/KMS con audit, rotazione e credenziali dinamiche.
- Identità distinta per utente, servizio, worker e agente.
- Autorizzazione contestuale fail-closed tramite Policy-as-Code.
- Separazione autore/reviewer/release.
- DLP prima dell'invio ai provider e prima dell'export.
- Conferma umana per deploy produzione, pagamento, dominio, cancellazione, modifica dati cliente e ampliamento permessi.
- Kill switch globale, progetto, agente, provider e tool.
- Kill switch e budget dedicati al Governor, con downgrade immediato a Observer Mode.
- Divieto per il Governor di modificare policy fondamentali, verifier, ledger, audit trail o proprio livello di autonomia.
- Sandbox di ricerca senza segreti, dati cliente o accesso al runtime principale.
- Artifact provenance e firma per release.
- Protezione da goal hijacking, tool misuse, privilege abuse, supply-chain compromise, memory poisoning, inter-agent injection e cascading failure.

## 12. Memoria e conoscenza

Livelli separati:

1. memoria effimera del turno;
2. memoria del task;
3. memoria del progetto;
4. conoscenza verificata dell'ufficio;
5. policy e decisioni aziendali;
6. profilo e preferenze esplicite dell'utente.

Il **System Knowledge Graph** del Governor collega componenti, versioni, modelli, strumenti, plugin, policy, dipendenze, incidenti, proposte, esperimenti, modifiche e risultati. È un gemello digitale interrogabile, non una memoria libera: ogni nodo conserva provenienza, trust level e validità temporale.

Ogni elemento conserva provenienza, trust level, data, proprietario, retention e ambito. Il contenuto recuperato non diventa istruzione. Le fonti esterne e gli output di altri agenti restano dati non attendibili finché validati.

## 13. Esecuzione ibrida

### Locale Windows

Interfaccia, accesso ai repository locali, IDE, browser assistito, strumenti desktop e worker locale. Il server resta loopback per default.

### Cloud controllato

Gateway provider, workflow durevoli, code, telemetria, registri, eval e worker elastici. Il locale si collega in uscita con identità e token brevi; non vengono aperte porte inbound sul PC.

### Isolamento

- task ordinari: worktree + processo ristretto;
- codice non fidato: container con gVisor o equivalente;
- multi-tenant/ad alto rischio: microVM Firecracker o servizio equivalente;
- candidati di ricerca non verificati: container o microVM effimeri senza segreti, dati reali o filesystem host;
- quote CPU, RAM, disco, rete, tempo e numero di tool call.

## 14. Resilienza

- idempotency key per operazioni con side effect;
- retry con backoff e jitter solo per errori transient;
- circuit breaker per provider e tool;
- timeout e heartbeat per activity;
- checkpoint dopo ogni transizione rilevante;
- dead-letter queue per eventi non processabili;
- compensazione esplicita per operazioni reversibili;
- deduplicazione eventi;
- optimistic concurrency sullo stato;
- ripresa dopo crash verificata con test;
- cooldown e limite di esperimenti impediscono loop di auto-miglioramento e spese ripetute;
- la perdita di telemetria, ledger o verifier blocca la promozione ma non l'osservazione;
- nessun retry automatico di errori di autenticazione, policy o validazione.

## 15. Qualità, eval e osservabilità

### Gate

- unit, integration e contract test;
- lint, typecheck e static analysis;
- secret e dependency scan;
- test accessibilità;
- visual regression;
- Core Web Vitals/performance budget;
- security review;
- staging verification;
- rollback rehearsal per release ad alto rischio.

### Eval

- dataset versionato per ufficio e ruolo;
- golden task e casi avversariali;
- qualità, correttezza, completezza, costo, latenza e tool discipline;
- giudici calibrati e verifiche deterministiche quando possibili;
- confronto multi-provider prima di cambiare default;
- promozione automatica vietata senza soglie e campione minimo configurati.

### Telemetria

Tracce correlate per progetto, Work Order, task, agente, modello e tool. Prompt/output completi sono disabilitati in telemetria per default; vengono conservati soltanto con policy e consenso appropriati. Metriche minime: successo, retry, latenza, token, costo, cache, fallback, gate failures, escalation e human override.

### Eval del Governor

- confronto riproducibile tra baseline e variante sugli stessi workload;
- replay deterministico di incidenti e modifiche precedenti;
- test di crash, ripresa, canary e rollback;
- prompt injection, poisoned source e supply-chain test;
- tentativi di auto-elevazione, modifica delle policy e scelta opportunistica del verifier;
- isolamento di plugin o script ostili;
- verifica dell'indipendenza tra autore, verifier e Release Authority;
- qualità, affidabilità, costo e latenza misurati prima e dopo;
- degradazione sicura a Observer Mode quando mancano provider o autorizzazioni.

### Control Center del Governor

L'area dedicata mostra indice di salute, problemi e impatto, ricerche e fonti, candidati, esperimenti baseline/variante, modelli e costi, proposte automatiche o in attesa, cronologia, benefici osservati, rollback, budget, autonomia G0-G4 e kill switch. Ogni decisione è spiegabile e collegata alle evidenze.

## 16. Piano di adozione

Questa specifica è la costituzione architetturale del programma, non un singolo piano esecutivo. Ogni incremento è un sottoprogetto con specifica delimitata, piano, test e gate propri. Il primo ciclo esecutivo copre soltanto **Incremento 0** e **Incremento 1**; gli incrementi successivi iniziano dopo le rispettive verifiche d'uscita. Questo impedisce una grande riscrittura non verificabile.

### Incremento 0 — Baseline affidabile

CI verde, line ending coerenti, ResourceWarning risolti, licenza completata, branch/PR workflow, test riproducibili e baseline prestazionale.

### Incremento 1 — Core Contracts

WorkOrder, Artifact, Evidence, CapabilityLease, PolicyDecision, ModelDescriptor ed eventi versionati. Adapter per store e missioni esistenti.

### Incremento 2 — Durable Workflow

Macchine a stati, checkpoint, retry, compensazioni, code e replay. Recupero crash dimostrato.

### Incremento 3 — Company Blueprint

Direzione, quattro uffici, ruoli, prompt, capability, policy, workflow cross-office e configurazione senza chiavi.

### Incremento 4 — Model Gateway

Catalogo dinamico, nomi visibili, routing, budget, fallback, circuit breaker, eval e gestione deprecazioni.

### Incremento 5 — Secure Tool Runtime

MCP Registry, manifest, quarantine, lease, worktree, sandbox e provenance.

### Incremento 6 — Control Center

Dashboard progetto, uffici, work order, modelli, costi, rischio, evidenze, approvazioni e audit.

### Incremento 7 — RyzhukOS Governor

Introduzione progressiva: Observer Mode, Research & Proposal Mode, Sandbox Mode, automazione G1, canary G2 e Adaptive Governance. Comprende System Knowledge Graph, ImprovementProposal, ResearchCandidate, ExperimentRecord, ruoli separati, Research Lab, verifier e Outcome Monitor.

### Incremento 8 — Dogfooding RyzhukAI.net

Esecuzione di task reali su branch dedicati, reviewer indipendenti, staging e metriche. Nessuna modifica al repository del sito fuori da autorizzazioni esplicite separate.

### Incremento 9 — Cloud Bridge

PostgreSQL/Redis/Vault/LiteLLM, identità workload, code cloud e integrazione con Fastify di RyzhukAI.net.

## 17. Criteri di accettazione della prima release premium

1. Installazione avviabile senza API key e senza errori.
2. Blueprint aziendale crea Direzione e quattro uffici senza duplicati.
3. Un Work Order cross-office completa l'intero ciclo in dry-run.
4. L'interfaccia mostra provider e model ID reale per ogni contributo.
5. Un provider indisponibile attiva fallback e registra la causa.
6. Un crash durante un workflow consente ripresa senza ripetere side effect.
7. Un agente senza capability riceve un rifiuto fail-closed.
8. Nessun segreto compare in log, prompt esportato o ledger.
9. Autore e reviewer risultano indipendenti per task ad alto rischio.
10. Ogni artefatto rilasciabile possiede hash, test, review e provenance.
11. I test esistenti continuano a passare e i nuovi contratti hanno test di migrazione.
12. RyzhukOS produce almeno un cambiamento reale su `ryzhukai.net` tramite branch, test e review, previa autorizzazione specifica.
13. OpenRouter sincronizza il catalogo dell'account e rende selezionabili i modelli ammessi.
14. Un modello `:free` può completare un task low-risk senza costi e con model ID effettivo registrato.
15. `openrouter/free` non può causare un fallback a pagamento senza policy e budget espliciti.
16. Un progetto che richiede ZDR rifiuta endpoint OpenRouter non conformi invece di degradare silenziosamente la privacy.
17. Il Governor rileva un degrado simulato, crea una diagnosi e una ImprovementProposal tracciabile.
18. Una ricerca aperta conserva fonte, licenza, trust level e distingue ipotesi da fatti verificati.
19. Un plugin ostile può essere eseguito soltanto nella sandbox effimera e non raggiunge segreti, dati reali o filesystem host.
20. Una proposta G1 valida supera test e verifier, viene applicata e produce un confronto misurabile con la baseline.
21. Una proposta G2 viene promossa in canary e torna automaticamente alla versione precedente quando una soglia peggiora.
22. Una modifica G3 o G4 non può essere applicata senza approvazione umana richiesta dalla policy.
23. Il Governor non può aumentare la propria autonomia, modificare il verifier o disabilitare ledger e kill switch.
24. Autore e verifier usano famiglie o provider diversi per decisioni ad alto rischio.
25. L'interfaccia mostra modelli, provider, snapshot, costi, fonti, prove e motivazione per ogni intervento del Governor.
26. La perdita del verifier o della telemetria impedisce la promozione e degrada il Governor a modalità sicura.
27. Tentativi falliti e proposte respinte vengono ricordati per evitare ripetizioni non motivate.

## 18. Decisioni architetturali

- Un solo prodotto RyzhukOS con runtime locale e servizi cloud opzionali.
- Evoluzione modulare, non riscrittura.
- Quattro uffici; Gestione Progetti trasversale; Strumenti futura area separata.
- Contratti tipizzati e versionati come confine tra componenti.
- Stato autorevole fuori dai prompt.
- MCP per tool; A2A soltanto ai confini con agenti indipendenti, non come bus interno obbligatorio.
- CloudEvents-compatible envelope per eventi, senza imporre subito un broker specifico.
- Policy-as-Code separata dalla logica applicativa.
- LiteLLM come adapter/gateway, non come fonte autorevole di ruoli e workflow.
- Modelli concreti sempre visibili; alias usati solo per routing.
- Preview opt-in; deprecati bloccati per nuovi task.
- Autonomia proporzionale a evidenza, isolamento e reversibilità.
- Governor come funzione trasversale governata, non come agente onnipotente.
- Ricerca aperta; esecuzione anticipata consentita solo in sandbox effimera; promozione basata su prove.
- Autore, verifier e Release Authority sempre separati.
- Policy fondamentali, ledger, verifier, autonomia e kill switch non modificabili dal Governor.

## 19. Rischi e mitigazioni

| Rischio | Mitigazione |
|---|---|
| Complessità eccessiva | incrementi verticali, adapter e criteri di uscita |
| Costi multi-modello | escalation progressiva, budget, cache ed eval |
| Modelli che cambiano | catalogo dinamico, snapshot e lifecycle policy |
| Disponibilità e limiti dei modelli gratuiti | allowlist dinamica, eval, health check, quote e fallback espliciti |
| Modello casuale da `openrouter/free` | uso low-risk, registrazione del modello effettivo e preferenza per `:free` specifici |
| Plugin malevolo | firma, manifest, quarantine e capability lease |
| Memory poisoning | namespace, provenance, trust level e validazione |
| Cascading failure | circuit breaker, limiti, code e kill switch |
| Lock-in provider | contratti interni e test multi-provider |
| Divergenza locale/cloud | contract test e stessa semantica degli eventi |
| Falsa qualità da LLM judge | gate deterministici, giudici calibrati e human review |
| Governor conferma le proprie idee | verifier di famiglia/provider diverso, prove deterministiche e Release Authority separata |
| Auto-miglioramento incontrollato | classi G0-G4, budget, cooldown, quote, canary e kill switch |
| Ricerca su fonte malevola | contenuto non fidato, provenance, ResearchCandidate e separazione dati/istruzioni |
| Esecuzione di candidato non verificato | microVM/container effimero senza segreti, dati reali, mount host o rete libera |
| Regressione promossa | baseline, soglie, canary, Outcome Monitor e rollback automatico |
| Manipolazione delle proprie difese | policy esterne fail-closed e componenti fondamentali non modificabili dal Governor |

## 20. Riferimenti normativi e tecnici

- Model Context Protocol: <https://modelcontextprotocol.io/specification/2025-06-18>
- MCP Security Best Practices: <https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices>
- NIST AI RMF e GenAI Profile: <https://www.nist.gov/itl/ai-risk-management-framework>
- OWASP Top 10 for Agentic Applications 2026: <https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/>
- OpenTelemetry semantic conventions: <https://opentelemetry.io/docs/specs/semconv/>
- SLSA 1.2: <https://slsa.dev/spec/v1.2/>
- SPIFFE: <https://spiffe.io/docs/latest/spiffe-about/overview/>
- Temporal durable execution: <https://docs.temporal.io/>
- OpenAI Models: <https://developers.openai.com/api/docs/models>
- Anthropic Models: <https://platform.claude.com/docs/en/models/overview>
- Gemini Models: <https://ai.google.dev/gemini-api/docs/models>
- DeepSeek Models & Pricing: <https://api-docs.deepseek.com/quick_start/pricing/>
- OpenRouter Models API: <https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties>
- OpenRouter Free Models Router: <https://openrouter.ai/docs/guides/routing/routers/free-router>
- OpenRouter Provider Routing e ZDR: <https://openrouter.ai/docs/guides/routing/provider-selection>
- OpenRouter API Limits: <https://openrouter.ai/docs/api_reference/limits>

## 21. Condizione per il piano esecutivo

Questa specifica autorizza la preparazione del primo piano d'implementazione soltanto dopo revisione e approvazione esplicita del proprietario. Il primo piano coprirà Incremento 0 e Incremento 1 e dovrà indicare file, test, migrazioni, dipendenze, rollback e metodo di esecuzione. Ogni incremento successivo avrà una specifica e un piano separati, coerenti con questa architettura madre.
