# UI Control and Acceptance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Garantire che ogni capacità destinata all'owner sia raggiungibile, comprensibile e verificabile dal frontend, senza terminale o API manuali.

**Architecture:** Un registro UI collega capability, route, controllo visibile, permesso, stato e test. Il registro è verificato automaticamente contro le API pubbliche owner-facing e alimenta una checklist E2E.

**Tech Stack:** Python 3.10+, HTML/CSS/JavaScript locale, pytest, Playwright opzionale.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

- Nessuna funzione owner-facing è completa senza controllo UI.
- Le API interne di streaming, health probe e callback possono non avere un pulsante diretto, ma devono avere una vista che ne esponga risultato e recupero.
- Ogni mutazione mostra esito, errore e possibilità di annullamento quando tecnicamente reversibile.
- Le modalità Semplice ed Esperto operano sullo stesso stato.
- Safe-stop resta visibile durante qualsiasi attività Governor.
- Nessun segreto viene riproposto in chiaro dopo il salvataggio.
- Testo e controlli principali restano utilizzabili con tastiera e viewport ridotto.

## Review Focus

- Endpoint owner-facing senza controllo.
- Pulsante presente ma non funzionante o senza stato loading.
- Azione distruttiva senza conferma e riepilogo target.
- Errore che lascia una modale o un flusso senza uscita.
- Controllo visibile a un ruolo non autorizzato.

---

### Task 1: Registro capability → controllo

**Files:**
- Create: agenthub/ui_registry.py
- Create: docs/ui-control-matrix.md
- Test: tests/test_ui_registry.py
- Modify: agenthub/server.py

**Interfaces:**
```python
@dataclass(frozen=True)
class UiCapability:
    capability_id: str
    route: str
    surface: str
    control_label: str
    permission: str
    reversible: bool
    states: tuple[str, ...]
```
- Produces: `public_owner_capabilities() -> tuple[UiCapability, ...]`.

- [ ] **Step 1:** Scrivere un test che fallisce se una route mutante owner-facing non ha capability_id e controllo registrato.
- [ ] **Step 2:** Eseguire `pytest tests/test_ui_registry.py -q`; atteso FAIL.
- [ ] **Step 3:** Implementare registro e generazione della matrice Markdown; escludere esplicitamente soltanto callback/streaming interni motivati.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `test: enforce frontend capability parity`.

### Task 2: Barra globale e navigazione

**Files:**
- Modify: agenthub/web/index.html
- Modify: tests/test_guscio_browser.py
- Modify: tests/test_web_quality.py

**Controlli obbligatori:**
- Seleziona/Cambia/Scollega cartella.
- Command Center.
- Cambia profilo layout e Ripristina layout.
- Attività, Salute, notifiche, impostazioni, aiuto.
- Indicatore connessioni/provider.
- Safe-stop Governor sempre raggiungibile.
- Indietro, breadcrumb, chiudi pannello e ritorno alla home senza perdere stato.

- [ ] **Step 1:** Test DOM, tastiera, focus e viewport per tutti i controlli.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare barra persistente, tooltip, scorciatoie e badge.
- [ ] **Step 4:** Test browser e web quality verdi.
- [ ] **Step 5:** Commit `feat: complete global workbench controls`.

### Task 3: Workspace, editor e terminale

**Files:**
- Modify: agenthub/web/index.html
- Modify: tests/test_guscio_browser.py

**Controlli Workspace obbligatori:**
- Nuovo file/cartella, rinomina, duplica, sposta, elimina.
- Cerca, filtra, aggiorna albero, preferito e recenti.
- Apri, anteprima, apri con app di sistema.
- Salva, salva tutto, annulla modifiche, confronta, risolvi conflitto.
- Importa e crea modulo dal file.
- Trust level, esclusioni e indicizzazione.

**Controlli terminale obbligatori:**
- Nuovo terminale, shell, cartella corrente, rinomina, split.
- Cerca, cancella schermo, riavvia, interrompi, chiudi.
- Copia output, apri log e mostra permesso utilizzato.
- Badge running/waiting/succeeded/failed/interrupted.

- [ ] **Step 1:** Testare ogni controllo con success, loading, disabled, error e conflitto.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Collegare controlli alle API già pianificate; niente handler fittizi.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: complete workspace and terminal controls`.

### Task 4: Uffici, modelli, moduli e accoglienza

**Files:**
- Modify: agenthub/web/index.html
- Modify: tests/test_guscio_browser.py

**Controlli obbligatori:**
- Ufficio: crea, template, AI Architect, modifica, valida, salva, duplica, confronta, baseline, archivia, ripristina, importa/esporta.
- Ruoli: aggiungi/rimuovi/riordina, lead, reviewer, modello, fallback, credenziale, strumenti, permessi, budget, gate e test.
- Modelli: Aggiungi provider, verifica connessione, Aggiorna modelli da tutti i provider, dettagli sync, capability probe, confronta e assegna.
- Form: nuovo, importa file, modalità import, mappa campi, anteprima, prova, valida, pubblica, duplica, confronto e rollback.
- Front Desk: nuova sessione, riprendi, scegli modulo, allega, modifica riepilogo, conferma e annulla.
- Quote: calcola, cosa-cambia-se, approva simulazione, esporta e banner non commerciale.

- [ ] **Step 1:** Test DOM e flussi per ciascun verbo.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare controlli con policy e stati.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: complete office lab controls`.

### Task 5: GitHub, plugin e Workbench Studios

**Files:**
- Modify: agenthub/web/index.html
- Modify: tests/test_guscio_browser.py

**Controlli obbligatori:**
- GitHub: collega, account/org, repository, profilo permessi, revoca, analizza, piano, approva, branch, test, diff, commit, PR, rollback.
- Git locale: stage/unstage, commit, branch, confronto, conflitto, stash, cronologia.
- Plugin: scopri, filtra, dettagli, test sandbox, installa, aggiorna, assegna ufficio, policy, health e revoca.
- API Studio: richiesta, ambiente, auth reference, invia, annulla, salva, confronta, importa OpenAPI e converti in tool.
- Data Studio: datasource, sola lettura, schema, query, interrompi, esporta, backup e sandbox transaction.
- Notebook: nuova cella, tipo, esegui, esegui tutte, interrompi, riordina, cancella output, snapshot, replay ed esporta.
- Environment: rileva, diagnostica, piano cambiamento, approva, annulla e copia comando.

- [ ] **Step 1:** Testare presenza, autorizzazione e feedback di ogni controllo.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Collegare tutti i controlli alle capability registrate.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: complete integration and studio controls`.

### Task 6: Governor, Execution Lab e Test Center

**Files:**
- Modify: agenthub/web/index.html
- Modify: tests/test_guscio_browser.py

**Controlli obbligatori:**
- Governor: modalità, avvia, pausa, riprendi, approva/rifiuta, safe-stop, diagnosi ed Explain Why.
- Work Order: dettaglio input/output, dipendenze, artefatti, handoff, reviewer, evidenze, retry, escalation e stop.
- Test Center: scenario, baseline, variante, esegui, interrompi, replay, confronta, metriche, report ed esporta.
- Centro attività: filtra, dettaglio, pausa quando supportata, annulla, riprova e apri risultato.
- Centro salute: uffici, provider, strumenti, risorse, log/tracce/metriche e azione di recupero.
- Scopri l'AI: avvia demo, passo successivo/precedente, mostra controllo umano, risultato, limiti e ripristina stato demo.

- [ ] **Step 1:** Testare owner-only, safe-stop persistente e nessun vicolo cieco.
- [ ] **Step 2:** Test rosso.
- [ ] **Step 3:** Implementare timeline e controlli senza duplicare stato client.
- [ ] **Step 4:** Test verde.
- [ ] **Step 5:** Commit `feat: complete governor and validation controls`.

### Task 7: Accessibilità, responsive e parity gate

**Files:**
- Modify: agenthub/web/index.html
- Modify: agenthub/web_quality.py
- Modify: tests/test_web_quality.py
- Create: tests/e2e/test_ui_capability_parity.py
- Modify: docs/ui-control-matrix.md

- [ ] **Step 1:** Testare label, focus visibile, ordine tastiera, dialog, contrasto, zoom 200%, 1280×720 e stringhe lunghe.
- [ ] **Step 2:** Testare automaticamente che ogni UiCapability abbia controllo DOM, handler, stato permission e almeno un test.
- [ ] **Step 3:** Correggere ogni gap; nessuna allowlist generica.
- [ ] **Step 4:** Eseguire suite completa, ruff, format e mypy.
- [ ] **Step 5:** Generare matrice finale con stato Verified e commit `test: certify complete frontend control parity`.

### Task 8: Prompt, capability, architecture e style parity

**Files:**
- Modify: agenthub/ui_registry.py
- Modify: agenthub/web/index.html
- Modify: tests/test_ui_registry.py
- Modify: tests/test_guscio_browser.py
- Modify: tests/e2e/test_ui_capability_parity.py
- Modify: docs/ui-control-matrix.md

**Controlli obbligatori:**
- Prompt: Progetta con AI, migliora, varianti, prova, dataset, metriche, confronto, baseline, assegnazione e rollback.
- Capability: scopri, filtra, permission diff, sandbox, installa Power Pack, aggiorna, sospendi, assegna e revoca.
- Skill: crea, trigger, strumenti, fonti, esempi, genera test, prova, pubblica, versione e rollback.
- Architecture: nuovo, template, Copilot, aggiungi nodo, collega, configura porta/edge, valida, stima, dry-run, step, breakpoint, pausa, riprendi, replay, diff, pubblica e rollback.
- Style: nuovo pack, template, riferimenti, palette/font/layout, pipeline, prova, reviewer, confronto, esporta, pubblica e rollback.
- Universal Composer: modalità Semplice/Esperto, stessa versione e nessuna perdita di configurazione.

- [ ] **Step 1:** Registrare tutte le nuove capability e far fallire il parity test.
- [ ] **Step 2:** Aggiungere test DOM per success/loading/disabled/error/permission/conflict.
- [ ] **Step 3:** Collegare controlli reali; vietati placeholder, bottoni senza handler e configurazione solo JSON.
- [ ] **Step 4:** Eseguire test registry, browser ed E2E; atteso PASS.
- [ ] **Step 5:** Rigenerare la matrice Verified e commit `test: certify ai engineering studio frontend parity`.
