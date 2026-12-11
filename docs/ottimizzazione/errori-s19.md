# Errori della tappa S19

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il piano metteva le sotto-attivita' del progetto nell'ufficio `web`, ma `tests/test_architecture_offices.py` vieta i vecchi uffici nel codice nuovo: scoperto solo scrivendo il test | Banale | S19 | Prima di scrivere un ordine di lavoro nuovo si legge `test_architecture_offices.py`; le sotto-attivita' prendono un ruolo e restano in `Office.DIRECTION` |
| 2 | Il guardiano dei comandi del worktree rifiuta i comandi composti (heredoc piu' `sed` piu' piu' passi) come «troppo complessi da verificare»: giri persi a riformularli | Banale | S19 | Le modifiche ai file si fanno con Edit; in Bash un comando semplice per chiamata |
| 3 | `with_phase` passava a `replace` un valore unione (fase o testo) dove il campo vuole solo `ProjectPhase`: mypy rosso in CI, perche' quel giorno mypy era vietato in locale per la RAM | Banale | S19 | Un argomento unione di enum e testo si normalizza con `scelta(...)` prima di `replace`; nei giorni senza mypy locale si rilegge ogni `replace` o costruttore che riceve tipi unione |
| 4 | Il documento di una porta era tagliato a 2000 caratteri prima dell'impronta `ApprovalBinding`: una modifica oltre il 2000° carattere lasciava valido l'ok vecchio del capo (trovato in revisione della #83) | Grave | S19 | L'impronta di un ok copre sempre il testo intero; un testo troppo lungo si rifiuta con messaggio, mai tagliato in silenzio. Controllo: `test_impronta_su_tutto_il_testo` |
| 5 | Al ritorno in `rolled_back` restava l'ok del prodotto, e l'id del progetto accettava lettere accentate che la rotta rifiuta; corpi non oggetto o con surrogati davano 500 col nome dell'eccezione | Medio | S19 | Un ritorno indietro toglie gli ok della consegna; gli id seguono la stessa regex della rotta; ogni rotta valida il corpo (oggetto, UTF-8) e risponde 400 in italiano con riga nel registro |
| 6 | Il capo approvava un'impronta senza vedere il testo: il documento non era salvato | Medio | S19 | Ciò che il capo approva si salva (checkpoint) e si mostra accanto al pulsante, con `esc()` |
