# AI Architecture Studio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Costruire, validare, simulare ed eseguire configurazioni multi-modello tramite canvas visuale.

**Architecture:** Il canvas modifica un grafo di dominio persistente, mai stato solo client. Un compiler produce ExecutionPlan/WorkOrder; il runtime riusa WorkflowStore e Governor.

**Tech Stack:** Python, SQLite, HTML/SVG/JavaScript locale, pytest.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

Nodi e porte tipizzati; cicli sempre bounded; checkpoint prima di side effect; owner approva pubblicazione.

## Review Focus

Ciclo infinito; edge schema mismatch; nodo rimosso durante run; resume che ripete side effect; segreto assente.

### Task 1: Contratti grafo e versioni

**Files:** Create agenthub/contracts/architecture.py; Create agenthub/architecture_store.py; Test tests/contracts/test_architecture.py; Test tests/test_architecture_store.py.

**Interfaces:** ArchitectureDefinition/Version, GraphNode/Port/Edge, create_version, compare, publish, rollback.

- [ ] Testare node identity, edge types, version diff e concurrency.
- [ ] Test rosso.
- [ ] Implementare codec canonico e repository.
- [ ] Test verde.
- [ ] Commit: `feat: add versioned ai architecture graphs`.

### Task 2: Validator e pattern library

**Files:** Create agenthub/architecture_validation.py; Create agenthub/architecture_patterns.py; Test tests/test_architecture_validation.py.

- [ ] Testare porte, reachability, cycle bounds, permissions, reviewer e fallback.
- [ ] Testare tutti i pattern dichiarati nella specifica.
- [ ] Implementare diagnostica con node_id, severity e remediation.
- [ ] Test verde.
- [ ] Commit: `feat: validate multi-agent architectures`.

### Task 3: Compiler e runtime

**Files:** Create agenthub/architecture_runtime.py; Modify agenthub/workflows.py; Modify agenthub/governor.py; Test tests/test_architecture_runtime.py.

**Interfaces:** compile_graph, dry_run, start, step, interrupt, resume, replay.

- [ ] Testare parallel, router, maker/reviewer, approval, retry e idempotent resume.
- [ ] Test rosso con executor fake.
- [ ] Compilare in contratti esistenti; non aggiungere runtime parallelo.
- [ ] Test verde.
- [ ] Commit: `feat: execute compiled ai architectures`.

### Task 4: Architecture Copilot

**Files:** Create agenthub/architecture_copilot.py; Test tests/test_architecture_copilot.py.

- [ ] Testare descrizione → bozza, componenti mancanti, motivazioni e budget.
- [ ] Validare sempre la bozza prima della risposta.
- [ ] Implementare proposta senza pubblicazione automatica.
- [ ] Test verde.
- [ ] Commit: `feat: propose validated ai architectures`.

### Task 5: Canvas UI

**Files:** Create agenthub/architecture_api.py; Modify agenthub/server.py; Modify agenthub/web/index.html; Test tests/test_architecture_api.py; Modify tests/test_guscio_browser.py.

- [ ] Testare add/connect/configure/delete/undo, zoom, keyboard e autosave draft.
- [ ] Testare validate/simulate/step/breakpoint/publish/diff/replay.
- [ ] Implementare canvas accessibile con fallback lista/tabella.
- [ ] Test API/browser verdi.
- [ ] Commit: `feat: deliver ai architecture studio`.
