# GitHub Workspace and Plugin Center Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Collegare repository e strumenti con autorizzazioni granulari, sandbox e audit.

**Architecture:** GitHub App browser flow; token nel `SecretStore` from Plan 00A; RepositoryGrant separa repo e capacità. MCP/OpenAPI confluiscono in manifest ToolCatalog e CapabilityRegistry esistenti.

**Tech Stack:** Python, httpx, SQLite, MCP connectors esistenti, pytest.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Prerequisite

Plan 00A SecretStore is mandatory. GitHub/provider tables persist only opaque secret references; no credential value may enter application SQLite, prompt, log, export or checkpoint.

## Global Constraints

Nessun PAT incollato come percorso normale. Default read-only. Nessuna modifica diretta branch protetti o workflow senza grant distinto.

## Review Focus

Callback contraffatto; token scaduto; repo revocato; branch divergente; plugin con permessi cambiati.

---

### Task 1: Connessione GitHub App

**Files:**
- Create: agenthub/github_connection.py
- Create: agenthub/github_api.py
- Modify: agenthub/security_state.py
- Test: tests/test_github_connection.py

**Interfaces:**
- Produces: begin_authorization, finish_callback, list_installations, list_repositories, revoke; token restituito solo a client interno.

- [ ] **Step 1:** Test state/PKCE, callback errato, scadenza, redazione e revoca.
- [ ] **Step 2:** Test rosso con HTTP fake.
- [ ] **Step 3:** Implementare flusso browser e secret reference.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: connect github app without pasted tokens`.

### Task 2: Repository grants e job isolati

**Files:**
- Create: agenthub/repository_workspace.py
- Modify: agenthub/worktree.py
- Test: tests/test_repository_workspace.py
- Modify: tests/test_worktree.py

**Interfaces:**
- Produces: RepositoryGrant; RepositoryJob.analyze/plan/apply/test/diff/commit/open_pr/rollback.

- [ ] **Step 1:** Testare read-only, write branch, PR, denial workflow/admin e stale head.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Comporre worktree confinato e adapter GitHub; ogni transizione auditata.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: run governed repository jobs`.

### Task 3: Plugin manifest e sandbox

**Files:**
- Create: agenthub/plugin_center.py
- Modify: agenthub/tool_catalog.py
- Modify: agenthub/connectors.py
- Modify: agenthub/openapi.py
- Test: tests/test_plugin_center.py
- Modify: tests/test_tool_catalog.py

**Interfaces:**
- Produces: discover, inspect, sandbox_test, grant, revoke, health; firma manifest lega versione e permessi.

- [ ] **Step 1:** Testare MCP/OpenAPI, cambio permessi, quarantena, revoca e server non raggiungibile.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Adattare catalogo esistente; non creare un secondo registry.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: add governed plugin center`.

### Task 4: UI GitHub e Plugin Center

**Files:**
- Modify: agenthub/server.py
- Modify: agenthub/web/index.html
- Test: tests/test_github_api.py
- Modify: tests/test_guscio_browser.py

- [ ] **Step 1:** Testare connect browser, repo picker, profili permesso, diff/job e schede plugin.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare flussi guidati con loading/empty/error/revoked.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: deliver github and plugin control surfaces`.
