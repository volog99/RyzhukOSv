# Registro degli errori e regole per non ripeterli

Unico registro degli errori del progetto, anche per la progettazione (Carlo). Le bozze per tappa
`errori-<tappa>.md` si riuniscono qui con `scripts/riunisci_errori.py`.

Da leggere all'inizio di ogni task. Ogni errore commesso va aggiunto con:
- la gravità: Banale, Medio, Grave o Critico;
- la regola applicata, che cita il test, il lint o lo script che la fa rispettare. Se nessun controllo la fa
  rispettare e la gravità è Grave o Critico, la regola va anche in `AGENTS.md` («Regole dagli errori»).

Un «|» nel testo, anche dentro `codice`, si scrive «\|». `scripts/controlla_errori.py` controlla colonne, regola e
gravità di questo file e degli `errori-*.md`; gira nell'hook pre-push e in `scripts/commit.sh`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | `scripts/unisci-tappa.sh` nella prima versione poteva cancellare file non tracciati, perdere commit non spinti e cancellare un branch remoto riusato con lo stesso nome | Grave | Metodo di Carlo (PR #2) | Pulizia solo con worktree pulito, branch locale antenato del commit unito e `--force-with-lease` sullo SHA unito; lo provano gli 11 test di `tests/test_unisci_tappa.py` |
| 2 | Carlo ha chiesto `CONTROLLI_ATTESI=4` contando le versioni di Python e non gli eventi: con 4 lo script avrebbe unito una PR con i controlli ancora in corso | Medio | Progettazione (Carlo) | `scripts/controlli_pr.py` calcola i nomi distinti da `EVENTI_PER_CONTROLLO`; il valore atteso resta 8 (4 versioni × 2 eventi) |
| 3 | Due agenti in parallelo hanno usato la stessa cartella temporanea e si sono sovrascritti i file | Medio | Progettazione (Carlo) | Ogni brief di agente nomina una cartella temporanea sua (`tmp/<agente>`) e vieta le altre |
