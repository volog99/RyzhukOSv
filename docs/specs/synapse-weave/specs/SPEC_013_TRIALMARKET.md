# SPEC 013 — TrialMarket — Economia degli esperimenti AI

**Codice:** `TRIALMARKET` · **Versione:** 0.3-draft · **Data:** 2026-11-06 · **Maturità:** prototipabile · **Priorità:** P1 con Director 004

> **Promessa verificabile:** Il sistema compra informazioni, non opinioni: assegna un micro-budget a prove concorrenti e ferma gli esperimenti che non giustificano i costi.

**Stato:** specifica di ricerca. Nessuna funzionalità di questa SPEC è dichiarata implementata in Ryzhuk OS. Originalità della combinazione proposta, non esclusività mondiale dimostrata.

## 1. Differenza dal Budget Manager 004
Director stabilisce chi lavora e un budget massimo. TrialMarket decide **se vale la pena sperimentare** prima di impegnare il resto del budget, tenendo conto delle incertezze, degli esiti empirici e del costo marginale di un nuovo esperimento. Ricerca collegata: DSPy optimizer e OpenEvolve; la semplice ottimizzazione con trial non è nuova. La combinazione proposta è un *mercato di esperimenti di sviluppo* tra agenti disomogenei, su prove confrontabili, con stop-loss deterministico e contabilità unknown-safe.

## 2. I contratti
`proposal = {proposal_id, task_id, candidate_agent, measurable_hypothesis, planned_probe, expected_value_band, max_new_spend, max_runtime, stop_rule, required_permissions}`.
`allocation = {trial_id, proposal_id, authorized_budget, policy_hash, start_revision, experiment_receipt, actual_spend, outcome}`.
Una proposta priva di ipotesi falsificabile o metrica verificabile non può consumare budget sperimentale (solo studio read-only a costo locale ammesso dalla policy).

## 3. Algoritmo conservativo
- Definire baseline monomodello/monostrategia prima di ottimizzare.
- Assegnare un budget `EXPLORE` limitato a prove brevi con confronto apples-to-apples.
- Se qualità è non misurabile, stato `INCONCLUSIVE`; non usare punteggi arbitrari del LLM come risultato.
- Valutare valore informativo (quali scelte vengono eliminate da ogni test) e costo marginale, non solo «chi risponde prima».
- Mantieni quota di esplorazione limitata e configurabile per evitare lock-in prematuro; nessuna prova a pagamento se limite raggiunto.
- Scegliere il piano migliore soltanto se supera requisiti minimi; in assenza di candidati idonei blocco/manual review.

## 4. Budget e privacy
Separare `api_invoice`, `subscription_unknown`, `local_compute_estimate`, `cloud_invoice`; quantità `unknown` non deve essere sommate a zero. Nessun superamento automatico massimali; mutazioni con side effect richiedono approvazioni TrustGate. Evitare che un agente monopolizzi il budget proponendo migliaia di prove equivalenti: dedup su signature di test e limite proposals per task.

## 5. Esempio applicato
Feature nuovo report: `Claude per architettura + AI locale per test` contro `Codex tutto` contro `Claude tutto`. Test A/B: stessa SPEC, stesso snapshot, stesse fixture, stesso gate, prove ripetute. TrialMarket sceglie se aprire test ulteriori in base a incertezza e margine; i prezzi dei piani ad abbonamento non sono inventati.

## 6. API
`POST /trials/propose`, `POST /trials/approve-budget`, `POST /trials/run`, `GET /trials/{id}/evidence`, `POST /trials/{id}/stop`, `GET /trials/recommendations`.
Ogni decisione include `decision_reason`, `policy_rev`, `alternatives`, `observed_metrics`, `uncertainty`.

## 7. Test di accettazione
`TM-01` Piano più economico ma con gate falliti non vince automaticamente.
`TM-02` Costo sconosciuto appare unknown, non zero.
`TM-03` Preventivo > budget residuo blocca qualsiasi dispatch a pagamento.
`TM-04` Retry non addebita due volte lo stesso evento di ledger.
`TM-05` Due candidati statisticamente indistinguibili producono incertezza, non falsa superiorità.
`TM-06` Limite esperimenti e limite temporale causano stop effettivo e audit.
`TM-07` Su N task ripetuti misurare costo totale *incluso* probing vs policy Director-only, difetti residui e latenza.

## 8. Non-obiettivo
TrialMarket non guadagna o movimenta denaro. Non deve aprire conti, eseguire pagamenti autonomi o cercare scorciatoie ai termini d'uso dei provider.

## Regole comuni, vincoli e confini
- Integrarsi con SPEC 001–007 tramite `project_id`, `task_id`, `spec_rev`, `head_rev`, `policy_rev`, hash dei payload e riferimento all'evidenza.
- Il sistema non può attribuire ai modelli accesso ai loro ragionamenti interni privati, né riprodurre uno stato computazionale che l'API non espone.
- Ogni nuova capacità parte con flag `disabled`; l'attivazione richiede policy proprietario e compatibilità con TrustGate.
- Nessun agente può promuovere il proprio risultato direttamente alla revisione canonica; l'eventuale modifica passa per Weave e gate indipendenti.
- Componenti con effetto esterno (spesa, deploy, messaggi, pubblicazione, credenziali, modifica del codice di Ryzhuk OS) rimangono soggetti ai permessi espliciti del proprietario.
- Dati non autorizzati o segreti non possono essere inoltrati a un modello cloud; controllo di scope prima del recupero dati e di ogni invocazione.
- MVP su singolo host con SQLite WAL + storage per hash; nessuna dipendenza obbligatoria da GitHub Actions o da nuovi servizi SaaS.