# Agent Recovery

Punto 18: recupero coordinato dopo crash o perdita di heartbeat.

- porta gli agenti scaduti a OFFLINE tramite AgentLifecycle;
- individua queue item stale tramite WorkflowStore;
- riaccoda l'elemento se il WorkflowStore espone requeue;
- verifica l'ultimo checkpoint prima di dichiarare il work order ripristinabile;
- usa idempotency e replay già presenti in durable.py.

Non crea database, queue, checkpoint o policy paralleli.

Costi: **€0 una tantum / €0 al mese** di infrastruttura aggiuntiva.
