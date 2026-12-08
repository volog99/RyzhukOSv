# Roadmap

Stato e prossimi passi. Lo stato verificato del codice è in `docs/STATO-SVILUPPO.md` (7 dicembre 2026); le
decisioni e le domande aperte in `docs/idee/quaderno.md`.

## Adesso
1. **Metodo di lavoro (08/12/2026):** PR in bozza `metodo-carlo` con regole, processo, regia, script, hook e agenti.
   Primo lavoro della nuova sessione: portarla al verde e unirla (vedi «Rischi della prima CI»).
2. **Allineamento del repo locale** (regola non negoziabile in `AGENTS.md`): sistemare `origin`, `master` contro
   `main`, branch e worktree locali, con l'ok del capo per ogni cancellazione (dettagli nel quaderno).
3. **Obiettivo del progetto:** da chiedere al capo prima di aprire una richiesta nuova.

## Rischi della prima CI
- Controlli attesi: 8, confermato sulla PR #3 (4 versioni di Python per push e pull_request, un solo workflow
  `quality`). Se la matrice cambia, si cambia `CONTROLLI_ATTESI`.
- `ruff format --check` con il ruff più recente segnala 8 script esistenti già su `main` (`backup_locale`,
  `benchmark_baseline`, `quality_gate`, `run_browser_suite`, `run_t011b_smoke`, `run_t011c_export`,
  `verify_compute_control`, `weave_real_provider_smoke`). Ruff non ha versione fissata in `[dev]`.
- `STATO-SVILUPPO.md` segnala espressioni che richiedono Python 3.12, mentre la CI prova anche 3.10 e 3.11.

## Poi: ordine di ripresa (da `STATO-SVILUPPO.md`)
Ogni punto passa dalle sei fasi del flusso (idea, riuso, spec, piano, esecuzione, fine).
1. Recupero di una missione interrotta (`test_long_running_runtime`, `test_recovery_controller`).
2. Ricerca dei file, allegati, notifiche e prova del terminale.
3. Prove di simulazione e punteggio, poi verifica completa.
4. Percorso dalla plancia con un modello configurato, provato sul PC.
5. Due agenti sul lavoro condiviso.

## Fatto
- 08/12/2026: metodo di lavoro di Carlo portato nel repo (PR `metodo-carlo`, da unire).
