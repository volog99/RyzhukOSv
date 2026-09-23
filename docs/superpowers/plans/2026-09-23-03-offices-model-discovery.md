# Office Studio and Model Discovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Sostituire uffici hard-coded e refresh OpenRouter con cataloghi versionati e multi-provider.

**Architecture:** I cinque profili diventano seed immutabili; OfficeRepository è autorevole. Adapter provider indipendenti producono un modello normalizzato e sync parzialmente riuscite.

**Tech Stack:** Python, SQLite, httpx, pytest, UI locale.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Prerequisite

Plans 00A–02 green. Use the canonical `ProviderCredentialRef` from `agenthub/contracts/credentials.py`; persist sync runs/snapshots/diffs. Plan 03A completes research-assisted creation before Plan 04.

## Global Constraints

Mai applicare bozza AI o riassegnare modelli senza owner. Un provider offline non invalida gli altri.

## Review Focus

Modello rimosso ma assegnato; provider duplicato; pagina incompleta; credenziale errata; reviewer uguale autore.

---

### Task 1: Catalogo uffici persistente

**Files:**
- Create: agenthub/office_repository.py
- Modify: agenthub/offices.py
- Modify: agenthub/dashboard.py
- Test: tests/test_office_repository.py
- Modify: tests/test_offices.py

**Interfaces:**
- Produces: create_draft, validate, publish, archive, restore, compare; `seed_builtin_offices()`.

- [ ] **Step 1:** Testare migrazione dei cinque profili, versioni, baseline e reviewer distinto.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare repository usando OfficeLabStore; offices.py resta seed/compatibilità.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: persist and version office catalog`.

### Task 2: Contratto ModelDiscoveryAdapter

**Files:**
- Create: agenthub/model_discovery.py
- Create: agenthub/provider_adapters.py
- Modify: agenthub/openrouter_sync.py
- Test: tests/test_model_discovery.py
- Modify: tests/test_openrouter_sync.py

**Interfaces:**
```python
class ModelDiscoveryAdapter(Protocol):
    provider: str
    def discover(self, credential: ProviderCredential) -> list[DiscoveredModel]: ...
```
- Produces: ProviderSyncResult con added/changed/removed/errors.

- [ ] **Step 1:** Testare adapter OpenRouter, OpenAI-compatible, Gemini, Ollama e provider fallito.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Estrarre logica OpenRouter e normalizzare capability senza inventare metadati.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: discover models across providers`.

### Task 3: Capability Probe

**Files:**
- Create: agenthub/model_probe.py
- Test: tests/test_model_probe.py
- Modify: agenthub/model_gateway.py

- [ ] **Step 1:** Testare chat, structured output, tools, streaming e unsupported.
- [ ] **Step 2:** Test rosso con provider fake.
- [ ] **Step 3:** Implementare prove bounded, senza costi non approvati, persistendo measured/declared/unknown.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: verify model capabilities`.

### Task 4: API e UI Office Studio

**Files:**
- Create: agenthub/office_api.py
- Modify: agenthub/server.py
- Modify: agenthub/web/index.html
- Test: tests/test_office_api.py
- Modify: tests/test_guscio_browser.py

- [ ] **Step 1:** Testare CRUD versionato, 409, sync parziale e label Aggiorna modelli da tutti i provider.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare editor schede, matrice ruolo/modello/provider/credenziale/fallback, diff e health.
- [ ] **Step 4:** Test API e browser verdi.
- [ ] **Step 5:** Commit `feat: deliver office studio and provider refresh`.
