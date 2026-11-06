# SPEC 014 — DisputeLab — Tribunale delle ipotesi falsificabili

**Codice:** `DISPUTELAB` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** prototipabile · **Priorità:** P1

> **Promessa verificabile:** Quando agenti diversi dissentono, non vince la maggioranza: il sistema cerca l’esperimento più economico che potrebbe smentirli.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Problema e ricerca
Multi-agent debate e verifica epistemica esistono. I modelli possono anche concordare sullo stesso errore. La nuova combinazione è un **arbitro epistemico basato su evidenze verificabili**, strettamente integrato con FutureFork e SpecDNA: il disaccordo diventa una *questione con condizioni di falsificazione* e un budget massimo, prima di generare altre opinioni.

## 2. Dati della controversia
`case_id`, `spec_rev`, `claims[]`, `claim_sources`, `claim_status`, `discriminating_tests[]`, `decision_policy`, `budget`, `resolution`, `open_questions`.
Ogni `claim` dichiara: fatto o ipotesi, fonte, data di validità, condizioni verificabili, possibile controesempio, correlazioni tra agenti. Non assegnare più peso a due modelli che hanno copiato lo stesso output: lineage dei riferimenti per prevenire falso consenso.

## 3. Metodo di risoluzione
1. Synapse rileva due affermazioni mutuamente incompatibili riferite allo stesso requisito/versione.
2. Normalizza le due claim in linguaggio testabile: `claim A`: doppio retry sicuro, `claim B`: doppio retry genera duplicati.
3. Un terzo agente o una procedura genera **un singolo test discriminante**. Non usare un giudizio del solo LLM come prova.
4. Se il test è sicuro e sotto budget, eseguirlo in sandbox con runner indipendente.
5. Applicare regola deterministica: claim supportata da receipt valida, contraddetta, oppure `UNRESOLVED`. Le ipotesi senza osservabili rimangono aperte e richiedono decisione umana se bloccano la SPEC.
6. Pubblicare risultato nel CIR 008, invalidando solo cell/requisiti pertinenti; mantenere prova e linee di provenienza.

## 4. Correlazione e qualità dell'evidenza
Una votazione 3:1 **non** dimostra verità. Un test che passa dimostra soltanto che quella implementazione ha superato quel test nello snapshot indicato. Se il test non separa i candidati, non consumare budget in un ciclo infinito di dibattiti. In caso di `UNRESOLVED`, Director può scegliere la strategia conservativa che non viola un requisito critico, oppure bloccare e chiedere all'utente.

## 5. API e grafo
`POST /disputes/open`, `POST /disputes/{id}/claim`, `POST /disputes/{id}/test-proposal`, `POST /disputes/{id}/execute`, `GET /disputes/{id}/resolution`.
`resolution` include `{status: supported|refuted|inconclusive|human_decision, evidence_refs, scope, expires_on_dependency_change}`.

## 6. Esempio
Claude sostiene che un `asyncio.Lock` locale evita doppie prenotazioni; Codex sostiene che su due processi non protegge. Un test con due processi separati, stessa chiave e DB comune fornisce evidenza riproducibile per la versione provata. Non serve far discutere i modelli altre 20 volte.

## 7. Test di accettazione
`DIS-01` Tre agenti ripetono la stessa claim senza prove: caso resta unresolved.
`DIS-02` Un test non pertinente non può chiudere la disputa.
`DIS-03` Una prova su revisione vecchia non accredita una revisione nuova.
`DIS-04` Test in sandbox fallito produce counterexample con input riproducibile.
`DIS-05` Consumati i budget, il caso non genera automaticamente nuove chiamate.
`DIS-06` Citazioni a fonti non autorizzate non finiscono nella vista degli altri agenti.
`DIS-07` Confronto con dibattito libero: costo, bug rilevati, tempo fino a verifica reale.

## 8. Collegamenti
DisputeLab non prende il posto di un test runner (TrustGate 006), né risolve i conflitti di merge (Weave 005): fornisce un *fatto* o uno stato `unresolved` che può orientare il merge.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.