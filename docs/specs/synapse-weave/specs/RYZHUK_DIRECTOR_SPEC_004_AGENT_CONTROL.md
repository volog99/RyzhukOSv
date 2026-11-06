# SPEC 004 — Ryzhuk Agent Director: scelta, assegnazione e continuità dei lavori

**Data:** 2026-11-06 · **Stato:** design, non implementato · **Versione:** 0.2  
**Dipendenze:** SPEC 001/002/003 · **Priorità:** P0

## 0. Cosa deve fare

L'utente invia **una richiesta sola**: «sviluppa questa funzionalità». Il Director costruisce il percorso obiettivo → analisi → SPEC → task → implementazione → test → revisione → integrazione, sceglie gli agenti o rispetta le scelte dell'utente, monitora stato reale e prosegue i task dipendenti quando quelli precedenti sono verificati. L'utente non inoltra manualmente messaggi tra Claude, GPT e gli altri.

Il Director **non inventa attività completate**. Ogni evento `COMPLETE` richiede un artefatto e un gate verificabile, non semplicemente un messaggio «fatto» del modello.

## 1. Quattro modalità

- `MANUAL`: l'utente seleziona agenti/modelli, ruoli e autorizzazioni. Il sistema fa enforcement di compatibilità e sicurezza, ma non cambia il modello scelto senza permesso.
- `AUTO`: l'orchestratore seleziona agenti con capacità, tariffe/limiti attuali, privacy, benchmark verificati, disponibilità e dipendenze.
- `HYBRID`: l'utente blocca ruoli strategici (`spec = Claude`, `code = Codex`) e lascia flessibili revisore e tester.
- `ADVISORY`: il Director prepara piano, preventivo e shortlist, ma non esegue fino a un'autorizzazione esplicita.

Ogni task ha `selection_reason` e `selected_by: owner|director`; chiunque controlli il pannello sa perché un modello è stato coinvolto.

## 2. Registro di capacità reali (capability registry)

Schema per provider/adapter:

```yaml
adapter_id: claude-cli-primary
provider: anthropic
runtime: external_cli
model_or_profile: configured_by_owner
capabilities:
  repository_read: true
  propose_patch: true
  run_tests: false
  tool_calls: subject_to_runtime
  event_stream: adapter_dependent
operational:
  can_spawn_programmatically: verify_at_installation
  resumable_session: verify_at_installation
  credential_scope: dev-only
  data_residency: external-provider
limits:
  currency: EUR
  measured_cost_per_call: nullable
  monthly_quota_remaining: nullable
state: UNKNOWN_UNTIL_PROBED
```

**Avvertenza abbonamenti:** possedere un abbonamento ChatGPT/Claude non implica poter orchestrare illimitatamente i modelli tramite API o CLI, né che l'uso sia contabilizzato come una API a consumo. La compatibilità dei singoli SDK e delle licenze va verificata per ogni adapter e modalità di accesso. I costi «non misurabili» rimangono `unknown`, non `zero`.

## 3. Grafo dei lavori (Feature DAG)

```text
REQUEST
  → INVENTORY (analisi file e dipendenze)
  → SPEC_DRAFT → SPEC_REVIEW → SPEC_APPROVED
  → PLAN_TASKS
        ├── TASK_BACKEND ──┐
        ├── TASK_FRONTEND ─┼→ INTEGRATION_CANDIDATE
        ├── TASK_TESTS   ──┘          ↓
        └── TASK_SECURITY_REVIEW ─→ VERIFY_ALL
                                      ↓
                                 OWNER_GATE?
                                      ↓
                                CANONICAL_COMMIT
                                      ↓
                                 REPORT + MEMORY
```

I vertici sono versionati. Una task avviabile è `READY` solo quando tutte le dipendenze richieste sono in stato `ACCEPTED` con receipt valide sullo snapshot pertinente.

## 4. Stati e responsabilità

| Stato | Definizione | Reazione |
|---|---|---|
| `PLANNED` | descritto, non assegnato | stimare risorse |
| `READY` | prerequisiti soddisfatti | selezionare agente |
| `LEASED` | assegnazione con fencing token | attesa avvio |
| `RUNNING` | heartbeat + attività verificabile | monitoraggio |
| `PROPOSED` | patch/artefatto IBCT ricevuto | gate preliminari |
| `VERIFYING` | test indipendenti | attesa receipt |
| `ACCEPTED` | outcome validato per task | sblocca dipendenti |
| `BLOCKED` | conflitto, permesso, input mancante | sospendi e apri ticket |
| `RETRYABLE_FAILED` | errore temporaneo con retry consentito | backoff e nuovo lease |
| `TERMINAL_FAILED` | fallimento non recuperabile | report e scelta umana |
| `CANCELLED` | revoca proprietario | terminare, conservare audit |

`COMPLETE` mostrato nell'interfaccia è una vista derivata da `ACCEPTED`, mai uno stato scelto dall'agente. I receipt scaduti fanno diventare `NEEDS_REVERIFY` i risultati che dipendono da essi.

## 5. Algoritmo di assegnazione (politica deterministica prima dei modelli)

1. Filtrare adapter non raggiungibili, senza permessi o con data residency incompatibile.
2. Rispettare vincoli espliciti dell'utente; un agente obbligatorio non disponibile produce `BLOCKED` o richiesta di sostituzione.
3. Stimare competenze tramite test comparabili e storico **dello stesso tipo di attività**; se insufficienti, marcare confidenza bassa.
4. Calcolare valore atteso della suddivisione: `beneficio_temporale - overhead_comunicazione - overhead_test - costo_rischio`.
5. Usare **un solo agente** quando la parallelizzazione non mostra vantaggio atteso sufficientemente grande.
6. Separare, quando fattibile, sviluppatore da verificatore di sicurezza e da promotore della revisione.
7. Allocare budget e lease prima di avviare; rispettare concorrenza CPU/RAM/token.
8. Tracciare decisione, score, dati e versione dell'algoritmo, per poterla spiegare.

Non usare un'LLM per decidere permessi sensibili; la policy deve essere valutata da un motore deterministico.

## 6. Continuità automatica e heartbeat

- `heartbeat` con scadenza e progress cursor per worker, non per sola chat.
- Il task lease utilizza `fencing_token` crescente: se un worker sparisce, un altro può subentrare; il vecchio worker non può confermare risultati obsoleti.
- Salvataggio periodico di checkpoint: input snapshot, task ID, progress event, patch depositate, costi contabilizzati, versioni strumenti.
- In caso di riavvio, ricaricare soltanto stati confermati nel journal; niente doppia esecuzione irreversibile senza idempotenza.
- Retry con backoff e limite; incidenti ripetuti bloccano l'agent adapter difettoso.
- Un task accettato rilascia in automatico i successori `READY` senza chiedere all'utente di riavviare la pipeline.
- Se l'utente interrompe l'incarico, propagare cancellazione a nuovi dispatch; i worker non raggiungibili sono revocati mediante token/lease.

## 7. Budget manager e gestione della spesa

Distingue: `api_billed`, `subscription_usage_unknown`, `local_cpu_cost_estimate`, `cloud_rental`, `integration_overhead`. Non sommare valori sconosciuti a zero.

Regole MVP: limiti per feature e giornata, massimale per API, massimale di nuovi worker e limite di tentativi. La spesa API passa attraverso un account di controllo; esposizione costi/estimate in euro solo se prezzo e cambio sono noti, altrimenti mostra valuta originale ed eventuale intervallo.

La previsione è `estimate`, la fattura osservata è `actual`; UI non deve confonderle. Se la previsione supera il residuo, non lancia task. Un margine di sicurezza lascia spazio alla revisione finale. L'autorizzazione a spendere oltre il tetto richiede proprietario.

## 8. Trattamento delle dipendenze tra task

Ogni `work_unit` definisce:
- `requires`: un insieme di esiti approvati (`spec:hash`, `tx:commit`, `gate:receipt`);
- `reads`: path, symbol, cell, SPEC e relative revisioni;
- `writes`: path/symbol previsti;
- `produces`: artefatti e gate obbligatori;
- `invalidates`: task o receipt da rifare se un input cambia.

Il Director mantiene un grafo causale: alla revisione di `create_booking`, i task che dipendono dalla vecchia firma vengono marcati `STALE` o `RECHECK_REQUIRED`. Non si cancella automaticamente un risultato: si registra che la sua prova non è più valida sulla revisione corrente.

## 9. Adapter runtime: separazione fondamentale

Ogni runtime deve implementare (direttamente o con wrapper) le operazioni `probe`, `start`, `get_status`, `cancel`, `get_artifacts`, `get_usage` e `resume_if_supported`. Non si assumono API disponibili: per runtime con sola CLI locale il wrapper osserva processo, file sandbox e log; per API gestite usa il meccanismo ufficiale documentato.

**Non aggirare** limiti di provider o controlli d'accesso. È vietato riportare `RUNNING` solo perché è stato inviato un prompt; occorre prova che la sessione/worker sia effettivamente attiva.

## 10. Pannello operatore (italiano)

**Scheda Feature**: obiettivo, SPEC congelata, scadenza, budget, passaggi, numero revisioni.  
**Scheda Team**: agenti attivi, modello, responsabilità, task, file letti e modifiche proposte, heartbeat, attività recente.  
**Scheda Collaborazione**: collisioni su file/simboli, branch temporanei, candidati, test.  
**Scheda Decisioni**: approvazioni pendenti, selezione manuale, cambio modello, pausa/resume/cancel.  
**Scheda Costi**: usage noto, stimato, sconosciuto, risparmio vs baseline, overhead della collaborazione.

Ogni campo ha un testo esplicativo breve; le attività bloccate spiegano quale prova o permesso manca.

## 11. Interfacce con Synapse e Weave

```text
synapse.acquire_attention(task_id, scope, token_budget) -> snapshot+cells
weave.open_session(task_id, head_revision) -> view
weave.propose(transaction) -> proposal_id
weave.verify(proposal_id) -> receipts
weave.promote(proposal_id) -> revision | conflict
synapse.record_result(task_id, revision, receipts, token_actuals) -> cell_version
```

La sessione di modello resta separata dal runtime: il Director non pretende di manipolare il pensiero interno del modello. Può chiedere al modello di ricaricare il contesto al checkpoint successivo.

## 12. Test di accettazione

`DIR-01` Scelta MANUAL rispettata; fallback senza consenso vietato.  
`DIR-02` Modalità AUTO attiva un solo worker per task seriale.  
`DIR-03` Sottotask con dipendenze indipendenti eseguono in parallelo senza doppie patch.  
`DIR-04` Task `ACCEPTED` sblocca i successori senza input manuale.  
`DIR-05` Worker morto viene rilevato e riassegnato senza doppio commit.  
`DIR-06` Worker vecchio respinto con fencing token scaduto.  
`DIR-07` Budget insufficiente ferma dispatch e non chiama API.  
`DIR-08` Uso abbonamento non misurabile appare «sconosciuto», non «gratis».  
`DIR-09` Cambio SPEC invalida risultati dipendenti senza perdere artefatti.  
`DIR-10` Stop dell'utente impedisce nuovi task e revoca permessi worker.  
`DIR-11` Agente termina con testo «finito» ma senza artefatti: non passa `ACCEPTED`.  
`DIR-12` Report finale mostra costi misurati, test e file effettivamente modificati.

## 13. Vincoli del MVP

Implementazione possibile come servizio Python + SQLite locale + coda interna, adapter CLI/API separati. Non richiede Temporal, NATS, Kubernetes o GitHub Actions. Valutare una migrazione a una macchina a stati/workflow esterna solo se la complessità di recovery e concorrenza lo giustifica, confrontandola con il carico reale.