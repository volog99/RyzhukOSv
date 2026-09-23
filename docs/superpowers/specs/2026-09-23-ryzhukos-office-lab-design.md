# RyzhukOS Office Lab — specifica di progettazione

**Data:** 23 settembre 2026  
**Stato:** approvato per pianificazione  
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

## 16. Regola documentale per Cline + DeepSeek V4 Pro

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
