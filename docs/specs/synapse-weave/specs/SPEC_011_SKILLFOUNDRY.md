# SPEC 011 — SkillFoundry — Fonderia di capacità native

**Codice:** `SKILLFOUNDRY` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** rischio alto, sandbox obbligatoria · **Priorità:** P2

> **Promessa verificabile:** Trasformare sequenze ripetitive di lavoro in nuove funzioni interne testate e revocabili, senza fidarsi del codice generato dagli agenti.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Ricerca e novità circoscritta
Voyager, ASPIRE e OpenEvolve dimostrano che agenti possono costruire biblioteche di skill e ottimizzare codice in cicli di feedback. La proposta **non** è «l'agente scrive un plugin»; è un sistema che rileva opportunità **solo da trace autorizzati**, propone una capacità nativa, verifica miglioramenti su un corpus indipendente e la promuove con una *licenza di uso locale, revocabile, legata a hash e permessi*. Le capacità non diventano affidabili solo perché un modello le ha scritte.

## 2. Ciclo operativo
`OBSERVE -> OPPORTUNITY -> DESIGN -> BUILD_QUARANTINED -> STATIC_CHECK -> ADVERSARIAL_TEST -> BENCHMARK -> OWNER_REVIEW -> CANARY -> ACTIVE|REJECTED|REVOKED`.
Osservare almeno N ripetizioni configurabili e calcolare una stima del tempo/costo risparmiabile. L'utente può proporre direttamente una skill senza attendere N eventi. Il candidato nasce senza rete, filesystem in scrittura o segreti, a meno che il profilo di prova non accordi privilegi specifici in sandbox.

## 3. Contratto Capability Capsule
Campi: `capsule_id`, `source_trace_refs`, `source_license_refs`, `input_schema`, `output_schema`, `declared_effects`, `resource_caps`, `code_hash`, `eval_suite_hash`, `permissions`, `approval_ref`, `expiry`, `rollback_id`, `state`.
Distingue componenti: `procedure` (descrizione), `implementation` (codice nativo), `manifest` (permessi), `evals` (metriche), `provenance` (origine e licenze). L'artefatto compilato è identificato da hash; cambiare una riga invalida l'approvazione.

## 4. Creatività vincolata
Il sistema può combinare procedure esistenti, generare una implementazione nuova o usare esempi permessi. La funzione finale **non** ha dipendenze runtime non dichiarate; la distinzione tra *nessuna dipendenza esterna* e *nessun obbligo di licenza* è obbligatoria. Per operazioni ricorrenti ad alto privilegio è preferibile una pipeline composta da comandi con input validati, non codice dinamico libero.

## 5. Esempio Ryzhuk OS
Gli agenti eseguono spesso `test -> estrai errori -> classifica -> genera report italiano -> notifica Director`. SkillFoundry propone `compile_gate_report`, la implementa come modulo Python interno con JSON input, output deterministico e test. Se produce report identici per 100 fixture, senza segreti e a costo inferiore, il proprietario può abilitarla; nessuna auto-modifica del core senza approvazione.

## 6. Difese
- Test indipendenti dal modello che ha generato la skill; corpus holdout costruito prima della proposta quando possibile.
- Vietato usare segreti reali nei test. Controlli dipendenze, licenze, comandi shell, rete, read/write path, subprocess, update, auto-escalation.
- Penalizzazione rischio di overfitting: holdout e regressioni; non promuovere una capacità che supera solo test scritti dal suo autore.
- Rollback atomico verso versione precedente; stop immediato di capsule compromesse; fallimenti riutilizzabili solo come FailureVaccine 012 **dopo** conferma indipendente.

## 7. API
`POST /foundry/opportunities`, `POST /foundry/candidates`, `POST /foundry/{id}/evaluate`, `POST /foundry/{id}/request-approval`, `POST /foundry/{id}/activate`, `POST /foundry/{id}/revoke`.
L'attivazione richiede `approval_ref` e un manifest immutabile corrispondente a `code_hash`.

## 8. Test di accettazione
`FND-01` Modulo senza manifest valido non viene caricato.
`FND-02` Modulo con codice modificato dopo approvazione è rifiutato.
`FND-03` Sandbox prova a leggere segreto: operazione negata e evento registrato.
`FND-04` Regressione su holdout impedisce canary e promozione.
`FND-05` Due versioni: rollback ripristina quella approvata senza perdita delle prove.
`FND-06` Benchmark riporta tempo, token, CPU e spesa rilevabile; non presume guadagno automatico.
`FND-07` Prova che auto-escalation dei privilegi non è possibile per capsule runtime.

## 9. Rollout
Fase 1: individuazione di pattern e proposta, senza esecuzione di codice generato. Fase 2: codice Python in sandbox offline. Fase 3: modulo nativo con supervisione. **Non** partire con autoriproduzione di plugin dotati di accesso Internet o scrittura su produzione.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.