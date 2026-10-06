# Creative Style Studio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Configurare pipeline creative riproducibili con modelli, skill, riferimenti e reviewer.

**Architecture:** Style Pack è un oggetto versionato che referenzia prompt/capability/model versions. CreativeRun compila il pack in Architecture Studio e registra provenance completa.

**Tech Stack:** Python, SQLite, file workspace, provider gateway, pytest, UI locale.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

Solo riferimenti autorizzati; nessuna promessa di riproduzione identica se il provider non espone seed; licenze e fonti registrate.

## Review Focus

Asset senza licenza; font mancante; modello non multimodale; reviewer uguale producer; export dimensioni errate.

### Task 1: Style Pack contracts

**Files:** Create agenthub/contracts/style.py; Create agenthub/style_store.py; Test tests/contracts/test_style.py; Test tests/test_style_store.py.

- [ ] Testare palette/font/layout/model/prompt/reviewer/rubric e versioni.
- [ ] Test rosso.
- [ ] Implementare riferimenti versionati e asset hash.
- [ ] Test verde.
- [ ] Commit: `feat: add versioned creative style packs`.

### Task 2: Pipeline e provenance

**Files:** Create agenthub/creative_pipeline.py; Test tests/test_creative_pipeline.py; Modify agenthub/provenance.py.

- [ ] Testare brief → director → generation → review → bounded correction → export.
- [ ] Testare seed unavailable, provider failure e incomplete provenance.
- [ ] Compilare usando Architecture Runtime.
- [ ] Test verde.
- [ ] Commit: `feat: run reproducible creative pipelines`.

### Task 3: Style Architect e rubriche

**Files:** Create agenthub/style_architect.py; Test tests/test_style_architect.py.

- [ ] Testare template, brief, riferimenti, conflitti palette/font e marchio terzo.
- [ ] Test rosso.
- [ ] Generare soltanto bozze con warning e rubriche modificabili.
- [ ] Test verde.
- [ ] Commit: `feat: propose governed style packs`.

### Task 4: UI Style Studio

**Files:** Create agenthub/style_api.py; Modify agenthub/server.py; Modify agenthub/web/index.html; Test tests/test_style_api.py; Modify tests/test_guscio_browser.py.

- [ ] Testare crea/template/riferimenti/configura/prova/confronta/pubblica/rollback.
- [ ] Testare anteprima pipeline e Explain Why del reviewer.
- [ ] Implementare modalità Semplice ed Esperto sullo stesso pack.
- [ ] Test API/browser verdi.
- [ ] Commit: `feat: deliver creative style studio`.
