# SPEC 009 — FutureFork — Laboratorio controfattuale multi-agente

**Codice:** `FUTUREFORK` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** sperimentale integrabile · **Priorità:** P2 laboratorio

> **Promessa verificabile:** Prima di accettare una decisione tecnica, confrontare rami alternativi nello stesso snapshot e riportare prove, rischio e consumo.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Ricerca e novità circoscritta
Le tecnologie di snapshot/replay, StateFork, Simulti e debugging controfattuale mostrano che riavvolgere o simulare ambienti *esiste già*. La differenza progettata è utilizzare il **grafo causale Synapse**, la **stessa SPEC congelata**, **identica prova indipendente** e il **costo reale per candidato** per decidere quale **patch canonica** proporre, lasciando traccia del motivo della scelta. Non promette fedeltà perfetta agli effetti reali.

## 2. Oggetti e invarianti
`fork_case = {case_id, baseline_rev, spec_rev, seed_set, blocked_effects, policies, candidates[], gate_profile}`.
`candidate = {proposal_id, strategy_id, agent_id, local_snap, resource_ceiling, experiment_report}`.
Nessun fork può possedere privilegi superiori alla sandbox di origine. Ogni esperimento conserva il checkpoint iniziale con digest; effetti esterni vengono *mockati o negati*, non duplicati sul servizio reale.

## 3. Procedura
1. Una decisione contestata (es. risoluzione idempotenza prenotazioni) viene trasformata in domanda testabile: almeno due strategie.
2. Weave congela head, SPEC, lockfile, fixture e scenario di test; hash dell'ambiente.
3. Si aprono N workspace isolati, ognuno con `effect_budget=0` per rete, pagamenti, invio email o modifiche produzione.
4. Director assegna agenti secondo budget e disponibilità; generazioni e artefatti restano tracciati separatamente.
5. Ogni fork esegue *gli stessi* test/regressioni e scenari avversari; raccoglie risultati, limiti e costi.
6. Il comparatore definisce frontiera di Pareto: qualità verificata, costo effettivo, tempo, complessità manutentiva e rischio. Gli esiti `unknown` non diventano `passed`.
7. Il proprietario o la policy sceglie il candidato; il candidato passa comunque il TrustGate canonico al momento della promozione. Non si promuovono automaticamente modifiche di produzione.

## 4. Anti-illusioni del replay
- Un modello remoto non è necessariamente deterministico: `same seed` non equivale a `same answer`; confrontare artefatti, non parole.
- Quando un tool consulta web, ora, pagamenti o dati mobili, salvare output **con timestamp** se le policy lo consentono; altrimenti risultato `NOT_REPLAYABLE`.
- Le chiamate reali esterne vengono interrotte o emulate; `shadow_pass` non dimostra che l'ambiente produzione si comporterà identicamente.
- Ogni fork ha TTL, memoria RAM/CPU quota e distruzione controllata; nessun `rm` automatico fuori da workspace registrati.

## 5. API
```text
POST /futurefork/cases   -> {baseline_rev, spec_rev, candidate_strategies, budget, effect_policy}
POST /futurefork/{id}/run -> experiment_batch_id
GET  /futurefork/{id}/compare -> ranked_candidates + inconclusive + receipts
POST /futurefork/{id}/nominate -> proposed_weave_tx (NON commit)
```

## 6. Esperimento dimostrativo
`create_booking`: strategia A = chiave idempotenza, B = vincolo DB, C = entrambi. Scenari deterministici: richieste duplicate concorrenti, restart a metà transazione, timeout. Criterio: zero doppie prenotazioni negli scenari testati; se due strategie passano, riferire costo/manutenzione e non inventare una vincitrice.

## 7. Test di accettazione
`FF-01` Ogni fork parte dal medesimo hash di codice, SPEC e fixture.
`FF-02` Tentativo di inviare email o pagamento è intercettato e non produce effetti esterni.
`FF-03` Ramo con risultati non riproducibili è marcato inconclusivo, non migliore.
`FF-04` Fallimento/timeout di un ramo non altera gli altri né la head canonica.
`FF-05` Report distingue consumi misurati, stimati, sconosciuti e non monetari.
`FF-06` Promozione richiede nuovo CAS e receipt valida sulla revisione ancora corrente.
`FF-07` Esperimento su 10 scenari ripetibili: confrontare risultato, errore di previsione e overhead vs sviluppo sequenziale.

## 8. MVP ridotto
Due rami locali + fixture deterministiche + test di progetto + report JSON. Nessuna simulazione artificiale di internet, banca o utenti esterni. Solo dopo un R&D di fedeltà valutare strumenti di snapshot più ampi.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.