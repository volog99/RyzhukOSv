# Incremento 9 — Cloud Bridge

**Stato: software locale completato; attivazione infrastrutturale esterna residua.**

La repository ora contiene:
- adapter PostgreSQL health check;
- adapter Redis queue;
- adapter Vault KV v2;
- adapter LiteLLM OpenAI-compatible;
- workload identity breve;
- adapter SSH con verifica known_hosts;
- adapter RunPod GraphQL;
- fail-closed e lease obbligatoria per compute remoto;
- test dei contratti e dei percorsi di configurazione.

RyzhukOS resta SQLite-first e cloud-off di default. Nessuna credenziale,
endpoint reale o account viene inventato o committato.

**Blocco residuo reale:** provisioning dell'ambiente esterno
(PostgreSQL/Redis/Vault/LiteLLM, worker SSH/RunPod, workload identity,
DNS/firewall, backup, quote e segreti). Queste attività richiedono accesso
all'infrastruttura/account del proprietario.

**Costo una tantum software:** €0 aggiuntivo.
**Costo mensile software:** €0 aggiuntivo.
**Costo infrastrutturale:** variabile in base a provider, GPU, database,
traffico e retention.
