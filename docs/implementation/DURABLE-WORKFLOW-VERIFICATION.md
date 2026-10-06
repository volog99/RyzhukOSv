# Durable Workflow — verifica Incremento 2

Incremento 2 è già sostanzialmente presente nel runtime esistente `ryzhuk_os/durable.py`:
macchina a stati normativa, checkpoint SQLite, retry con backoff/jitter per soli errori transient,
code prioritarie, dead-letter, compensazioni, optimistic concurrency, idempotency key, replay,
heartbeat/stale detection e test di crash/recovery.

## Correzione completata

`WorkflowStore` ora espone `requeue(item_id)`, necessario per trasformare un activity
dequeued diventato stale dopo perdita dell'agente/processo in un elemento nuovamente schedulabile.
La funzione è idempotente rispetto allo stato: opera soltanto su elementi `dequeued` e non
tocca elementi già `pending` o rimossi.

## Verifica

È stato aggiunto un test reale al test suite durevole che esegue enqueue → dequeue → requeue →
dequeue e verifica che priorità e payload restino disponibili.

Il test di crash già esistente riapre SQLite dopo la chiusura del processo simulato, ripristina
l'ultimo checkpoint e prosegue il workflow.

## Costi

- Implementazione una tantum: **€0 infrastruttura**.
- Costo mensile aggiuntivo: **€0 infrastruttura**.
- Eventuale consumo AI: invariato e soggetto al Model/Cost Router esistente.

## Stato

**Incremento 2 — DURABLE WORKFLOW: verificato e completato.**
