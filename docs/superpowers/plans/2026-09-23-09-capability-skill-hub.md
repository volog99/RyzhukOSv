# Capability Hub and Skill Studio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Scoprire, qualificare, installare, creare e revocare capacità senza accumulare componenti fragili.

**Architecture:** CapabilityPackage normalizza skill, plugin, MCP, OpenAPI, A2A e pack; ToolCatalog resta il registry runtime. Pipeline obbligatoria: inspect → compatibility → permission diff → sandbox → approve → grant.

**Tech Stack:** Python, SQLite, connectors/tool_catalog esistenti, pytest.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Migration boundary

This plan extends the Plan-05 Plugin Center. `CapabilityRecord` and its store/state machine are the single authority; migrate existing plugin records and keep backward-compatible IDs. Do not create a second install registry. `capability_hub.py` is an application service over that authority, and `capability_install.py` delegates to the same lifecycle.

## Global Constraints

Default non installato e non autorizzato. Aggiornamenti con nuovi permessi sospesi. Licenza e provenienza obbligatorie.

## Review Focus

Manifest contraffatto; dipendenza transitiva; update privilege escalation; componente abbandonato; revoca durante esecuzione.

### Task 1: Manifest unificato e discovery

**Files:** Create agenthub/contracts/capabilities.py; Create agenthub/capability_hub.py; Modify agenthub/tool_catalog.py; Test tests/test_capability_hub.py.

**Interfaces:** CapabilityPackage, CapabilityVersion, CompatibilityReport; discover, inspect, classify, list_compatible.

- [ ] Testare MCP/OpenAPI/A2A/skill, hash, licenza mancante e duplicati.
- [ ] Test rosso.
- [ ] Implementare adapter verso ToolCatalog, senza registry parallelo.
- [ ] Test verde.
- [ ] Commit: `feat: unify capability discovery`.

### Task 2: Gate installazione e Power Pack

**Files:** Create agenthub/capability_install.py; Test tests/test_capability_install.py; Modify agenthub/sandbox.py.

- [ ] Testare permission diff, sandbox, failure, update e revoca atomica.
- [ ] Testare Power Pack parzialmente incompatibile senza installazione silenziosa.
- [ ] Implementare state machine draft/qualified/approved/active/suspended/revoked.
- [ ] Test verde.
- [ ] Commit: `feat: govern capability installation`.

### Task 3: Skill Studio

**Files:** Create agenthub/skill_studio.py; Modify agenthub/skills.py; Test tests/test_skill_studio.py.

**Interfaces:** create_draft, generate_manifest, generate_tests, sandbox_test, publish, assign, rollback.

- [ ] Testare trigger, tool grants, fonti, esempi, output e limiti.
- [ ] Test rosso.
- [ ] Implementare generazione di pacchetto locale versionato con provenance.
- [ ] Test verde.
- [ ] Commit: `feat: add no-code skill studio`.

### Task 4: UI Capability Hub

**Files:** Create agenthub/capability_api.py; Modify agenthub/server.py; Modify agenthub/web/index.html; Test tests/test_capability_api.py; Modify tests/test_guscio_browser.py.

- [ ] Testare cerca/filtra/dettagli/test/installa/aggiorna/assegna/revoca.
- [ ] Testare categorie e motivazione Incompatibile/Revocato.
- [ ] Implementare UI Semplice con Power Pack ed Esperto con manifest/permessi.
- [ ] Test API/browser verdi.
- [ ] Commit: `feat: deliver capability and skill hub`.
