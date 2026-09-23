# RyzhukOS Office Lab and Workbench — Execution Index

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement one plan at a time. Steps use checkbox syntax for tracking.

**Goal:** Portare RyzhukOS dalla baseline attuale al Workbench locale completo descritto nella specifica, con UI per ogni funzione.

**Architecture:** SQLite resta autorevole; Python 3.10+ gestisce domini e API; la UI locale estende agenthub/web/index.html e i bundle vendor già presenti. Riutilizzare terminal.py, files.py, tasks.py, worktree.py, connectors.py, tool_catalog.py e telemetry.py; non creare implementazioni parallele.

**Tech Stack:** Python 3.10+, SQLite, httpx, HTML/CSS/JavaScript locale, CodeMirror 6, xterm.js, pytest, Ruff, mypy.

**Spec:** docs/superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md

## Global Constraints

- Repository unico: RyzhukAI/RyzhukOS; nessuna integrazione ryzhukai.net.
- Owner-only per Governor e configurazioni globali.
- Preventivi esclusivamente simulati.
- Ogni funzione richiede persistenza, UI, autorizzazione, audit, error states, test e restart survival.
- Nessun segreto in prompt, log, commit o tabelle applicative.
- Nessuna modifica diretta del branch protetto.
- design/canvas resta read-only.
- Modalità Semplice ed Esperto condividono lo stesso stato.
- Test mirati durante TDD; suite completa soltanto ai gate.
- Massimo due tentativi di correzione per lo stesso errore, poi stop con diagnosi.

## Review Focus

- Percorsi con .., symlink o root esterne devono essere rifiutati.
- Riavvio durante un job non deve duplicare effetti.
- Provider parzialmente offline non deve annullare gli altri risultati.
- File modificato esternamente non deve essere sovrascritto.
- Token, chiavi e variabili sensibili non devono apparire in API o audit.

## Ordine vincolante

- [ ] Piano 01 — baseline, migrazioni e contratti persistenti.
- [ ] Piano 02 — Workbench, Workspace, terminale e Activity Center.
- [ ] Piano 03 — Office Studio e Model Discovery multi-provider.
- [ ] Piano 04 — Form Studio, Front Desk e preventivo simulato.
- [ ] Piano 05 — GitHub Workspace e Tool & Plugin Center.
- [ ] Piano 06 — Command Center, API Studio, Data Studio, Notebook ed Environment Manager.
- [ ] Piano 07 — Execution Lab, Test Center, osservabilità e demo.
- [ ] Piano 08 — Prompt Architect, Registry, Laboratory e Universal Composer.
- [ ] Piano 09 — Capability Hub, Power Pack e Skill Studio.
- [ ] Piano 10 — AI Architecture Studio e runtime visuale.
- [ ] Piano 11 — Creative Style Studio e pipeline riproducibili.
- [ ] Piano 12 — Parità completa frontend, controlli, accessibilità e gate finale.

Non iniziare un piano se il precedente non ha commit, test mirati verdi e checkpoint aggiornato.

## Protocollo Cline/Cleane + DeepSeek

1. Leggere soltanto specifica, questo indice e il piano corrente.
2. Eseguire rg sui simboli indicati prima di aprire file completi.
3. Registrare baseline mirata nel checkpoint del piano.
4. Implementare un task alla volta: test rosso, codice minimo, test verde, refactor locale, commit.
5. Non riscrivere agenthub/web/index.html integralmente: modifiche localizzate e test web.
6. Non aggiungere dipendenze se la capacità esiste già nel repository o nella libreria standard.
7. Al termine riportare soltanto commit, file, test, diff funzionale, rischi e blocchi.
8. Se lo stato reale contraddice firme o percorsi del piano, fermarsi e aggiornare il piano prima del codice.

## Quality gates

Per ogni piano:
```bash
python -m pytest <test-mirati> -q
python -m ruff check agenthub tests
python -m mypy agenthub
```

Al termine del Piano 12:
```bash
python -m pytest -q
python -m ruff check agenthub tests
python -m ruff format --check agenthub tests
python -m mypy agenthub
```

## Checkpoint canonico

Creare e aggiornare docs/superpowers/checkpoints/office-lab-workbench.md con: piano/task, ultimo commit, test eseguiti, decisioni, debito noto e prossimo passo. Non copiare log lunghi.
