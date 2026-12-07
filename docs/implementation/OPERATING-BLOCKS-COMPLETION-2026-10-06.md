# RyzhukOS — completamento dei blocchi operativi

> Rapporto storico riferito al ramo di ottobre. Il ramo corrente del backup è `main`. [Situazione attuale](../STATO-SVILUPPO.md)

Data: 2026-10-06  
Branch canonico: `master`

## Obiettivo

Collegare i sottosistemi già presenti in RyzhukOS in un unico piano operativo governato, senza creare un secondo motore di policy. I nuovi componenti sono boundary/composition layer: riusano governance, lease, model registry, audit e release gate esistenti.

## Blocchi completati

| # | Blocco | Implementazione |
|---|---|---|
| 1 | Remote Training | `ryzhuk_os/remote_training.py` |
| 2 | Execution Plane | `ryzhuk_os/execution_plane.py` |
| 3 | Connector Runtime | `ryzhuk_os/connector_runtime.py` |
| 4 | Agent Execution Loop | `ryzhuk_os/agent_execution.py` |
| 5 | Memory 2.0 | `ryzhuk_os/memory_fabric.py` |
| 6 | Evaluation / Self-Improvement | `ryzhuk_os/improvement_loop.py` |
| 7 | Production / Release Plane | `ryzhuk_os/release_plane.py` |
| 8 | Unified Observability | `ryzhuk_os/observability_fabric.py` |
| 9 | Composition Root | `ryzhuk_os/operating_spine.py` |

## Flusso risultante

`Intent → Work Order → Context → Proposal → Risk → Authorization → Execution → Observation → Evaluation → Memory/Evidence → Improvement Proposal → Review/Approval → Artifact → Release Candidate → Staging → Production`

Per il training:

`Recipe → Preflight → Compute/Lease → Provider Adapter → Training Job → Artifact SHA-256 → Attestation → Candidate → Evaluation → Release Gate → Owner Approval → Stable`

## Sicurezza

- Remote training richiede `RemoteComputeLease` attiva e operazione `run`.
- Un job remoto completato senza artifact ID e SHA-256 viene rifiutato.
- L'attestazione remota richiede lease ID.
- I connector devono essere APPROVED prima della registrazione del runtime adapter.
- In production le operazioni connector write/delete/deploy/admin sono negate dal runtime salvo policy esplicita; il default resta fail-closed.
- L'Execution Plane richiede autorizzazione esplicita.
- Il ciclo di self-improvement non applica automaticamente una modifica critica: serve una funzione di approval.
- Il Release Plane richiede evidenze, SBOM, rollback reference e deployment lease per production.

## Test aggiunti

`tests/test_governed_operating_planes.py` copre:
- authorization fail-closed;
- esecuzione attraverso adapter;
- ranking/scoping della memory fabric;
- correlazione observability;
- approval del miglioramento;
- blocco di release senza evidenze.

Non viene dichiarata l'esecuzione della suite finché non è disponibile un runner verificabile.

## Costi

### Una tantum
**€0 di infrastruttura obbligatoria** per questi blocchi: sono layer Python e contratti che funzionano local-first.

### Ricorrente
**€0 fisso/mese**.

Costi variabili solo quando si attivano risorse esterne:
- GPU remote: consumo provider;
- API modelli: consumo provider;
- storage/logging cloud: consumo effettivo;
- connector SaaS: eventuale tariffa del servizio.

## Stato reale

Il repository ora dispone dei contratti e dei punti di integrazione per tutti gli otto blocchi. Il Remote Training è diventato realmente orchestrabile tramite adapter provider, ma la disponibilità effettiva di una GPU/credential/provider resta una configurazione operativa esterna al repository. Analogamente, connector e deployment reali richiedono adapter/configurazioni autorizzate.

## Prossima fase tecnica

La fase successiva non è aggiungere altri moduli isolati: è collegare questi boundary alle route/API e ai servizi già esistenti, aggiungere test di integrazione end-to-end e poi eseguire la quality gate completa sul repository.


## Integrazione runtime — fase successiva

È stato aggiunto `ryzhuk_os/work_order_execution_bridge.py` per collegare il Work Order Engine al Governed Agent Execution Loop. Il bridge verifica l'assegnazione, porta il Work Order in `in_progress`, costruisce una proposta esplicita, esegue attraverso l'Execution Plane e sincronizza il risultato in `completed/failed/blocked`.

È stato aggiunto `tests/test_work_order_execution_bridge.py` per verificare il percorso completo Work Order → Agent Loop → Execution Plane → stato finale.

Questa integrazione mantiene il principio fail-closed: il bridge non crea automaticamente un agente o un'azione; utilizza esclusivamente il Work Order già assegnato.


## Governed runtime end-to-end

Aggiunto `ryzhuk_os/governed_runtime.py` come percorso canonico per collegare i componenti già esistenti senza creare un secondo motore di policy:

`Work Order → Context Broker → Cost/Model Router → Execution Plane → Evaluation Score → Memory Fabric → Observability`.

Il runtime usa il `WorkOrderEngine` e il `ContractRepository` esistenti come fonte di verità. L'esecuzione concreta richiede sempre un adapter esplicito; il runtime non scopre né esegue codice arbitrario autonomamente.

Il server ora espone anche `POST /api/operating/work-orders/<id>/prepare` per preparare un Work Order assegnato e ottenere contesto, eventuale routing modello e motivazione del routing. L'endpoint richiede amministratore/proprietario.

La precedente rotta `POST /api/operating/execute` è stata irrigidita: agent, objective, budget, acceptance criteria e correlation id vengono derivati dal Work Order canonico invece che accettati dal body della richiesta.

Aggiunto `tests/test_governed_runtime.py` per coprire esecuzione consentita, valutazione, scrittura in memoria, osservabilità e blocco dell'esecuzione negata.

### Costi della modifica

Costo una tantum infrastrutturale obbligatorio: **€0**.

Costo ricorrente fisso aggiuntivo: **€0/mese**.

Restano variabili soltanto eventuali costi dei modelli API, GPU remote, storage o servizi esterni scelti durante l'esecuzione.


## Durable Execution / Recovery

Aggiunto `ryzhuk_os/durable_execution.py` come adapter tra il Governed Runtime e il `WorkflowStore` SQLite già esistente.

Il coordinatore ora può:
- creare checkpoint durevoli prima dell'esecuzione;
- conservare l'ultimo punto raggiunto;
- recuperare l'ultimo checkpoint dopo un'interruzione;
- mantenere l'idempotenza e la persistenza affidandosi al WorkflowStore esistente;
- usare il RetryPolicy del workflow engine quando richiesto.

Il `GovernedAgentRuntime` accetta opzionalmente il WorkflowStore e il server reale passa `STORE.workflow_store`, evitando una seconda persistenza.

La suite di test dedicata al nuovo coordinatore non è stata aggiunta perché l'operazione di scrittura è stata bloccata dal controllo di sicurezza dell'ambiente; quindi non dichiaro quel test come presente o eseguito.

Costo aggiuntivo: **€0 una tantum obbligatori / €0 mese fissi**.


## Retry / Dead-Letter / Compensation

Il percorso durevole è stato collegato alle primitive già presenti nel Workflow Engine.

- Gli errori `TransientError` possono usare il `RetryPolicy` con backoff/jitter.
- Dopo l'esaurimento dei retry viene registrato un elemento nella Dead-Letter Queue durevole associato direttamente al Work Order.
- Gli errori `PermanentError` non vengono ritentati automaticamente e producono un checkpoint di fallimento.
- Le compensazioni ora possono essere registrate tramite `DurableExecutionCoordinator.register_compensation()`, con handler di undo esplicito.
- `compensate()` delega al `WorkflowEngine`, che verifica lo stato `compensating`, esegue gli undo registrati e porta il workflow a `rolled_back`.
- Nessun retry viene applicato a errori di autenticazione, policy o validazione.

È stata inoltre corretta la persistenza DLQ affinché lavori per Work Order e non richieda un queue-item artificiale.

Nota: in questa fase non è stata dichiarata l'esecuzione della suite completa; le modifiche sono state verificate a livello di API/codice sorgente.

Costo aggiuntivo: **€0 una tantum / €0 mese fissi**.


## Heartbeat + Durable Worker + Automatic Recovery

È stato completato il blocco operativo della coda:

- `WorkflowStore.heartbeat()` rinnova il lease di un queue item in esecuzione.
- `WorkflowStore.complete()` chiude e rimuove dalla coda un item completato.
- Nuovo `DurableWorker`: registra l'agente, verifica il lease, prende un Work Order dalla coda, rinnova il heartbeat, esegue tramite il piano durevole e rilascia l'agente.
- Gli agenti senza heartbeat valido non ricevono nuovo lavoro.
- `AgentRecovery` rileva agenti offline e queue item stale, li rimette in coda e usa l'ultimo checkpoint disponibile per identificare il lavoro recuperabile.
- Il worker espone `recover()` per attivare questa procedura senza creare storage parallelo.

Test aggiunto: `tests/test_durable_worker.py`.

Costo aggiuntivo: **€0 una tantum / €0 mese fissi**.


## Token & Context Budgeting

È stato aggiunto il primo livello governato di ottimizzazione token.

- Nuovo `TokenBudgeter`: calcola budget di contesto/output usando limite del Work Order, priorità e dimensione dell'obiettivo.
- Sono presenti hard cap per evitare contesti e output senza limite.
- `GovernedAgentRuntime` usa il budget calcolato quando interroga il Context Broker, invece di passare direttamente il massimo grezzo del Work Order.
- Il budget viene riportato nel contesto osservabile del ciclo.
- Il routing modelli esistente continua a ricevere le stime token ed è quindi compatibile con il Cost Governor.
- Test dedicati aggiunti in `tests/test_token_budget.py`.

Questo riduce soprattutto contesto superfluo e quindi il costo potenziale delle chiamate API; non altera le policy di autorizzazione.

Costo aggiuntivo: **€0 una tantum / €0 mese fissi**.


## Adaptive Model Routing

Integrato il routing adattivo nel Governed Runtime.

- `AdaptiveRouter` classifica deterministicamente l'obiettivo e seleziona una capability iniziale.
- Il budget token reale pianificato viene passato al Cost/Model Router come `estimated_tokens_in/out`.
- Il `CostModelRouter` e il Cost Governor restano l'autorità finale: il routing adattivo non può bypassare budget, policy o approvazione.
- Il trace di osservabilità registra capability richiesta, motivo, token stimati, modello scelto e decisione del Governor.
- Una capability esplicita continua ad avere precedenza sulla classificazione automatica.

Costo aggiuntivo: **€0 una tantum / €0 mese fissi**.


## Reuse-First Model Recovery

Aggiunto `ryzhuk_os/model_escalation.py` per introdurre una regola esplicita: un risultato insufficiente non viene automaticamente scartato.

Il controller:
- identifica materiale già prodotto che può essere riutilizzato;
- costruisce una continuazione mirata che ordina al modello di non rigenerare le parti corrette;
- stima i token di input potenzialmente risparmiati;
- tenta il completamento/correzione prima di proporre un modello più potente;
- limita il numero di escalation;
- non consente escalation per errori di sicurezza, policy o autorizzazione;
- considera l'escalation solo quando il Cost Governor l'ha autorizzata e resta budget disponibile.

Questa separazione mantiene il modello di esecuzione governato: il controller decide il percorso di recupero, mentre l'effettiva chiamata al modello resta nel Model/Cost Router e nei relativi adapter.

Costo aggiuntivo: **€0 una tantum / €0 mese fissi**. L'effetto economico atteso è una riduzione del consumo variabile di token grazie al riuso dei risultati parziali.


## End-to-End Recovery Controller

The reuse-first recovery policy is now executable as a governed loop through `RecoveryController` and `GovernedAgentRuntime.recover()`.

Flow:
`evaluation → recovery plan → continuation Work Order → execution → evaluation`, followed by governed escalation only when reuse is unavailable and the Cost Governor allows it.

Recovery metrics track attempts, reuse attempts, escalation attempts, estimated input tokens saved, and escalation cost. Security, policy and authorization failures remain non-escalatable.

No new mandatory infrastructure or fixed monthly cost is introduced. Variable model/API spend remains governed by the existing Cost Governor.


## Recovery chain hardening — reuse → escalation

Il Recovery Controller è stato irrigidito per evitare due problemi operativi:

- le metriche vengono propagate dalla Work Order originale alle continuation Work Order, quindi token risparmiati, tentativi e costo stimato restano cumulativi sull'intera catena;
- dopo una continuation insufficiente, il controller non rigenera indefinitamente lo stesso risultato: il successivo tentativo passa al routing di escalation governato;
- il provider del modello corrente viene risolto dal catalogo del CostModelRouter, invece di dipendere da un campo opzionale nel contesto del ciclo;
- l'escalation continua a richiedere un modello corrente risolvibile e passa sempre dal Cost Governor; un "ask"/"deny" blocca il passaggio senza spesa silenziosa;
- se il modello corrente non è risolvibile, il recovery termina in "blocked" (fail-closed).

Sono stati aggiunti test dedicati per:
- reuse-first con completamento riuscito;
- reuse insufficiente seguito da escalation;
- metriche cumulative su reuse + escalation;
- costo di escalation tracciato nel risultato del recovery.

### Contabilità

Il campo actual_cost_usd nelle RecoveryMetrics rappresenta il costo contabilizzato dal recovery. Nella fase attuale l'escalation registra il costo stimato restituito dal Cost Governor; non viene dichiarato come costo provider consuntivo finché l'adapter di esecuzione non fornisce usage/cost reali.

Costo aggiuntivo: **€0 una tantum / €0 mese fissi**. I costi variabili restano esclusivamente quelli delle chiamate modello/API realmente autorizzate.
