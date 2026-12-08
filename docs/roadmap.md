# Roadmap

Stato e prossimi passi. Lo stato verificato del codice è in `docs/STATO-SVILUPPO.md` (7 dicembre 2026); le
decisioni e le domande aperte in `docs/idee/quaderno.md`.

## Adesso
Traguardo (08/12/2026, uso personale): nucleo con modello vero, agenti di codice esterni, più agenti, modelli
locali. Dettagli nel quaderno.
1. **Allineamento del repo:** analisi di `master` (16 commit), della PR #1 (53 commit) e di `fix/codec-e-fstring`;
   si porta in `main` solo il buono, poi la cartella principale passa a `main` con l'ok del capo.
2. **Piano delle tappe verso il traguardo:** prima missione vera con un modello via API (tetto 10 € al mese), nucleo
   + Synapse/Weave insieme; uffici siti e sportello clienti da eliminare con l'ok del capo sui file.
3. **Spec «Plancia della squadra» approvato dal capo (08/12/2026)** (`docs/superpowers/specs/2026-12-08-plancia-squadra-design.md`).
4. **Piano «Plancia della squadra» approvato dal capo (08/12/2026)** (`docs/superpowers/plans/2026-12-08-plancia-squadra.md`,
   30 tappe S01–S25, una PR ciascuna, registro nel piano). Prossimo passo: S01 (nucleo).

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
- 08/12/2026: metodo di lavoro di Carlo unito (PR #2); CI attiva e verde (PR #3); branch già uniti cancellati.
