# Workbench Studios Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Completare gli strumenti trasversali del Workbench: comandi, API, dati, notebook e ambienti.

**Architecture:** Ogni studio è un servizio isolato con API sottile e pannello Workbench. Riutilizzare Task Runner, Activity Center, Secret Store, ToolCatalog e telemetria; nessuna esecuzione aggira Workspace Trust.

**Tech Stack:** Python 3.10+, SQLite, httpx, UI locale, pytest.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

Seguire il piano 00. Modalità read-only iniziale per dati e progetti non trusted. Segreti referenziati, mai restituiti. Ogni azione lunga crea Activity.

## Review Focus

- Comando ambiguo non deve essere eseguito.
- API redirect verso host non autorizzato deve essere bloccato.
- Query mutante in modalità read-only deve fallire.
- Notebook interrotto deve conservare celle già completate.
- Variabile segreta non deve apparire in log o diff.

---

### Task 1: Command Center e ricette eseguibili

**Files:**
- Create: agenthub/command_center.py
- Modify: agenthub/recipes.py
- Modify: agenthub/tasks.py
- Test: tests/test_command_center.py

**Interfaces:**
- Produces: CommandCandidate, CommandResolution e `resolve(query, context) -> list[CommandCandidate]`; `execute(candidate_id, parameters, actor)`.

- [ ] **Step 1:** Testare ricerca file/azioni/uffici, ambiguità, permesso negato e parametri a tendina.
- [ ] **Step 2:** Eseguire `pytest tests/test_command_center.py -q`; atteso FAIL.
- [ ] **Step 3:** Implementare indice di comandi dichiarati; il linguaggio naturale seleziona candidati ma non inventa azioni.
- [ ] **Step 4:** Test verde e regressione tests/test_user_tools.py.
- [ ] **Step 5:** Commit `feat: add governed command center`.

### Task 2: API Studio

**Files:**
- Create: agenthub/api_studio.py
- Modify: agenthub/openapi.py
- Test: tests/test_api_studio.py

**Interfaces:**
- Produces: ApiRequestDefinition, ApiEnvironment, ApiRunResult; execute usa secret references e allowlist host.

- [ ] **Step 1:** Testare metodi HTTP, header redatti, timeout, redirect ostile, OpenAPI import e conversione in tool draft.
- [ ] **Step 2:** Test rosso con httpx MockTransport.
- [ ] **Step 3:** Implementare richieste bounded, cronologia senza segreti e confronto risposte.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: add safe api studio`.

### Task 3: Data Studio

**Files:**
- Create: agenthub/data_studio.py
- Test: tests/test_data_studio.py
- Modify: agenthub/store.py

**Interfaces:**
- Produces: inspect_schema, query_readonly, export_rows, backup, begin_sandbox_transaction.

- [ ] **Step 1:** Testare SELECT/CTE, blocco INSERT/PRAGMA pericolosi, limite righe, export e backup consistente.
- [ ] **Step 2:** Test rosso su database temporaneo.
- [ ] **Step 3:** Implementare connessione read-only e authorizer SQLite; scritture solo in copia sandbox.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: add read-first data studio`.

### Task 4: Notebook Lab

**Files:**
- Create: agenthub/notebook_lab.py
- Test: tests/test_notebook_lab.py
- Modify: agenthub/activity.py

**Interfaces:**
- Produces: Notebook, NotebookCell, CellRun; tipi markdown, python, sql, ai e chart; snapshot pinna runtime e input.

- [ ] **Step 1:** Testare ordine celle, output persistente, cancel, resume, secret redaction ed export replay.
- [ ] **Step 2:** Test rosso con executor fake.
- [ ] **Step 3:** Implementare orchestrazione; codice gira solo in workspace trusted e activity dedicata.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: add reproducible notebook lab`.

### Task 5: Environment Manager

**Files:**
- Create: agenthub/environment_manager.py
- Test: tests/test_environment_manager.py
- Modify: agenthub/shell.py

**Interfaces:**
- Produces: detect_runtimes, detect_ports, plan_environment_change, apply_approved_change, diagnose.

- [ ] **Step 1:** Testare Python/venv/Ollama detection, porta occupata, piano installazione, denial e output redatto.
- [ ] **Step 2:** Test rosso con probe fake.
- [ ] **Step 3:** Implementare sola rilevazione di default; ogni mutazione produce comando spiegato e gate.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: add governed environment manager`.

### Task 6: API e pannelli Workbench

**Files:**
- Create: agenthub/studios_api.py
- Modify: agenthub/server.py
- Modify: agenthub/web/index.html
- Test: tests/test_studios_api.py
- Modify: tests/test_guscio_browser.py

- [ ] **Step 1:** Testare Command Palette, API, Data, Notebook ed Environment nei profili Semplice/Esperto.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Aggiungere pannelli dockabili, stati vuoto/loading/error, Activity e Explain Why.
- [ ] **Step 4:** Test API/browser verdi.
- [ ] **Step 5:** Commit `feat: deliver workbench studios`.
