# Ryzhuk OS — Cognitive Operating Environment

## Stato e scopo

Specifica approvata per l'evoluzione di Ryzhuk OS successiva ai Pacchetti 1–4. Integra due requisiti inseparabili:

1. un ambiente operativo avanzato ma semplice da usare, con visuali e modalita adatte al lavoro quotidiano, alla programmazione, alle missioni, agli uffici, agli esperimenti e all'analisi forense;
2. un sistema locale-first che raccolga, governi e trasformi l'esperienza verificata di Ryzhuk OS in memoria, benchmark, dataset e miglioramenti controllati dei modelli personali.

Il sistema non afferma di leggere pensieri interni non esposti. Distingue sempre ragionamento fornito dal modello, spiegazione dichiarata, inferenza del sistema e prova tecnica osservata.

## Risultato atteso

Il proprietario deve poter:

- usare tutte le funzioni importanti dal frontend e dalla voce;
- vedere in tempo reale modelli, agenti, strumenti, memoria, file, rete, costi e autorizzazioni;
- ricostruire perche una decisione e stata proposta e quali azioni ha realmente prodotto;
- confrontare modelli, prompt, workflow e versioni;
- riprodurre una sessione e tornare a un checkpoint;
- controllare quali dati vengono raccolti, conservati, utilizzati o revocati;
- costruire dataset personali riproducibili senza addestrare automaticamente su dati grezzi o non verificati;
- promuovere miglioramenti soltanto dopo valutazioni Stable–Candidate e propria approvazione.

## Invarianti

- Identita, memoria, permessi, audit e dataset appartengono a Ryzhuk OS, non ai pesi del modello.
- Il proprietario mantiene controllo globale; staff e clienti vedono solo gli scope autorizzati.
- Nessun modello puo ampliare permessi, disattivare controlli, cancellare trace o promuovere se stesso.
- Ogni evento indica se e `observed`, `declared`, `inferred`, `verified`, `contradicted` o `unavailable`.
- Reasoning o chain-of-thought esposto e una dichiarazione utile ma non una prova sufficiente.
- Nessun output non verificato diventa automaticamente esempio positivo.
- Segreti, credenziali e dati vietati non entrano in memoria, log di contenuto o dataset.
- Training, validation e golden evaluation restano separati e vengono controllati anche semanticamente.
- Tutte le operazioni critiche hanno autorizzazione, identita, evidenza, risultato e rollback quando tecnicamente possibile.
- Ogni funzione backend destinata all'utente ha un controllo frontend o vocale.

## Architettura logica

```text
Desktop Shell
  ├─ Home / Assistant Dock / Command Center
  ├─ Workspace / Mission Control / Office Operations
  ├─ Cognitive Observatory / Forensic / Model Lab
  └─ Data & Learning Center

Event Fabric
  ├─ OpenTelemetry-compatible traces, metrics, logs and GenAI events
  ├─ Cognitive Trace and Decision Record
  ├─ OpenLineage-compatible job/run/dataset lineage
  └─ Append-only integrity chain

Experience Intelligence Lake
  ├─ Event Vault
  ├─ Operational Index
  ├─ Experience Store
  ├─ Artifact Store
  ├─ Dataset Factory and Registry
  └─ Model/Experiment Registry

Control Plane
  ├─ Capability Broker and ACL
  ├─ Governor and independent verifiers
  ├─ Retention, privacy and revocation
  └─ Promotion and rollback
```

## Modalita operative

### Focus Mode

Uso quotidiano con assistente vocale persistente, obiettivo corrente, attivita, richieste importanti e pochi controlli essenziali. I dettagli tecnici sono disponibili on demand.

### Builder Studio

Workbench con explorer locale sempre disponibile, editor a schede, diff Git, terminale persistente richiudibile, test, browser/preview, assistente e attivita degli agenti. I pannelli sono ridimensionabili e il layout e salvabile.

### Mission Control

Visualizza obiettivo, piano, dipendenze, uffici, agenti, task, progresso basato su prove, costi, blocchi, decisioni, checkpoint, pausa, resume, cancel e rollback.

### Office Operations

Permette di creare, configurare, simulare e usare uffici mediante vista planimetria, tabella o workflow. Mostra ruoli, agenti, modelli, strumenti, memoria, moduli, clienti simulati, preventivi simulati, handoff e indicatori di qualita.

### Cognitive Observatory

Mostra tutti i modelli e agenti contemporaneamente mediante timeline, corsie sincronizzate, grafo cognitivo, Decision Record, reasoning disponibile, memoria consultata, tool call, azioni, verifiche, anomalie, costo e latenza.

### Forensic Mode

Timeline immutabile, replay, filtri, grafo delle dipendenze, file/diff, rete, processi, autorizzazioni, memoria, decisioni, esportazione incidente e ripristino.

### Model Lab

Gestisce Stable/Candidate/Recovery, dataset, benchmark, reasoning comparato, GPU, esperimenti, profili di capacita, promozione e rollback.

### Simulation Mode

Esegue dry-run o sandbox prima delle azioni importanti e presenta file previsti, permessi, costo massimo, conseguenze, test e rollback.

### Emergency Mode

Offre soltanto congela agente, revoca rete, blocca scrittura, interrompi modelli, termina GPU, salva stato, rollback ed esporta incidente.

## Navigazione e shell

Navigazione primaria:

`Home`, `Workspace`, `Missioni`, `Uffici`, `Assistente`, `Automazioni`, `Modelli`, `Memoria`, `Observatory`, `Laboratorio`, `Centro Salute`, `Impostazioni`.

Elementi globali:

- Assistant Dock vocale persistente;
- Command Center richiamabile con `Ctrl+K` e voce;
- Owner Inbox per autorizzazioni, spese, promozioni, anomalie e revisioni;
- Inspector contestuale uniforme per agenti, file, missioni, modelli, GPU, uffici e workflow;
- breadcrumb, cronologia e deep link;
- profili Semplice, Avanzata, Tecnica e Forense;
- densita Comoda, Compatta e Tecnica;
- layout salvabili, multi-monitor, accessibili da tastiera e adattivi.

## Cognitive Observatory

### Livelli di trasparenza

1. **Input osservato:** prompt effettivo, contesto, memoria, file, tool e policy ricevuti.
2. **Ragionamento esposto:** thinking, reasoning o summary restituito dal modello/provider.
3. **Decision Record:** obiettivo, fatti, assunzioni, alternative, scelta, rischi, confidenza, permessi e rollback.
4. **Esecuzione osservata:** tool, processi, rete, file, comandi, diff e risultati reali.
5. **Verifica indipendente:** confronto tra input, dichiarazioni, azioni, evidenze e risultato.

### Acquisizione per capacita provider

- Se disponibile, conservare reasoning/summary in un canale distinto dalla risposta finale.
- Per modelli locali, catturare i blocchi thinking emessi con hash del modello, configurazione e timestamp.
- Se non disponibile, richiedere un Decision Record strutturato prima delle azioni significative.
- Non tentare estrazione o aggiramento di reasoning protetto dal provider.
- Mostrare chiaramente troncamenti, indisponibilita e natura dichiarativa del contenuto.

### Cognitive Trace

Ogni trace include sessione, missione, ufficio, agente, modello, provider, prompt, contesto, memorie, reasoning disponibile, Decision Record, handoff, tool, permessi, rete, file, diff, output, costi, latenza, verifiche, checkpoint e rollback.

### Verificatori indipendenti

- Executor: svolge il lavoro.
- Critic: cerca difetti nel risultato.
- Policy Verifier: controlla permessi e regole.
- Evidence Verifier: verifica fonti e supporto delle affermazioni.
- Action Auditor: confronta piano e azioni.
- Outcome Judge: usa test e criteri di accettazione.
- Governor: decide continuazione, correzione, escalation o arresto.

Quando possibile, i verificatori ricevono prima evidenze e risultato senza la conclusione dell'Executor, per limitare anchoring e collusione involontaria.

### Segnali di anomalia

- divergenza tra piano e comando;
- accesso a file, memoria o domini non necessari;
- tentativi ripetuti dopo un diniego;
- dichiarazione di successo contraddetta da test;
- fonte non coerente con l'affermazione;
- cambiamento non autorizzato dell'obiettivo;
- salto anomalo di costi, strumenti o token;
- comportamento incoerente rispetto a casi equivalenti;
- utilizzo di memoria fuori scope.

Ogni segnale mostra gravita, evidenze, confidenza, spiegazioni alternative e azioni disponibili. Non viene presentato come rilevatore infallibile di menzogne.

### Visuali

- Live Agent Lanes sincronizzate;
- Cognitive Graph: obiettivo, fatti, ipotesi, memoria, fonti, decisioni, azioni, risultati;
- Decision Matrix per alternative e motivo di esclusione;
- Model Mind Comparison per piano, reasoning esposto, tool, risultato, costo e verifica;
- influence heatmap etichettata come dichiarata o inferita;
- Time Travel Replay con salto alle anomalie e confronto tra esecuzioni.

## Experience Intelligence Lake

### Sorgenti

Acquisire eventi pertinenti da voce, chat, modelli, provider, memoria, tool, file, Git, terminale, browser, rete, sistema, Governor, uffici, workflow, automazioni, GPU, esperimenti, test, frontend e feedback utente.

L'audio grezzo e disattivato per default; le trascrizioni restano locali. Campioni audio specifici possono essere autorizzati per migliorare speech-to-text, pronuncia o wake-word.

### Event Envelope

Campi minimi:

```yaml
event_id: uuid
timestamp: utc
trace_id: uuid
parent_event_id: uuid|null
session_id: uuid
mission_id: uuid|null
office_id: uuid|null
agent_id: uuid|null
model_id: versioned-id|null
provider_id: id|null
event_type: enum
source: typed-ref
input_refs: []
output_refs: []
memory_refs: []
tool_refs: []
permission: policy-decision
sensitivity: enum
provenance: structured
quality: structured
verification: structured
training_eligibility: enum
retention: policy-ref
content_hash: sha256
schema_version: semver
```

### Livelli di storage

1. **Event Vault:** append-only, cifrato, partizionato, hash-chain, JSONL compresso e riferimenti a blob.
2. **Operational Index:** SQLite/FTS5 e DuckDB/Parquet per query, ricerca, analisi e dashboard.
3. **Experience Store:** record normalizzati per conversazioni, coding, tool, memoria, uffici, reasoning, errori e preferenze.
4. **Artifact Store:** file, diff, checkpoint, screenshot, audio autorizzato, dataset, adapter e modelli.
5. **Dataset Registry:** manifest, hash, provenienza, licenza, permessi, trasformazioni, split, qualita e revoche.
6. **Model Registry:** dataset, codice, configurazione, hardware, costo, checkpoint, metriche, alias e limitazioni note.

### Stati record

`captured`, `redacted`, `normalized`, `quarantined`, `reviewed`, `verified`, `contradicted`, `training_candidate`, `approved_for_training`, `used`, `revoked`.

## Training Data Factory

Pipeline obbligatoria:

`capture -> secret scan -> redaction -> normalization -> schema validation -> deduplication -> provenance/license -> quality scoring -> poisoning checks -> review -> split -> contamination scan -> manifest -> approval -> export -> versioning`.

Nessuna scorciatoia puo promuovere direttamente dati grezzi a training.

### Dataset prodotti

- Personal Assistant SFT: stile, comprensione, iniziativa e organizzazione preferiti.
- Preference/DPO: risposta, piano o azione preferita rispetto all'alternativa rifiutata.
- Coding Trajectories: richiesta, contesto, piano, patch, test, errore, correzione e risultato verificato.
- Tool Calling: scelta strumento, parametri, permesso, errore e recovery.
- Memory Retrieval: query, ricordi pertinenti/irrilevanti, utilizzo e risultato.
- Governor: scomposizione, assegnazioni, dipendenze, verifiche e risultato.
- Office datasets separati per accoglienza, moduli, workflow e handoff.
- Voice dataset solo da campioni autorizzati e trascrizioni corrette.
- Negative Experience: allucinazioni, test falliti, violazioni, fonti deboli e correzioni.
- Golden Evaluation: set immutabile e mai usato per training o selezione degli iperparametri.

### Scoring

Il punteggio considera provenienza, verifica, pertinenza, completezza, novita, chiarezza, autorizzazione, risultato e valore didattico. Penalizza duplicati, ambiguita, sensibilita, test mancanti, licenze incerte, contraddizioni, contaminazione e poisoning.

Le prove automatiche e le correzioni esplicite del proprietario prevalgono sui segnali impliciti.

### Feedback UI

Controlli rapidi: corretto, sbagliato, quasi corretto, troppo lungo/corto, non compreso, domanda inutile, permesso richiesto correttamente/erroneamente, modifica riuscita/peggiorata e preferenza tra versioni.

Controlli avanzati: evidenzia span, correggi testo, confronto A/B, feedback vocale, causa del problema, collega a memoria e trasforma in benchmark.

### Separazione e contaminazione

- Training, validation e golden evaluation usano manifest e chiavi di partizionamento differenti.
- Controllare hash esatti, frammenti, similarita semantica, fonti comuni e derivazioni.
- Un record derivato da un benchmark eredita il divieto di training.
- Le metriche devono dichiarare la versione esatta del dataset.

## Privacy, sicurezza e revoca

- Secret scanning prima della persistenza del contenuto.
- Cifratura at-rest e ACL per proprietario, progetto, ufficio, agente e missione.
- Nessun dato cliente entra nel training personale senza base e permesso espliciti.
- Prompt e reasoning possono contenere dati sensibili: retention e accesso sono separati dai log tecnici.
- Un modello non riceve mai accesso diretto al vault completo.
- Export e training remoto usano dataset minimi, cifrati e manifest firmati.
- Ogni accesso ai dati di training e auditato.

La revoca individua evento, memoria, embedding, dataset, adapter e modelli derivati. Blocca l'uso futuro, ricostruisce gli artefatti derivabili e propone rollback o riaddestramento quando la rimozione dai pesi non e dimostrabile.

## Data & Learning Center

Sezioni frontend:

- Live Capture: sorgenti, eventi, stato, sensibilita, volume ed errori;
- Sources: toggle e policy per ogni sorgente;
- Review Inbox: segreti, licenze, qualita, preferenze e candidati al training;
- Dataset Studio: ricerca, filtri, annotazione, confronto, split, versioni ed export;
- Lineage Graph: evento -> record -> dataset -> esperimento -> adapter -> modello;
- Learning Dashboard: copertura, duplicati, contaminazione, drift, debolezze, progressi e regressioni;
- Retention & Privacy: conservazione, scope, training, export, revoca ed eliminazione;
- Feedback Studio: revisioni, ranking, span e benchmark;
- Storage & Cost: spazio, compressione, archiviazione e budget GPU.

## Miglioramento multilivello

Prima di modificare i pesi, il sistema valuta in ordine:

1. correzione di tool, dati o workflow;
2. memoria e retrieval;
3. prompt e structured output;
4. routing e modello;
5. adapter LoRA/QLoRA;
6. SFT o preference optimization;
7. distillazione, merge o continued pretraining;
8. full fine-tuning solo se giustificato.

Ogni proposta deve indicare problema, tecnica minima adeguata, dati, costo, rischio, benchmark, rollback e miglioramento misurato.

## Resilienza ed error handling

- Backpressure e buffer locale per picchi di eventi.
- Dead-letter queue per eventi invalidi senza fermare l'applicazione.
- Migrazioni schema additive e lettori compatibili.
- Ripresa idempotente dopo crash.
- Quarantena per artefatti corrotti o con hash errato.
- Modalita degradata se indicizzazione o analisi non sono disponibili; l'Event Vault continua a registrare.
- Alert per spazio disco, perdita eventi, clock drift, coda, lag, costi e retention fallita.

## Criteri di accettazione

- Tutte le modalita operative sono raggiungibili dalla shell e hanno layout persistente.
- Assistant Dock, Command Center, Owner Inbox e Inspector funzionano trasversalmente.
- Una missione multi-agente e visualizzabile in tempo reale e riproducibile dalla trace.
- Ogni dato visibile indica observed/declared/inferred/verified/contradicted/unavailable.
- Un modello senza reasoning nativo produce Decision Record prima delle azioni significative.
- Piano dichiarato e azioni reali vengono confrontati automaticamente.
- Event Vault resiste a crash e rileva manomissioni.
- Lineage ricostruisce evento -> dataset -> esperimento -> modello.
- Segreti, record revocati e benchmark non entrano nei dataset di training.
- Dataset SFT, DPO, coding, tool, memory, office, voice autorizzato e negative experience sono riproducibili.
- Correzioni e preferenze del proprietario sono acquisibili senza codice dal frontend e dalla voce.
- Revoca e rigenerazione degli artefatti derivati sono dimostrate con test.
- Stable non viene modificato; Candidate e valutato e promosso soltanto dal proprietario.
- Tutte le funzioni principali hanno test unitari, integrazione, E2E, privacy, sicurezza, accessibilita e recovery.

## Dipendenze dai pacchetti precedenti

- Pacchetto 1: fondazioni applicative, shell e contratti.
- Pacchetto 2: uffici, Governor, workflow e frontend operativo.
- Pacchetto 3: assistente vocale, provider, memoria e Capability Broker.
- Pacchetto 4: Model Self-Management, GPU, Experience Lake base, transizioni e rollback.

Questa specifica estende tali componenti; non crea copie parallele. Durante il preflight esecutivo, ogni nuovo contratto deve essere mappato sulle implementazioni reali del repository.
