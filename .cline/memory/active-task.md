# Active Task

- Obiettivo: T-011a — Routing local-first, modalita costi, profilo del proprietario.
- Stato: **completato, gate verde** (2026-09-27).
- Prodotto:
  - `ryzhuk_os/providers.py`: `installed_models_detailed()` (dati grezzi Ollama /api/tags).
  - `ryzhuk_os/local_catalog_sync.py` (nuovo): converte i modelli Ollama installati in
    `CatalogEntry` locali, gratis, ZDR, con capacita' da `data/local_models.json`
    (auto-creato con default `qwen3.5:9b`); avviso VRAM `parzialmente su CPU, lento`.
  - `ryzhuk_os/model_gateway.py`: campo `warning` su `CatalogEntry`; estese
    `CAPABILITY_ALIASES` con `italian`, `summarization`, `classification`,
    `coding-light` (richieste dai default RFC-002 §3.1, decisione non bloccante).
  - `ryzhuk_os/model_routing.py`: `CostMode` (`zero_budget`/`budget_protetto`/`premium`)
    su `RouteRequest.cost_mode`; `purpose="final_setting"` forza modelli locali;
    `zero_budget` esclude i modelli a pagamento; `budget_protetto` preferisce il locale
    a parita' di tier; `premium` invariato byte-per-byte (regressione testata).
  - `ryzhuk_os/behavior_profile.py` (nuovo): validazione + caricamento
    `data/behavior/owner_default.json` da `schemas/behavior-profile.schema.json`.
  - `ryzhuk_os/permissions.py`: aggiunta SOLO la voce `modalita_costi` a `SETTINGS`.
  - `ryzhuk_os/server.py`: nuove rotte `POST /api/models/local/refresh`,
    `GET /api/behavior/owner`.
  - `ryzhuk_os/dashboard.py`: `model_roster()` include i modelli locali installati
    (`kind`, `warning` nel dict).
  - `ryzhuk_os/web/index.html`: selettore "Modalita costi" nel pannello impostazioni,
    etichetta "locale - gratis" sui modelli Ollama (CRLF preservato, verificato).
  - `.cline/memory/contract-registry.md`: righe per le 2 nuove rotte.
- Test eseguiti: nuovi `tests/test_local_catalog_sync.py`,
  `tests/test_model_routing_cost_mode.py`, `tests/test_behavior_profile.py`; estesi
  `tests/test_dashboard.py`. `python -m scripts.quality_gate` → ruff ok, format ok,
  mypy ok (193 file), registry ok, unittest **1707 test OK**, exit 0.
- Verifica criterio 1 (live): server riavviato, `GET /api/models/roster` con
  `X-Hub-Token` mostra `ollama/qwen3.5:9b`, `ollama/RyzhukAI:latest`,
  `ollama/rz-spike:0.1` con `kind: "local"`, `free: true`, `zdr: true`.
- Blocchi/limiti: manca il file sorgente `data/behavior/owner_default.json` (solo lo
  schema esiste in `docs/behavior-profiles/`); `GET /api/behavior/owner` degrada a
  `{"profile": null, "error": "..."}` finche' il proprietario non fornisce il file.

## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi residui; poi azzerare i campi temporanei prima del task successivo.
