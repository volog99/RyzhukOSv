# Workbench, Workspace and Terminal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Rendere Home Workspace, file, terminale e lavori in background un unico Workbench persistente.

**Architecture:** Estendere files.py e terminal.py; introdurre servizi workspace/activity; server.py espone API sottili; index.html usa i vendor CodeMirror e xterm già inclusi.

**Tech Stack:** Python, SQLite, CodeMirror 6, xterm.js, WebSocket esistente.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

Seguire piano 00. Nessun accesso oltre root autorizzate; nessun processo dichiarato vivo dopo morte reale.

## Frontend structure prerequisite

Prima di espandere la UI, estrarre dal monolite soltanto i moduli toccati in `agenthub/web/app/` (state, api, workbench, workspace, terminal) mantenendo comportamento e test. Aggiornare package-data/static serving per asset annidati e aggiungere un test che costruisce/installla il wheel e verifica gli asset. Nessuna riscrittura totale di `index.html`.

## Review Focus

Symlink escape; file >2 MB; encoding non UTF-8; conflitto mtime; terminale disconnesso.

---

### Task 1: Workspace persistente e trust

**Files:**
- Create: agenthub/workspace.py
- Modify: agenthub/files.py
- Modify: agenthub/office_lab_store.py
- Test: tests/test_workspace.py
- Modify: tests/test_agenthub.py

**Interfaces:**
- Produces: `WorkspaceService.select_root(path, trust)`, `list_tree(root_id)`, `read_file(root_id, relative)`, `write_file(..., expected_mtime)`.

- [ ] **Step 1:** Testare root valida, escape, symlink, conflitto, esclusioni e riapertura dopo restart.
- [ ] **Step 2:** Eseguire `pytest tests/test_workspace.py -q`; atteso FAIL.
- [ ] **Step 3:** Comporre files.inside/tree/read/write senza duplicarli; persistere root e trust.
- [ ] **Step 4:** Test mirati verdi.
- [ ] **Step 5:** Commit `feat: add trusted persistent workspaces`.

### Task 2: Activity Center

**Files:**
- Create: agenthub/activity.py
- Modify: agenthub/tasks.py
- Modify: agenthub/store.py
- Test: tests/test_activity.py

**Interfaces:**
- Produces: ActivityService.start, progress, complete, fail, cancel, recover_interrupted.

- [ ] **Step 1:** Testare transizioni valide, cancel idempotente e recover senza duplicazione.
- [ ] **Step 2:** Eseguire test rosso.
- [ ] **Step 3:** Implementare state machine persistente: queued/running/waiting/succeeded/failed/cancelled/interrupted.
- [ ] **Step 4:** Test verde e regressione tests/test_durable.py.
- [ ] **Step 5:** Commit `feat: add durable activity center`.

### Task 3: Session manager terminale

**Files:**
- Create: agenthub/terminal_sessions.py
- Modify: agenthub/terminal.py
- Modify: agenthub/ws.py
- Test: tests/test_terminal_sessions.py

**Interfaces:**
- Produces: TerminalSessionManager.create/list/write/resize/close/snapshot; eventi output collegati ad ActivityService.

- [ ] **Step 1:** Testare due sessioni, hide senza close, resize, morte processo e snapshot redatto.
- [ ] **Step 2:** Eseguire test rosso con backend fake.
- [ ] **Step 3:** Avvolgere Terminal esistente; non creare un secondo PTY.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: manage persistent terminal sessions`.

### Task 4: API Workbench

**Files:**
- Create: agenthub/workbench_api.py
- Modify: agenthub/server.py
- Test: tests/test_workbench_api.py

**Interfaces:**
- Endpoints: /api/workspaces, /api/workspaces/{id}/tree, /file, /api/activities, /api/terminals; error envelope `{"error":{"code","message","recoverable"}}`.

- [ ] **Step 1:** Test owner-only, validazione, 409 conflitto e redazione.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare handler sottili.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: expose workbench APIs`.

### Task 5: UI dockabile

**Files:**
- Modify: agenthub/web/index.html
- Modify: tests/test_guscio_browser.py
- Modify: tests/test_web_quality.py

- [ ] **Step 1:** Aggiungere test DOM per pannelli workspace/terminal/activity, persistenza layout e stati vuoto/errore.
- [ ] **Step 2:** Eseguire test; atteso FAIL.
- [ ] **Step 3:** Integrare albero, tab editor, pannello xterm, badge attività e profili layout senza rimuovere UI esistente.
- [ ] **Step 4:** Eseguire test browser/web quality.
- [ ] **Step 5:** Commit `feat: deliver dockable local workbench`.
