# Errori della tappa S19

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il piano metteva le sotto-attivita' del progetto nell'ufficio `web`, ma `tests/test_architecture_offices.py` vieta i vecchi uffici nel codice nuovo: scoperto solo scrivendo il test | Banale | S19 | Prima di scrivere un ordine di lavoro nuovo si legge `test_architecture_offices.py`; le sotto-attivita' prendono un ruolo e restano in `Office.DIRECTION` |
| 2 | Il guardiano dei comandi del worktree rifiuta i comandi composti (heredoc piu' `sed` piu' piu' passi) come «troppo complessi da verificare»: giri persi a riformularli | Banale | S19 | Le modifiche ai file si fanno con Edit; in Bash un comando semplice per chiamata |
| 3 | `with_phase` passava a `replace` un valore unione (fase o testo) dove il campo vuole solo `ProjectPhase`: mypy rosso in CI, perche' quel giorno mypy era vietato in locale per la RAM | Banale | S19 | Un argomento unione di enum e testo si normalizza con `scelta(...)` prima di `replace`; nei giorni senza mypy locale si rilegge ogni `replace` o costruttore che riceve tipi unione |
