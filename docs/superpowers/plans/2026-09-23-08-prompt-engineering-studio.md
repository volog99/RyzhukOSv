# Prompt Engineering Studio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Rendere ogni istruzione AI generabile, versionabile, testabile e ottimizzabile dalla UI.

**Architecture:** Prompt Registry persistente; Prompt Architect produce bozze schema-validated; Laboratory valuta varianti su dataset e metriche. Nessuna promozione automatica.

**Tech Stack:** Python 3.10+, SQLite, provider gateway esistente, pytest, UI locale.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

- Nessun “prompt perfetto” senza metriche e prove.
- Prompt attivi immutabili; modifiche = nuova versione.
- Segreti esclusi da prompt, esempi e trace.
- Budget e numero prove devono essere approvati.
- Output AI resta bozza fino all'approvazione owner.

## Review Focus

Prompt injection nei riferimenti; variabile mancante; modello incompatibile; dataset troppo piccolo; variante più costosa senza beneficio.

### Task 1: Prompt Registry

**Files:** Create agenthub/contracts/prompts.py; Create agenthub/prompt_store.py; Test tests/contracts/test_prompts.py; Test tests/test_prompt_store.py.

**Interfaces:** PromptDefinition, PromptVersion, PromptAssignment; create_version, compare, promote, rollback, usages.

- [ ] Scrivere test per hash, versioni, optimistic concurrency, baseline e rollback.
- [ ] Eseguire test e verificare FAIL.
- [ ] Implementare contratti frozen e repository su OfficeLabStore.
- [ ] Eseguire test mirati; atteso PASS.
- [ ] Commit: `feat: add versioned prompt registry`.

### Task 2: Prompt Architect

**Files:** Create agenthub/prompt_architect.py; Test tests/test_prompt_architect.py; Modify agenthub/structured.py.

**Interfaces:** `build_draft(PromptBrief) -> PromptDraft`; draft contiene system, task, variables, output_schema, examples, constraints, stop_conditions, tests.

- [ ] Testare brief completo/incompleto, schema invalido, tool incompatibile e contenuto ostile.
- [ ] Test rosso con model fake.
- [ ] Implementare raccolta missing fields e validazione; nessuna applicazione diretta.
- [ ] Test verde.
- [ ] Commit: `feat: add context-aware prompt architect`.

### Task 3: Prompt Laboratory

**Files:** Create agenthub/prompt_lab.py; Test tests/test_prompt_lab.py; Modify agenthub/evaluate.py.

**Interfaces:** run_experiment, compare_variants, recommend; risultati separano measured/estimated/judged.

- [ ] Testare A/B/C, failure parziale, budget, ripetibilità e baseline regression.
- [ ] Test rosso.
- [ ] Implementare runner bounded e metric provenance.
- [ ] Test verde.
- [ ] Commit: `feat: evaluate prompt variants`.

### Task 4: Universal Composer API e UI

**Files:** Create agenthub/prompt_api.py; Modify agenthub/server.py; Modify agenthub/web/index.html; Test tests/test_prompt_api.py; Modify tests/test_guscio_browser.py.

- [ ] Testare Progetta con AI su ufficio, ruolo, Work Order, reviewer e tool.
- [ ] Testare modalità Semplice/Esperto, prova, diff, promozione e rollback.
- [ ] Implementare API e componente riusabile, non cinque editor diversi.
- [ ] Eseguire test API/browser.
- [ ] Commit: `feat: deliver universal prompt composer`.
