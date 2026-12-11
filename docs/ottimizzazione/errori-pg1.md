# Errori della tappa PG1 (contratti e schemi di Progetti)

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Un comando Bash con un heredoc che crea un file di test e, in coda, `pytest` su 4 file: l'hook `bash_guard.py` ha fermato l'intero comando e il file non è stato scritto; me ne sono accorto solo al giro di prova successivo | Banale | PG1 | I file nuovi si scrivono con lo strumento di scrittura, non in un comando Bash insieme ad altro; `pytest` in locale su al massimo 3 file per comando (limite dell'hook) |
| 2 | Primo test di parità sui casi vietati di `GitHubActionRequest`: ogni dato cambiato portava l'impronta vecchia, quindi la classe falliva per l'impronta e non per il campo, e il test passava senza provare nulla | Medio | PG1 | Nei test dei campi di un contratto con impronta si toglie l'impronta (la classe la ricalcola), così l'errore è quello del campo (`tests/contracts/test_github_action.py`) |
