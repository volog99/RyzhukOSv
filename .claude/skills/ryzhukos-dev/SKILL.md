---
name: ryzhukos-dev
description: Use when starting, implementing or finishing any development task in the Ryzhuk OS repository (new feature, bugfix, new module, new route or contract) to follow the project workflow, scripts and checklists.
---
# Ryzhuk OS — flusso di sviluppo

Regole generali in `AGENTS.md`; regole tecniche in `.clinerules/`; processo in
`docs/ottimizzazione/processo-di-lavoro.md`; regia in `docs/ottimizzazione/regia.md`.

## Richiesta nuova (sei fasi)
1. **Idea:** domande di chiarimento con opzioni e una consigliata; si esplora il codice (`docs/STATO-SVILUPPO.md`,
   «Dove esiste il codice»). Prima di proporre si legge `docs/idee/quaderno.md`.
2. **Riuso:** progetto, poi online (subagent `ricercatore-riuso`, tabella in `docs/riuso/`). Nessuna dipendenza
   nuova senza ok del capo; solo licenze permissive, annotate in `THIRD_PARTY_NOTICES.md`.
3. **Spec** in `docs/superpowers/specs/` dopo domande e ok del capo.
4. **Piano** in `docs/superpowers/plans/`: tappe con una PR ciascuna e registro di avanzamento; serve l'ok (vedi
   quaderno, domanda aperta su chi approva i piani).
5. **Esecuzione:** la sessione principale fa regia (`scripts/avvia-regia.sh`); ogni tappa a un `esecutore-tappa` in
   un worktree; `revisore-pr` sul diff se tocca `ryzhuk_os/`.
6. **Fine:** CI verde, prova reale, documenti (roadmap, architettura, quaderno), retrospettiva, niente in sospeso.

## Avvio task
- `git fetch origin main && git checkout -b <nome> origin/main` (in un worktree se in parallelo).
- Leggi `docs/ottimizzazione/regole-errori.md` (estratto; `errori.md` mai intero), gli `errori-<tappa>.md` dei
  blocchi in corso (non ancora nell'estratto) e la sezione utile di spec e piano (`grep -n` poi
  `sed -n A,Bp`), mai il file intero.
- Leggi `.clinerules/00-ryzhukos-core.md` e solo le regole delle aree toccate.

## Script da usare
| Script | A cosa serve |
|---|---|
| `scripts/commit.sh "msg" [file...]` | commit con il trailer della sessione |
| `scripts/pr-stato.sh <n>` | stato della PR in una riga (controlli, conflitti, bozza) |
| `scripts/attendi-ci.sh <n>` | aspetta la CI senza `--watch` (in background) |
| `scripts/rossi-ci.sh <pr\|run>` | solo le righe rosse dei log (max 40) |
| `scripts/unisci-tappa.sh <n>` | unione con N/N verdi, cancella solo il branch della PR, allinea `main` solo se il principale è su `main` |
| `scripts/stato-lavori.sh` | PR, worktree, branch e allineamento di `main` con `origin/main` |
| `scripts/avvia-regia.sh <nome> <brief.md>` | avvia una sessione di regia (`--dry-run` per provarla) |
| `scripts/outline.sh <file>` | struttura di un file prima di leggerlo |
| `py -3 -I scripts/riunisci_errori.py` | a fine blocco, accoda gli `errori-<tappa>.md` in `errori.md` |
| `python scripts/verify_contract_registry.py` | rotte e tipi nuovi presenti nel registro dei contratti |
| `scripts/installa-hook.sh` | installa `.githooks/pre-push` (una volta per clone) |

## Durante la task
- TDD: test rosso, codice minimo, verde. In locale solo `python -m pytest tests/<file> -q` e
  `ruff check` / `ruff format --check` sui file toccati. `scripts/quality_gate.py` e la suite del browser li
  esegue la CI.
- Python 3.10 (la CI prova 3.10–3.13): niente sintassi più nuova.
- Moduli autorevoli da estendere, mai aggirare: `permissions.py`, `gate.py`, `ledger.py`, `vault.py`, `Store`,
  `WorkflowStore`, `ToolCatalog`, `Governor`.
- Stesso rosso 2 volte con correzioni equivalenti: stop e debug sistematico.
- Errori nuovi in `docs/ottimizzazione/errori-<tappa>.md`, mai direttamente in `errori.md`.

## Fine milestone
- Autorevisione: permesso e audit per ogni azione nuova, valori vuoti provati, parità backend–plancia
  (`.clinerules/20-frontend-parity.md`), deviazioni dallo spec scritte nella PR.
- `docs/ottimizzazione/<blocco>.md`: consumo per tappa, sprechi, ottimizzazioni applicate subito a regole, script o
  skill. `riunisci_errori.py` nella PR di chiusura.

## Chiusura task
- PR con titolo in italiano, unita solo con tutti i controlli verdi (`scripts/unisci-tappa.sh`).
- Roadmap aggiornata (in parallelo: la riga va nella descrizione della PR).
- A fine lavoro `main` locale = `origin/main`, nessun branch o worktree se non quelli dei lavori in corso
  (`scripts/stato-lavori.sh` lo mostra).
