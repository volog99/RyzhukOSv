# Ryzhuk Evolutionary Intelligence — Specifica di progettazione

**Data:** 23 settembre 2026  
**Stato:** approvata; piano esecutivo 13-00…13-04 creato e revisionato  
**Repository:** `RyzhukAI/RyzhukOS`  
**Fase:** estensione post-implementazione; non interrompe i piani Office Lab/Workbench già approvati

## 1. Obiettivo

Creare un sottosistema locale-first che rileva opportunità di miglioramento, genera popolazioni di varianti, le valuta in ambienti isolati, conserva la genealogia delle scoperte e propone promozioni misurabili e reversibili.

Il sistema migliora prompt, parametri, routing, modelli, agenti, squadre, workflow, skill, strumenti, strategie di memoria, rubriche, interfacce misurabili e, nel ciclo profondo, codice e architettura. Non modifica direttamente il sistema stabile.

## 2. Decisioni approvate

- Auto-miglioramento sperimentale automatico.
- Promozione stabile o globale controllata esclusivamente dall'owner.
- Evoluzione aperta basata su popolazioni, non singolo candidato.
- Multi-obiettivo: qualità, affidabilità, tempo, costo, risorse, usabilità e robustezza.
- Memoria genealogica completa, inclusi fallimenti e passaggi intermedi.
- Champion–Challenger come gate di rilascio finale.
- Shadow mode, canary e rollback obbligatori.
- Auto-modifica profonda confinata a sandbox/worktree.
- Modalità predefinita Autonomo sorvegliato; Missione autonoma selezionabile.
- Ogni capacità deve essere controllabile dalla UI normale.

## 3. Fuori perimetro

- Addestramento autonomo di foundation model.
- Modifica diretta di produzione senza test e promozione.
- Ampliamento autonomo di permessi, credenziali o accesso di rete.
- Pubblicazione o distribuzione esterna senza approvazione.
- Sostituzione del Test Center, Prompt Laboratory, Governor o Capability Hub: Evolution Lab li coordina e li estende.
- Integrazione con ryzhukai.net in questa fase.

## 4. Principi

1. **Evidenza prima della promozione.**
2. **Esplorazione diversa dalla distribuzione.**
3. **Una modifica per ipotesi quando possibile.**
4. **Fallimenti conservati come conoscenza.**
5. **Valutatore indipendente dal generatore.**
6. **Test finali nascosti all'ottimizzatore.**
7. **Confronti riproducibili sullo stesso ambiente.**
8. **Nessun miglioramento universale presunto:** validità legata a contesto, modello e missione.
9. **Provenienza completa:** dati, modelli, prompt, strumenti, versioni e decisioni.
10. **Controllo owner:** safe-stop, budget, promozione e rollback.

## 5. Architettura

### 5.1 Opportunity Detector

Analizza Test Center, telemetria, interventi umani, errori, retry, regressioni, latenza, consumo e feedback. Produce `ImprovementOpportunity` con problema, evidenze, impatto, confidenza, ambito e componenti interessati. Non modifica configurazioni.

### 5.2 Experiment Designer

Trasforma un'opportunità in `EvolutionCampaign`: ipotesi, variabili modificabili, dataset, metriche, vincoli, budget, durata, criteri di arresto, baseline e rischi.

### 5.3 Variant Factory

Genera `Genome` tramite riflessione sulle traiettorie, mutazione, combinazione, esempi migliori, routing alternativo, sostituzione controllata di modelli/strumenti e scoperta di nuove architetture di agenti.

### 5.4 Population Lab

Mantiene popolazioni e nicchie specialistiche. La selezione preserva qualità e diversità; una variante utile in una nicchia non viene eliminata perché inferiore in un'altra.

### 5.5 Novelty Engine

Misura distanza comportamentale e strutturale. Premia soluzioni promettenti e differenti, conserva stepping stone e impedisce convergenza prematura.

### 5.6 Evolution Sandbox

Esegue varianti con snapshot, dati controllati, strumenti simulati o autorizzati, filesystem confinato, rete esplicita, budget e timeout. Codice e architettura usano worktree isolati. Nessun effetto raggiunge lo stato stabile.

### 5.7 Evaluation Council

Combina test deterministici, schema validation, rubriche, confronto cieco, valutatori AI multipli, verificatori specializzati e feedback owner. Il generatore non è l'unico certificatore.

### 5.8 Regression Guardian

Gestisce suite storiche, failure museum, casi limite, casi avversariali, test mai visti, ripetizioni di stabilità e controllo delle capacità non direttamente modificate.

### 5.9 Candidate Registry

Versiona popolazioni, genomi, traiettorie, risultati, fitness, genealogia, candidati, evidence package e decisioni. Supporta confronto e riproduzione.

### 5.10 Promotion Controller

Applica Champion → Challenger → Candidate → Canary → Champion. Sandbox e ambiti esplicitamente a basso rischio possono adottare una candidata sperimentale; stabile e globale richiedono approvazione owner. Degrado oltre soglia sospende il canary e ripristina il Champion.

### 5.11 Learning Consolidator

Converte risultati in memoria procedurale: condizioni di successo, fallimenti, compatibilità modello, strategie utili, test permanenti e trasferimenti candidati ad altri uffici. Ogni lezione mantiene provenance e confidenza.

### 5.12 Evolution Governor

Controlla permessi, componenti modificabili, durata, generazioni, parallelismo, diversità minima, costo, token, CPU/GPU/RAM, rete, stop condition, promozione e safe-stop.

## 6. Cicli di miglioramento

### Rapido

Prompt, system prompt, esempi, parametri, retrieval, routing e selezione modello.

### Operativo

Skill, strumenti, strategie di memoria, composizione di agenti e uffici, workflow, retry, fallback, budget e gate.

### Profondo

Codice, API, strutture dati e architettura. Solo worktree/sandbox, test completi, code review indipendente e approvazione owner prima di qualsiasi integrazione.

## 7. Metodo evolutivo

Ogni campagna:

1. congela Champion, ambiente e dataset;
2. divide casi in sviluppo, validazione e prova finale nascosta;
3. genera una popolazione iniziale diversa;
4. esegue e registra traiettorie complete;
5. produce feedback testuale e metriche;
6. seleziona su frontiera Pareto e novelty;
7. muta o combina varianti promettenti;
8. conserva lineage e stepping stone;
9. interrompe rami dominati o fuori budget;
10. verifica finalisti su casi nuovi e failure museum;
11. crea Evidence Package;
12. usa shadow mode;
13. propone Candidate;
14. esegue canary autorizzato;
15. promuove o ripristina.

## 8. Intelligenza avanzata

### Trajectory Intelligence

Analizza azioni, tool call, output, errori, retry, dipendenze, interventi e punti di svolta; non riduce tutto a un singolo punteggio.

### Counterfactual Replay

Riproduce una missione cambiando una variabile controllata: modello, memoria, strumento, squadra, budget o decisione. Registra limiti causali e fattori confondenti; non dichiara causalità quando l'evidenza è insufficiente.

### Self-Generated Curriculum

Genera nuovi test da casi reali, errori storici, variazioni, input incompleti e scenari avversariali. I casi finali restano separati e non contaminati.

### Architecture Discovery

Un meta-agente propone nuovi blocchi o composizioni di agenti. Ogni proposta deve compilare nei contratti RyzhukOS, dichiarare permessi e superare validazione, simulazione e test.

### Cross-Office Transfer

Una lezione può diventare candidata per altri uffici, ma deve essere rivalidata nel nuovo dominio prima dell'adozione.

## 9. Metriche e selezione

Dimensioni minime:

- correttezza e qualità;
- validità dello schema;
- completamento;
- robustezza e stabilità;
- regressioni;
- latenza;
- token, costo e risorse locali;
- chiamate strumenti e retry;
- interventi umani;
- rispetto di permessi e budget;
- chiarezza per persone non tecniche;
- novelty e diversità;
- confidenza statistica.

La UI mostra la frontiera Pareto; non comprime obiettivi incompatibili in un unico punteggio opaco. Profili owner possono privilegiare Qualità, Velocità, Locale, Economia, Robustezza o Bilanciato.

## 10. Modello dati

Entità versionate:

- `ImprovementOpportunity`
- `EvolutionCampaign`
- `Population`
- `Genome`
- `Mutation`
- `Lineage`
- `Experiment`
- `Trajectory`
- `EvaluationSuite`
- `FitnessProfile`
- `ParetoFront`
- `Candidate`
- `EvidencePackage`
- `CanaryDeployment`
- `PromotionDecision`
- `RollbackRecord`
- `LearnedLesson`

Un `Genome` descrive in forma riproducibile prompt, modelli, agenti, memoria, strumenti, workflow, parametri, permessi richiesti e hash delle dipendenze.

## 11. Evidence Package

Ogni candidata contiene:

- ipotesi e opportunità di origine;
- Champion e diff;
- lineage;
- ambiente e versioni;
- dataset e separazione degli split;
- risultati grezzi e aggregati;
- valutatori e affidabilità;
- intervalli/confidenza disponibili;
- regressioni e prove contrarie;
- tempo, costo e risorse;
- condizioni di validità;
- rischi e limiti;
- piano canary;
- trigger e procedura di rollback.

## 12. UI

### Modalità semplice

- opportunità rilevate;
- campagne in corso;
- miglioramento stimato e osservato;
- confronto Prima/Dopo;
- candidata consigliata;
- spiegazione “Perché è migliore?”;
- prova con un caso owner;
- `Approva`, `Continua a provare`, `Rifiuta`, `Ripristina`;
- safe-stop persistente.

### Modalità esperta

- Arena evolutiva;
- Lineage Graph;
- popolazioni e nicchie;
- traiettorie;
- frontiera Pareto;
- dataset e contaminazione;
- metriche/confidenza;
- valutatori;
- budget e risorse;
- shadow/canary;
- configurazione completa.

Controlli minimi: `Trova cosa migliorare`, `Avvia evoluzione`, `Ottimizza questa funzione`, `Crea varianti`, `Combina le migliori`, `Aumenta diversità`, `Genera test`, `Avvia shadow`, `Promuovi`, `Congela`, `Ripristina`, `Spiega`, `Interrompi tutto`.

## 13. Permessi e autonomia

Il livello predefinito è Autonomo sorvegliato. Missione autonoma è selezionabile per campagna. L'owner configura:

- componenti modificabili;
- modelli e provider;
- strumenti e capability;
- filesystem/worktree;
- rete;
- memoria leggibile e scrivibile;
- budget e risorse;
- durata e generazioni;
- ambiti adottabili automaticamente;
- soglie shadow/canary;
- approvatori.

Credenziali, ampliamenti di permesso, pubblicazione, spesa non preautorizzata e promozione stabile/globale richiedono conferma.

## 14. Errori e recupero

- Crash: campagna riprende da checkpoint senza duplicare effetti.
- Valutatore indisponibile: risultato resta incompleto, non promosso.
- Budget esaurito: pausa con popolazione preservata.
- Drift: candidata sospesa e rivalutata.
- Canary degradato: stop e rollback automatico.
- Dataset contaminato: campagna invalidata, non cancellata.
- Variante non riproducibile: esclusa dalla promozione.
- Conflitto di permessi: stop con richiesta esplicita, nessun ampliamento automatico.
- Safe-stop: termina nuovi dispatch, interrompe quando sicuro e conserva evidenze.

## 15. Test e accettazione

Il sottosistema è accettato quando:

- rileva un'opportunità da evidenze reali;
- crea una campagna riproducibile;
- genera una popolazione diversa;
- conserva lineage di successi e fallimenti;
- impedisce effetti della sandbox sullo stabile;
- valuta su split separati e casi mai visti;
- mostra una frontiera Pareto e specialisti di nicchia;
- produce Evidence Package completo;
- esegue shadow e canary;
- impedisce promozione globale senza owner;
- effettua rollback su degrado;
- riprende dopo riavvio;
- rispetta permessi della memoria gerarchica;
- espone ogni funzione dalla UI;
- dimostra assenza di placeholder e test browser richiesti non saltati.

## 16. Integrazioni

- Prompt Architect/Laboratory: varianti e valutazioni di prompt.
- Memory System: traiettorie, lezioni e lineage con scope e ACL.
- Test Center: dataset, replay, metriche e failure museum.
- Governor: piani, permessi, gate e safe-stop.
- Capability Hub/Skill Studio: varianti di skill e strumenti.
- AI Architecture Studio: genome grafici e architecture discovery.
- Workbench/Git: worktree, diff, test e review del ciclo profondo.
- OpenTelemetry GenAI: trace, metriche ed eventi correlati.
- Activity/Health Center: progresso, risorse, drift e recupero.

## 17. Vincoli di implementazione

- Provider-agnostic e local-first.
- Un'unica autorità per versioni, esperimenti e promozioni; nessun registro parallelo.
- Contratti tipizzati e migrazioni versionate.
- Backend, UI, test e documentazione nello stesso incremento.
- Nessun flusso normale richiede terminale o JSON.
- Test mirati durante TDD e gate completo alla fine.
- Il piano esecutivo sarà creato dopo approvazione di questa specifica e inserito dopo i piani già approvati.
