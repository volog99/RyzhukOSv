# Agent Observability

Punto unico di lettura dello stato runtime degli agenti.

Fonti:
- AgentLifecycle: stato, heartbeat/lease e work order corrente;
- ControlCenter: salute globale gia' esistente;
- Ledger: verifica integrita' dell'audit gia' esistente.

Non crea database, telemetria parallela o un secondo audit store.
La vista e' derivata e quindi non puo' diventare una seconda fonte di verita'.

Costi: **€0 una tantum / €0 al mese** di infrastruttura aggiuntiva.
