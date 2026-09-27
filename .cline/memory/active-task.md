# Active Task

- Obiettivo: T-004 — Contract Registry completo (Step 201).
- Stato: **completato, gate verde** (2026-09-27).
- Prodotto: `.cline/memory/contract-registry.md` — 190 righe API (una per path di
  `ryzhuk_os/server.py`, 218 decoratori `@route`), 36 righe Data/Event Contract (le 36
  entry di `register_contract` in `ryzhuk_os/contracts/`), ID nel formato
  `rz.<tipo>.<nome>`.
- Nota di perimetro: il registro autorevole per Ryzhuk OS è nel repository
  (`.cline/memory/contract-registry.md`); il registro del sito `docs/contracts/registry.md`
  resta la vista cross-repository. Nota aggiunta in `docs/contracts/assistant_contracts.md`.
- Guardia: `scripts/verify_contract_registry.py` ricontrolla il registro leggendo il
  codice; aggiunto come check `registry` in `scripts/quality_gate.py` (dopo `mypy`,
  prima di `unittest`) e a `tests/test_quality_gate.py`.
- Test eseguiti: `python -m scripts.verify_contract_registry` → 36/36 contratti, 190/190
  rotte, exit 0; `python -m scripts.quality_gate` → ruff ok, format 328 file, mypy 191
  file, registry ok, unittest **1664 test OK (skipped=11)**, exit 0.
- File modificati: `.cline/memory/contract-registry.md` (nuovo),
  `scripts/verify_contract_registry.py` (nuovo), `scripts/quality_gate.py`,
  `tests/test_quality_gate.py`, `docs/contracts/assistant_contracts.md`,
  `.cline/memory/{project-state,architecture-map,verified-commands}.md`.
- Blocchi/limiti: le rotte Fastify del sito (`apps/api/src/routes/**`) non sono
  verificabili qui (repository assente): dichiarato, non inventato.


## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi residui; poi azzerare i campi temporanei prima del task successivo.