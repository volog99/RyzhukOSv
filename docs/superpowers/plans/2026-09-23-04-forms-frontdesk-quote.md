# Forms, Front Desk and Quote Simulation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Portare un caso dalla chat di accoglienza a modulo versionato e preventivo esclusivamente simulato.

**Architecture:** JSON Schema limitato e validato governa i moduli; importatori estraggono candidate fields; l'AI propone ma l'owner pubblica. Il motore quote è deterministico.

**Tech Stack:** Python, SQLite, parsers esistenti, pytest, UI locale.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

Etichetta SIMULAZIONE INTERNA — NON È UN'OFFERTA COMMERCIALE sempre visibile. Nessun pagamento.

## Review Focus

PDF senza testo; foglio con formule; campo condizionale ciclico; allegato enorme; catalogo prezzi mancante.

---

### Task 1: Form schema versionato

**Files:**
- Create: agenthub/contracts/forms.py
- Create: agenthub/form_store.py
- Create: agenthub/form_validation.py
- Test: tests/contracts/test_forms.py
- Test: tests/test_form_store.py

**Interfaces:**
- Produces: FormDefinition, FormVersion, FieldDefinition, VisibilityRule; validate_schema e validate_answers.

- [ ] **Step 1:** Testare tipi campo, required, condizioni, cicli e optimistic concurrency.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare subset esplicito, non JSON Schema arbitrario.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: add versioned form schemas`.

### Task 2: Importatori documento

**Files:**
- Create: agenthub/form_import.py
- Modify: agenthub/parsers.py
- Modify: pyproject.toml
- Test: tests/test_form_import.py

**Interfaces:**
- Produces: `import_form(path, mode) -> FormImportDraft` con source_hash, candidates, warnings, unmapped.

- [ ] **Step 1:** Fixture minime PDF/DOCX/XLSX/CSV/JSON/MD/TXT e test che nulla venga inventato.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Riutilizzare parsers; aggiungere pypdf, python-docx e openpyxl come dipendenze supportate. XLSX distingue valori/formule, limita fogli/celle e non esegue macro; OCR resta dietro capability check.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: create form drafts from documents`.

### Task 3: Front Desk adattivo

**Files:**
- Modify: agenthub/intake.py
- Create: agenthub/front_desk.py
- Test: tests/test_front_desk.py
- Modify: tests/contracts/test_intake.py

**Interfaces:**
- Produces: start_session, accept_message, select_form, save_answers, summarize; IntakeDraft separa facts/assumptions/missing.

- [ ] **Step 1:** Testare 3–5 domande iniziali, resume, routing e dati sensibili rifiutati.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare state machine persistente e output schema-validated.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: add adaptive front desk`.

### Task 4: Quote deterministica

**Files:**
- Create: agenthub/quote_simulation.py
- Test: tests/test_quote_simulation.py
- Modify: agenthub/pricing.py

**Interfaces:**
- Produces: QuoteInputs, QuoteLine, QuoteSimulation; stessa versione/input produce stesso totale.

- [ ] **Step 1:** Testare quantità, rischio, moltiplicatori, rounding, missing catalog e what-if.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare Decimal e provenance di ogni linea.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: simulate transparent internal quotes`.

### Task 5: UI verticale

**Files:**
- Create: agenthub/intake_api.py
- Modify: agenthub/server.py
- Modify: agenthub/web/index.html
- Test: tests/test_intake_api.py
- Modify: tests/test_guscio_browser.py

- [ ] **Step 1:** Testare import, preview affiancata, editor visuale, chat, resume e banner simulazione.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare il flusso completo senza terminale.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: deliver no-code intake and quote flow`.
