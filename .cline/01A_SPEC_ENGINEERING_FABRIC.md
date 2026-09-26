# Ryzhuk OS — Engineering, Compute and Model Fabric

**Stato:** specifica architetturale candidata alla revisione  
**Data:** 23 settembre 2026  
**Architettura approvata:** Nucleo + Capability Pack  
**Ambito:** Pacchetto 6, Pacchetto 7, Pacchetto 8 e contratti condivisi

## 1. Obiettivo

Ryzhuk OS deve diventare un ambiente locale-first nel quale il proprietario e il suo assistente vocale possono progettare, programmare, testare, eseguire, osservare e migliorare software e modelli AI. Il sistema deve usare risorse locali per impostazione predefinita, potenziare il lavoro tramite API, server, macchine virtuali o GPU cloud quando autorizzato e rimanere indipendente dal singolo modello, runtime o provider.

Il prodotto deve risultare utilizzabile interamente dal frontend. Funzioni esposte soltanto tramite terminale non sono considerate complete.

## 2. Principi vincolanti

1. **Nucleo stabile, capacità modulari.** Il nucleo non incorpora direttamente ogni tool: registra, autorizza, esegue e osserva capability pack installabili.
2. **Locale-first e provider-neutral.** Dati, memoria e controllo restano locali salvo scelta esplicita.
3. **Interfaccia completa.** Ogni capacità stabile ha controlli frontend, stato, errori, log e guida contestuale.
4. **Autonomia sorvegliata predefinita.** L'assistente può analizzare e proporre; costi, privilegi elevati, dati sensibili e azioni irreversibili richiedono conferma.
5. **Esperimenti automatici, promozione stabile controllata.** Modelli, configurazioni e automazioni candidati sono testati separatamente e promossi dal proprietario.
6. **Evidenze prima del completamento.** Un task è concluso solo con criteri di accettazione, test ed evidenze registrate.
7. **Rollback sistematico.** Cambiamenti rilevanti richiedono snapshot o strategia di ripristino.
8. **Memoria indipendente dal modello.** Cambio di modello non deve perdere identità, preferenze, progetti, permessi o cronologia.
9. **Minimo privilegio.** Ogni agente riceve solo capacità, dati, durata e ambiente necessari.
10. **Estendibilità dichiarativa.** Nuovi provider, modelli e strumenti entrano tramite contratti versionati.

## 3. Architettura generale

### 3.1 Nucleo

Il nucleo contiene esclusivamente servizi trasversali:

- Identity & Role Service;
- Policy and Approval Broker;
- Capability Registry;
- Task/Mission Orchestrator;
- Model Router;
- Memory Fabric;
- Event Bus;
- Secrets Broker;
- Artifact and Evidence Store;
- Cognitive Observatory;
- Audit Ledger;
- Workspace Registry;
- Update and Compatibility Manager;
- frontend shell e design system;
- API Gateway locale.

Il nucleo non dipende da Ollama, Proxmox, GitHub, AWS o da uno specifico IDE. Tali integrazioni sono adapter installati tramite capability pack.

### 3.2 Capability pack

Ogni pack include:

- manifest firmato;
- identificatore e versione semantica;
- editore e licenza;
- sistemi operativi e architetture supportati;
- dipendenze e procedura di installazione;
- strumenti, risorse e schermate esposte;
- permessi richiesti;
- schema di configurazione;
- health check;
- test di compatibilità;
- migrazioni;
- telemetria dichiarata;
- procedura di disinstallazione e rollback;
- stato `experimental`, `preview`, `stable` o `blocked`.

Un pack non può accedere direttamente a segreti globali. Richiede capability token temporanei al Secrets Broker.

### 3.3 Contratto minimo di una capability

```text
discover()          -> CapabilityDescriptor
validate(config)    -> ValidationReport
install(plan)       -> OperationHandle
health()            -> HealthReport
invoke(request)     -> OperationHandle
observe(handle)     -> EventStream
cancel(handle)      -> CancellationResult
snapshot(scope)     -> SnapshotRef
rollback(snapshot)  -> RollbackResult
uninstall(plan)     -> OperationHandle
```

Le operazioni lunghe sono asincrone, riprendibili e idempotenti quando possibile. Ogni richiesta possiede `correlation_id`, autore, missione, policy applicata e scadenza.

## 4. Modello di autorizzazione

### 4.1 Attori

- proprietario;
- assistente personale;
- Governor;
- agente;
- ufficio;
- workflow;
- capability pack;
- servizio esterno.

### 4.2 Classi di rischio

- **R0 — lettura:** analisi, ricerca e inventario.
- **R1 — reversibile isolata:** scrittura in worktree, container o VM con snapshot.
- **R2 — modifica locale:** installazione nel workspace, avvio processi, modifica configurazioni non critiche.
- **R3 — privilegiata/costosa:** amministratore, rete pubblica, segreti, GPU cloud, spesa.
- **R4 — irreversibile/critica:** eliminazione dati, promozione stabile di un modello, modifica della sicurezza, distruzione di risorse persistenti.

R3 e R4 richiedono conferma esplicita, salvo policy temporanea creata dal proprietario. R4 conserva sempre una seconda schermata con bersaglio esatto, conseguenze e possibilità di recupero.

### 4.3 Capability token

I token sono vincolati a soggetto, tool, risorsa, azione, scadenza, limite di costo e missione. Devono essere revocabili immediatamente e non inseriti nei prompt.

## 5. Modello dati condiviso

Entità canoniche:

- `UserIdentity`;
- `AgentProfile`;
- `ModelIdentity`;
- `CapabilityPack`;
- `ToolCapability`;
- `Mission`;
- `Task`;
- `ApprovalRequest`;
- `Workspace`;
- `Repository`;
- `ComputeResource`;
- `ExecutionSession`;
- `Artifact`;
- `Evidence`;
- `Experiment`;
- `ModelCandidate`;
- `DatasetVersion`;
- `Snapshot`;
- `AuditEvent`;
- `MemoryRecord`;
- `CostRecord`.

Ogni entità persistente possiede ID stabile, versione, autore, timestamp, provenienza, classificazione dei dati e politica di conservazione.

## 6. Pacchetto 6 — Compute & Desktop Agency Fabric

### 6.1 Desktop Agency

L'assistente può, secondo policy:

- utilizzare PowerShell, CMD, Bash, WSL e SSH;
- mantenere terminali persistenti;
- leggere lo schermo;
- controllare mouse e tastiera;
- usare Windows UI Automation prima della visione a coordinate;
- avviare e controllare applicazioni;
- trasferire file;
- osservare processi e servizi;
- interrompersi immediatamente su intervento umano;
- richiedere privilegi elevati senza aggirare UAC.

La priorità degli strumenti è API nativa, UI Automation, accessibilità, visione/OCR, coordinate. Ogni sessione dispone di kill switch sempre visibile.

### 6.2 Adaptive Performance Governor

Il Governor rileva hardware, driver, sistema operativo, carico e runtime AI. Crea profili `Quiet`, `Balanced`, `Coding`, `Inference`, `Training` e `Maximum`. Ogni modifica prestazionale è misurata prima/dopo e può essere annullata.

### 6.3 Compute Broker

Il broker seleziona tra:

- host locale;
- Windows Sandbox;
- WSL2;
- Docker/Dev Container;
- Hyper-V;
- VirtualBox;
- QEMU;
- Proxmox;
- server SSH;
- AWS, Azure, Google Cloud;
- provider GPU tramite adapter;
- Terraform/OpenTofu per provider compatibili.

Proxmox è disponibile come pack opzionale e non blocca l'avvio se non configurato.

### 6.4 Richiesta di calcolo

Una `ComputeRequest` specifica scopo, sistema operativo, CPU, RAM, GPU/VRAM, disco, rete, dati, modelli assegnati, durata, costo massimo, località preferita, rischio e politica finale.

Il broker produce alternative confrontabili e motiva la raccomandazione. La creazione di risorse a pagamento richiede approvazione.

### 6.5 Ciclo di vita VM

```text
draft -> quoted -> approved -> provisioning -> bootstrapping
      -> ready -> leased -> running -> checkpointing
      -> suspended | archived | terminated | failed
```

Ogni VM riceve un Ryzhuk Agent Daemon con terminale, file transfer, metriche, desktop remoto opzionale, health check e revoca credenziali. Linux usa cloud-init; Windows usa immagini e configurazione unattended compatibili con le licenze.

### 6.6 Collaborazione nella VM

Più modelli possono condividere una VM, ma possiedono identità, workspace, terminali e permessi separati. I repository condivisi usano worktree, branch e lock coordinati. Nessun modello riceve implicitamente i permessi di un altro.

### 6.7 Costi e distruzione

Il frontend mostra costo stimato e reale, risorse residue e scadenza. Spegnimento e fine fatturazione sono distinti. La distruzione verifica dischi, snapshot, IP e volumi rimasti.

## 7. Pacchetto 7 — Developer Engineering Fabric

### 7.1 Universal Workspace

Comprende explorer, editor multipannello, ricerca globale, diff, cronologia, preview, file grandi in streaming, mappa simboli, dipendenze, call graph e modifiche per agente.

### 7.2 Code Intelligence

Adapter per Tree-sitter, Language Server Protocol, compilatori, type checker, formatter, linter, indice semantico e ricerca ibrida. Le funzioni minime sono completamento, definizione, riferimenti, rename, simboli, diagnostica e quick fix.

### 7.3 Debug Fabric

Usa Debug Adapter Protocol dove disponibile. Supporta breakpoint, stepping, watch, variabili, call stack, process attach, debug remoto e correlazione tra eccezione, log, trace e commit.

### 7.4 Terminal Dock

Il terminale resta agganciabile in ogni schermata. Sessioni utente e agenti sono distinguibili. Comandi, output, codice di uscita, file modificati e risorse sono collegati alla missione.

### 7.5 Environment Doctor

Rileva SDK, runtime, driver, PATH, porte, servizi, dipendenze e incompatibilità. Propone correzioni con anteprima e rollback. Può generare Dev Container o VM riproducibili.

### 7.6 Source Control Center

Supporta repository locali e adapter GitHub/GitLab/Bitbucket. Offre clone, branch, worktree, staging, diff, blame, stash, rebase, cherry-pick, conflitti, tag, release, issue e pull request. Le credenziali restano nel Secrets Broker.

### 7.7 Mission Planner

Ogni missione contiene obiettivo, requisiti, criteri di accettazione, vincoli, task graph, rischi, budget, modelli, ambienti, test e rollback. Il sistema conserva checkpoint e riprende dopo arresti.

### 7.8 Multi-Agent Engineering

Ruoli predefiniti: architetto, analista, frontend, backend, DevOps, ML engineer, data engineer, tester, debugger, security reviewer, performance engineer, documentarista, release manager e verificatore indipendente.

MCP collega strumenti e fonti; A2A collega agenti; gli adapter dei modelli espongono un contratto interno uniforme.

### 7.9 Test Center

Suite supportate:

- unit, integration, contract, API ed end-to-end;
- UI, snapshot e visual regression;
- performance, load, stress e concurrency;
- property-based, fuzz e mutation testing;
- chaos, recovery e migration;
- installazione pulita e matrice Windows/Linux/CPU/GPU;
- test offline e guasto provider;
- valutazioni LLM, prompt e tool-use;
- test di permessi e azioni agentiche.

Ogni esito produce `Evidence` collegata a requisito, commit, ambiente e modello.

### 7.10 Independent Verification Gate

L'autore non approva il proprio lavoro. Il gate esegue test deterministici, analisi statica, revisione separata, esecuzione isolata e controllo criteri di accettazione. La dichiarazione di completamento senza evidenze viene rifiutata.

### 7.11 Repository Digital Twin

Il twin rappresenta moduli, contratti, dipendenze, servizi, dati, test, ambienti e ownership. L'Impact Simulator usa il twin per prevedere file coinvolti, API a rischio, migrazioni e test necessari.

### 7.12 Project Intelligence Fabric

Quando viene collegato un repository GitHub, un repository Git locale, una cartella o un prodotto multi-repository, il sistema costruisce una conoscenza persistente e indipendente dal modello. Il sottosistema combina:

- Living Documents Markdown modificabili tramite patch strutturate;
- Project Knowledge Graph;
- Evidence Store con provenienza e riferimenti a commit, simboli, test e runtime;
- indici testuali, sintattici, simbolici e semantici;
- catalogo di componenti, API, risorse, dati, modelli e ownership;
- aggiornamento incrementale basato su Change Set e Invalidation Graph;
- conoscenza temporale e overlay per branch, worktree e pull request;
- Knowledge Compiler, Drift Detector e Project Forensics;
- Context Pack Compiler con budget token, permessi e quality gate;
- tracciabilità requisito -> codice -> test -> evidenza -> versione.

I documenti distinguono claim osservati, dichiarati, verificati, inferiti, decisi, proposti, obsoleti e in conflitto. Gli aggiornamenti automatici non riscrivono interi documenti e conservano revisione, autore, fonti, diff e rollback. La specifica completa è definita in `2026-09-23-project-intelligence-fabric-design.md`.

### 7.13 Documentation Fabric

Genera e verifica README, guide, ADR, API reference, schema dati, manuali, changelog, release note, runbook, troubleshooting e matrice requisito-codice-test-evidenza. Segnala documentazione potenzialmente obsoleta.

### 7.14 Capability Catalog

Il frontend permette ricerca, installazione, aggiornamento, disattivazione e rimozione dei pack. Mostra licenza, provenienza, permessi, dipendenze, compatibilità e stato. Le installazioni sull'host richiedono conferma; quelle isolate seguono la policy della missione.

## 8. Pacchetto 8 — AI Model Engineering Laboratory

### 8.1 Model Registry

Registra identità, fingerprint, architettura, tokenizer, licenza, formato, precisione, quantizzazione, requisiti, runtime, provenienza, derivazioni, adapter, dataset, esperimenti e benchmark.

### 8.2 Adapter di runtime

Supporto tramite pack per Ollama, llama.cpp, vLLM, Transformers, server OpenAI-compatible, provider API e cluster Ray. Il router seleziona il runtime per capacità, qualità, latenza, privacy, costo e disponibilità.

### 8.3 Training e trasformazione

Pipeline supportate quando compatibili:

- SFT;
- LoRA e QLoRA;
- PEFT;
- DPO e preference tuning;
- reward modeling;
- merge;
- distillazione;
- pruning;
- quantizzazione;
- conversione formato;
- hyperparameter search;
- training distribuito.

Tool adapter previsti includono Transformers, Datasets, PEFT, TRL, Accelerate, PyTorch, Axolotl, LLaMA-Factory, Unsloth, DeepSpeed/FSDP, llama.cpp, vLLM e strumenti di quantizzazione compatibili.

### 8.4 Experience and Dataset Lake

Le attività di Ryzhuk OS generano record strutturati separando dati grezzi, eventi validati, esempi candidati e dataset approvati. Sono obbligatori redazione dei segreti, deduplicazione, licenza/provenienza, qualità, consenso e politica di conservazione.

### 8.5 Experiment Manager

Ogni esperimento registra base model, codice, configurazione, dataset, ambiente, seed, hardware, costo, metriche e artefatti. I risultati devono essere riproducibili o marcati esplicitamente come non deterministici.

### 8.6 Evaluation Harness

Valuta coding, pianificazione, uso tool, fedeltà alle istruzioni, memoria, latenza, costo, robustezza, sicurezza operativa e regressioni personali. Confronta modello stabile e candidato sullo stesso set versionato.

### 8.7 Self-Model Management

L'assistente può ispezionare la propria identità operativa, riconoscere un cambio modello, eseguire un capability probe, confrontarsi con il profilo precedente e spiegare differenze e nuove possibilità.

Può proporre e realizzare esperimenti su una copia candidata, anche chiedendo GPU o VM. Non può sovrascrivere il modello stabile durante l'esecuzione.

### 8.8 Promotion Gate

Promozione solo se:

- artefatti completi e verificati;
- licenza compatibile;
- benchmark minimi superati;
- nessuna regressione bloccante;
- rollback disponibile;
- approvazione del proprietario.

## 9. Cognitive Observatory e telemetria

OpenTelemetry è il modello comune per trace, metriche e log. Ogni evento include correlation ID, missione, agente, modello, tool, ambiente, durata, costo, rischio ed esito.

Il sistema conserva piani dichiarati, decisioni sintetiche, tool call, comandi, file modificati, test ed evidenze. Non presenta come verificabile una catena di pensiero privata non osservabile.

Viste richieste:

- live operations;
- timeline e replay;
- topology map;
- agent/model matrix;
- terminal and desktop wall;
- cost and resource monitor;
- approvals inbox;
- anomalies;
- model experiments;
- audit explorer.

## 10. Memoria gerarchica

Livelli:

- sessione;
- agente;
- progetto;
- ufficio;
- personale;
- conoscenza tecnica;
- memoria condivisa selettiva;
- archivio.

Ogni record ha scope di lettura/scrittura, provenienza, confidenza, utilità, sensibilità, scadenza e collegamenti alle evidenze. Il proprietario decide quali agenti leggono ogni livello.

## 11. Frontend obbligatorio

Sezioni principali:

- Home/Command Center;
- Assistant;
- Missions;
- Offices;
- Workspaces;
- Source Control;
- Terminal;
- Compute Fabric;
- Models;
- Model Laboratory;
- Test Center;
- Observatory;
- Memory;
- Capability Catalog;
- Approvals;
- Costs;
- Settings.

Ogni schermata deve supportare stato vuoto, caricamento, errore, offline, permesso mancante e ripristino. Le operazioni lunghe devono restare visibili e riprendibili. Non sono ammessi pulsanti decorativi o flussi che terminano in placeholder.

## 12. Sicurezza e supply chain minima

Sono requisiti di piattaforma:

- secret scanning;
- dipendenze e licenze;
- SBOM;
- provenienza e firma degli artefatti;
- immagini e plugin verificati;
- CodeQL/SAST tramite pack;
- credenziali temporanee;
- audit append-only;
- sandbox per contenuto non fidato;
- rete e cartelle chiuse per impostazione predefinita;
- backup e ripristino provati.

Questi controlli non devono impedire lo sviluppo normale, ma devono impedire promozione e distribuzione di artefatti non verificati.

## 13. Affidabilità e gestione degli errori

- retry solo per errori transitori e con backoff;
- circuit breaker per provider;
- idempotency key per provisioning e pagamenti;
- timeout dichiarati;
- cancellazione cooperativa;
- compensazione per workflow parziali;
- dead-letter queue per eventi non processabili;
- degradazione locale quando cloud/API non sono disponibili;
- recovery testato dopo crash;
- nessun errore silenzioso.

## 14. Requisiti non funzionali

- avvio del nucleo senza provider esterni;
- UI reattiva durante operazioni lunghe;
- nessuna chiave nei log o prompt;
- dati portabili ed esportabili;
- schema e API versionati;
- compatibilità Windows 11 come host principale;
- ambienti Linux e Windows come guest;
- accessibilità da tastiera;
- localizzazione italiana iniziale;
- aggiornamenti atomici o ripristinabili;
- database con migrazioni e backup verificati.

## 15. Strategia di implementazione

L'implementazione è suddivisa in tranche verificabili:

1. contratti del nucleo e capability SDK;
2. registry, policy broker, event bus e audit;
3. frontend shell e capability catalog;
4. Pacchetto 6 con adapter locali prima, cloud dopo;
5. Pacchetto 7 con workspace, terminale, Git e Test Center;
6. Digital Twin, debug e verificatore indipendente;
7. Pacchetto 8 con registry, esperimenti ed evaluation;
8. training/trasformazioni e GPU remote;
9. integrazione completa, recovery e performance;
10. hardening e release candidate.

Ogni tranche deve includere backend, frontend, migrazioni, test, documentazione e telemetria. Una funzione senza interfaccia o verifica resta incompleta.

## 16. Criteri di accettazione globali

Il lavoro è accettabile quando:

1. Ryzhuk OS si avvia e svolge funzioni locali senza cloud;
2. un nuovo capability pack può essere installato, validato, autorizzato e rimosso senza cambiare il nucleo;
3. il proprietario può creare una missione e seguirla interamente dal frontend;
4. uno o più modelli possono lavorare in workspace isolati;
5. l'assistente può chiedere una VM Windows/Linux locale o cloud con preventivo e permessi;
6. Proxmox non configurato non genera errori e configurato può gestire il ciclo di vita VM;
7. ogni azione rilevante è osservabile e attribuibile;
8. ogni modifica di codice mostra diff, test ed evidenze;
9. il verificatore indipendente può bloccare risultati insufficienti;
10. un cambio di modello viene riconosciuto e confrontato senza perdere memoria;
11. un esperimento sul modello non altera lo stabile e può essere annullato;
12. costi, segreti e azioni critiche rispettano conferme e limiti;
13. crash e interruzioni non corrompono missioni, memoria o audit;
14. le funzioni stabili non contengono placeholder o controlli frontend mancanti;
15. installazione pulita, aggiornamento e rollback sono provati automaticamente.

## 17. Fuori ambito iniziale

Non è richiesto nella prima implementazione:

- sostituire completamente IDE specializzati;
- supportare ogni provider esistente al lancio;
- aggirare UAC, licenze o restrizioni dei modelli;
- garantire GPU passthrough su hardware non compatibile;
- addestrare da zero un foundation model di grandi dimensioni;
- rendere cloud obbligatorio;
- esporre catene di pensiero private come se fossero telemetria verificabile.

L'architettura deve tuttavia permettere adapter futuri per tali categorie quando tecnicamente e legalmente consentito.

## 18. Fonti tecniche di riferimento

- Microsoft LSP e Debug Adapter Protocol;
- Tree-sitter;
- OpenTelemetry;
- GitHub Rulesets, Dependency Review, CodeQL e secret scanning;
- Docker/Dev Containers, SBOM e provenance;
- SLSA;
- MCP e A2A;
- MLflow;
- Hugging Face Transformers, PEFT e TRL;
- Ray e vLLM;
- documentazione Microsoft Hyper-V, Sandbox, PowerShell Remoting e Unattend;
- documentazione AWS, Azure, Google Compute, QEMU, VirtualBox e Proxmox.

## 19. Decisione architetturale finale

Ryzhuk OS adotterà **Nucleo + Capability Pack**. I Pacchetti 6, 7 e 8 saranno sottosistemi separati ma integrati attraverso contratti comuni. La completezza sarà valutata sul flusso reale utente — interfaccia, backend, test, evidenze, telemetria e rollback — e non sulla sola presenza di codice.
