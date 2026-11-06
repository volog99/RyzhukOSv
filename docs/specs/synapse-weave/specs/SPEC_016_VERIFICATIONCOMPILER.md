# SPEC 016 — Verification Compiler — Prove generate dagli obblighi

**Codice:** `VERIFICATIONCOMPILER` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** prototipabile · **Priorità:** P1

> **Promessa verificabile:** Compilare requisiti e rischi in un piano di test con controesempi, collegato a revisioni e ricevute, senza scambiare test verdi per verità universale.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Differenza rispetto a TrustGate 006 e testing esistente
Hypothesis, test property-based, metamorphic test e ricerca sulle specifiche auto-generate esistono già. TrustGate esegue e certifica gate, mentre **Verification Compiler decide quale dimostrazione manca**, suggerisce un test discriminante e crea un piano di verifica per una modifica specifica. Integra SpecDNA + Synapse + Weave + DisputeLab: dai requisiti critici identifica contratti incompleti, non si limita a lanciare una suite preesistente.

## 2. Artefatto Verification Plan
`plan_id`, `spec_rev`, `candidate_rev`, `changed_symbols`, `affected_requirements`, `risk_classes`, `mandatory_gates`, `proposed_properties`, `metamorphic_relations`, `counterexample_search`, `generated_tests`, `execution_receipts`, `gaps`, `review_state`.
Qualsiasi `generated_test` ha un `oracle_source` indipendente (requisito approvato, algoritmo di riferimento verificato, proprietà matematica o decisione owner). Test generati dal codice da verificare **senza fonte indipendente** sono esplorativi e non certificano.

## 3. Processo di compilazione
1. Da Weave riceve patch, hash head, diff AST, dependency graph.
2. SpecDNA risolve requisiti coinvolti; Synapse fornisce risultati e test ancora validi.
3. Classifica rischio per tipo di modifica (autorizzazione, denaro, storage, concorrenza, input, configurazione, non-funzionale) con regole prima di modelli.
4. Costruisce `required_gates` non riducibili (unit, integration, security per profilo, regression, property), poi propone i test mancanti.
5. Genera, entro sandbox e budget, test property-based e metamorfici pertinenti. Gli agenti possono scriverli, ma un verificatore li valida rispetto all'oracolo approvato.
6. Esegue suite selezionata con un runner distinto dall'agente autore; conserva digest ambiente, comando, exit code, log firmato/hash.
7. Valuta `complete|partial|missing|inconclusive` **per requisito**, non soltanto `tests_passed: true` globale.
8. Se emerge un controesempio, produce repro minimo e richiama Director a correzione; se manca evidenza per requisito critico, gate blocca.

## 4. Esempio concreto
Una patch riduce il numero di query in una funzione di prenotazione. I test unitari passano, ma il Compiler sa dalla SPEC che la funzione deve essere idempotente e rispettare il fuso orario. Genera verifiche `duplicate request under concurrent transactions` e `DST transition`, con fixtures e oracoli approvati. Se la suite si rivela non discriminante, report `gap`; non inventa un risultato positivo.

## 5. API e integrazione
`POST /verify-compiler/plan`, `POST /verify-compiler/{id}/propose-tests`, `POST /verify-compiler/{id}/run`, `GET /verify-compiler/{id}/coverage`, `POST /verify-compiler/{id}/challenge`.
TrustGate consuma `{plan_hash, candidate_rev, test_run_receipts, uncovered_critical_requirements, provenance}`. Ogni cambio del candidato invalida la corrispondente ricevuta salvo equivalenza dimostrata e policy esplicita.

## 6. Controllo dell'inflazione di test
Eseguire in ordine: static analysis e check a basso costo -> test obbligatori -> prove mirate -> stress/benchmark se rischio lo richiede. I test selettivi non sostituiscono un full-suite pre-release definito da policy. Un budget esaurito produce `INCOMPLETE`, non `GREEN`.

## 7. Test di accettazione
`VC-01` Diff con rischio auth impone check di autorizzazione non eliminabile da un LLM.
`VC-02` Test scritto usando solo l'output del codice difettoso non vale come oracle indipendente.
`VC-03` Un test che fallisce genera counterexample riproducibile con input hash.
`VC-04` Candidate revision nuova rende obsolete le receipt non più pertinenti.
`VC-05` Requirements senza prova sono visibili nel pannello come missing.
`VC-06` Nessun budget per test critici produce BLOCKED, non successo.
`VC-07` Confronto vs full test suite e unit-only: difetti individuati, costo test, tempo, false positivities, missed defects.

## 8. Non-obiettivi
Non promettere proof formali per codice Python arbitrario. Un risultato empirico vale solo per i test effettivamente eseguiti; la correttezza universale richiede assunzioni e strumenti specifici.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.