# Foundation and Persistence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Ottenere CI verde e una base SQLite versionata per tutti i nuovi domini.

**Architecture:** Estendere Store con migrazioni numerate e repository focalizzati; gli oggetti di dominio restano dataclass immutabili. Nessun accesso SQL dalla UI o da server.py.

**Tech Stack:** Python 3.10+, sqlite3, pytest, Ruff, mypy.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Prerequisite

Plan 00A must be green. Its migration owner, SecretStore, canonical quality gate and UI registry are authoritative.

## Global Constraints

Seguire il piano 00. Preservare i dati esistenti e rendere ogni migrazione idempotente.

## Review Focus

- Database già popolato.
- Migrazione interrotta.
- Due writer concorrenti.
- Versione schema futura.
- Backup non scrivibile.

---

### Task 1: Riparare la baseline

**Files:**
- Modify: agenthub/terminal.py
- Modify: agenthub/desktop.py
- Test: tests/test_quality_gate.py

**Interfaces:**
- Consumes: API platform-specific esistenti.
- Produces: mypy pulito Python 3.10–3.13 senza ignore inutilizzati.

- [ ] **Step 1:** Eseguire `python -m mypy agenthub` e salvare nel checkpoint esattamente i nove errori.
- [ ] **Step 2:** Aggiungere un test/import check che attraversi i rami platform senza eseguirli.
- [ ] **Step 3:** Sostituire gli ignore inutili con narrowing esplicito e accedere a ctypes.windll tramite `getattr(ctypes, "windll", None)`.
- [ ] **Step 4:** Eseguire `pytest tests/test_quality_gate.py -q && python -m mypy agenthub`; atteso PASS.
- [ ] **Step 5:** Commit `fix: restore typed cross-platform baseline`.

### Task 2: Migrazioni numerate

**Files:**
- Create: agenthub/migrations.py
- Modify: agenthub/store.py
- Test: tests/test_migrations.py

**Interfaces:**
- Produces: `apply_migrations(connection: sqlite3.Connection) -> int`; `schema_version(connection) -> int`.

- [ ] **Step 1: Write failing tests**
```python
def test_migrations_are_idempotent(tmp_path):
    conn = sqlite3.connect(tmp_path / "hub.db")
    first = apply_migrations(conn)
    second = apply_migrations(conn)
    assert first == second
```
Aggiungere test rollback su migrazione fallita e rifiuto versione futura.
- [ ] **Step 2:** Eseguire `pytest tests/test_migrations.py -q`; atteso FAIL per modulo assente.
- [ ] **Step 3:** Implementare tabella schema_migrations e transazione per singola versione; Store chiama apply_migrations all'apertura.
- [ ] **Step 4:** Rieseguire test; atteso PASS.
- [ ] **Step 5:** Commit `feat: add idempotent sqlite migrations`.

### Task 3: Contratti e repository comuni

**Files:**
- Create: agenthub/contracts/office_lab.py
- Create: agenthub/office_lab_store.py (thin typed adapter only; no independent schema or transaction owner)
- Modify: agenthub/contracts/__init__.py
- Test: tests/contracts/test_office_lab.py
- Test: tests/test_office_lab_store.py

**Interfaces:**
- Produces: VersionRef, AuditRef, OfficeDefinitionRecord, WorkspaceRootRecord, ActivityRecord; OfficeLabStore.create_version, get_version, list_versions, append_event.

- [ ] **Step 1:** Scrivere test per round-trip, optimistic concurrency, hash stabile e append-only.
- [ ] **Step 2:** Eseguire i due file di test; atteso FAIL.
- [ ] **Step 3:** Implementare dataclass frozen, codec JSON canonico e repository parametrizzato.
- [ ] **Step 4:** Eseguire test mirati e `tests/test_store_lifecycle.py`.
- [ ] **Step 5:** Commit `feat: add versioned office lab persistence`.

### Task 4: Checkpoint e gate

**Files:**
- Create: docs/superpowers/checkpoints/office-lab-workbench.md
- Modify: .github/workflows/tests.yml

- [ ] **Step 1:** Registrare commit e test dei task 1–3.
- [ ] **Step 2:** Assicurare matrice Python 3.10–3.13 con ruff, format, mypy e pytest.
- [ ] **Step 3:** Eseguire localmente i gate disponibili.
- [ ] **Step 4:** Commit `ci: gate office lab foundation`.
