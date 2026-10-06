# End-to-End Integration Spine

## Scopo
Verifica il percorso operativo minimo reale:

**Director → WorkOrderEngine → AgentMessageBus → Agent → ack → completamento WorkOrder**.

La prova usa il `ContractRepository` reale su SQLite in-memory, non mock del flusso principale.

## Garanzie
- il Director crea il grafo prima di assegnare;
- una dipendenza non viene assegnata finché non è completata;
- l'assegnazione produce un `task_assignment` reale sul bus;
- l'agente può chiudere il messaggio con ack;
- il WorkOrder passa da assigned → in_progress → completed;
- al termine non restano messaggi pendenti per il progetto.

## Limiti
È un test di integrazione applicativa, non sostituisce test HTTP, provider AI, deployment o test di carico.

## Costi
**Una tantum:** €0 infrastruttura aggiuntiva.  
**Ricorrente:** €0/mese infrastruttura aggiuntiva.  
L'uso dei modelli AI resta un costo variabile già governato dal Model/Cost Router.
