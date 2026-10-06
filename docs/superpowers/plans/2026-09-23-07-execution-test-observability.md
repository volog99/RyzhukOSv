# Execution Lab, Test Center and Observability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Eseguire e confrontare un caso multi-ufficio con reviewer, gate, evidenze, salute e demo riproducibile.

**Architecture:** Governor genera piani e WorkOrder persistenti usando i contratti esistenti; Test Center esegue replay contro snapshot; telemetry.py correla trace, metriche e log.

**Tech Stack:** Python, SQLite, contratti esistenti, OTLP/JSON, pytest, UI locale.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

Autore e reviewer distinti. Massimo retry previsto dalla policy. Nessun risultato inventato; misure, stime e giudizi separati.

## Review Focus

Crash fra handoff e commit; reviewer uguale autore; replay con versione mancante; budget superato; telemetria parziale.

---

### Task 1: Execution Plan e Work Orders

**Files:**
- Create: agenthub/execution_lab.py
- Modify: agenthub/governor.py
- Modify: agenthub/contracts/work_order.py
- Modify: agenthub/contracts/handoff.py
- Test: tests/test_execution_lab.py

**Interfaces:**
- Produces: create_plan, dispatch_ready, submit_artifact, review, decide_gate, resume.

- [ ] **Step 1:** Testare due uffici, dipendenze, reviewer distinto, retry, stop e resume idempotente.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare state machine sopra ContractRepository/WorkflowStore.
- [ ] **Step 4:** Test verde più tests/test_governor.py.
- [ ] **Step 5:** Commit `feat: execute governed multi-office work`.

### Task 2: Test Center e replay

**Files:**
- Create: agenthub/test_center.py
- Modify: agenthub/evaluate.py
- Modify: agenthub/dataset.py
- Test: tests/test_test_center.py

**Interfaces:**
- Produces: run_scenario, replay, compare; ExperimentRun pinna office/form/model/tool/catalog versions.

- [ ] **Step 1:** Testare determinismo input, versione mancante, baseline/variant e metric provenance.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare runner e confronto senza mutare baseline.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: add reproducible office test center`.

### Task 3: Health, Explain Why e OTel

**Files:**
- Create: agenthub/health.py
- Create: agenthub/explain.py
- Modify: agenthub/telemetry.py
- Modify: agenthub/control_center.py
- Test: tests/test_health.py
- Test: tests/test_explain.py
- Modify: tests/test_control_center.py

**Interfaces:**
- Produces: assess_office, assess_provider, explain_decision; correlazione trace_id/activity_id/work_order_id.

- [ ] **Step 1:** Testare telemetria incompleta, provider offline, metriche measured/estimated/judged.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare score con componenti visibili, mai numero opaco.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: explain and observe office health`.

### Task 4: UI Execution e Test Center

**Files:**
- Create: agenthub/lab_api.py
- Modify: agenthub/server.py
- Modify: agenthub/web/index.html
- Test: tests/test_lab_api.py
- Modify: tests/test_guscio_browser.py

- [ ] **Step 1:** Testare timeline, handoff, gate, safe-stop, replay, confronto e stati errore.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare viste collegate a Activity Center.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: deliver execution and test lab UI`.

### Task 5: Galleria Scopri l'AI e gate intermedio Office Lab

**Files:**
- Create: tests/e2e/test_office_lab_workbench.py
- Create: docs/user/office-lab-intermediate-guide.md
- Modify: docs/user/ui-capability-map.md

- [ ] **Step 1:** E2E: cartella locale → Front Desk → modulo → quote simulata → due uffici → reviewer → gate → report.
- [ ] **Step 2:** E2E GitHub con fake server: read-only repo e PR-granted repo.
- [ ] **Step 3:** Eseguire il gate canonico intermedio; non dichiarare consegna finale.
- [ ] **Step 4:** Documentare solo comportamento fin qui verificato e marcare esplicitamente i Piani 08–12 come non ancora completati.
- [ ] **Step 5:** Commit `docs: checkpoint office lab intermediate delivery`.
