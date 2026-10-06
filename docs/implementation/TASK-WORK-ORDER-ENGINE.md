# Task / Work Order Engine

## Scopo

Il Work Order è l'unità canonica di lavoro per il sistema multi-agente.
La tabella legacy "tasks" di RyzhukOS resta disponibile per la coda/UI locale;
non viene duplicata né sostituita in questo punto.

Il Work Order vive nel ContractRepository, quindi ha:
- persistenza durevole;
- revisioni optimistic-lock;
- audit tramite domain events;
- filtro per progetto e stato.

## Flusso

    Obiettivo
       |
       v
    WorkOrderEngine.create()
       |
       +--> dependencies / acceptance criteria / budget
       |
       v
    READY
       |
    assign(agent)
       |
       +--> AgentMessageBus -> task_assignment -> Agent Inbox
       |
       v
    ASSIGNED -> IN_PROGRESS -> COMPLETED
                     |             |
                     +-> BLOCKED   +-> artifacts

## Regole

1. Ogni work order appartiene a un project_id.
2. Un work order può dipendere da altri work order.
3. Un incarico non può essere assegnato finché le dipendenze non sono completed.
4. L'assegnazione produce un messaggio strutturato sul Message Bus.
5. Le revisioni impediscono aggiornamenti persi.
6. Il work order contiene criteri di accettazione, riferimenti agli artifact e budget.
7. La chat comune non è necessaria per eseguire un incarico.

## Compatibilità

tasks resta la coda legacy/UI. Il nuovo contratto non la elimina e non richiede
una seconda base dati: usa il ContractRepository già presente.

## Economia

- Costo una tantum infrastrutturale: €0.
- Costo ricorrente infrastrutturale: €0.
- Costo AI: invariato a parità di workload; la struttura prepara la riduzione
  di token e duplicazioni nei punti successivi.
