# Incremento 9 — Cloud Bridge

**Stato: non completabile localmente senza infrastruttura/account esterni.**

La specifica richiede PostgreSQL, Redis, Vault, LiteLLM, workload identity, code cloud e integrazione Fastify con ryzhukai.net. La repository contiene già contratti/runtime locali e RemoteExecutor, ma gli adapter reali SSH/RunPod risultano ancora mancanti.

Non vengono inserite credenziali, endpoint inventati o finti adapter operativi: il sistema resta fail-closed.

**Costo:** €0 di implementazione locale; costo mensile futuro dipende da PostgreSQL/Redis/Vault/LiteLLM/cloud GPU e traffico.