# Errori della tappa PG0b-2b (cuciture di egress)

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il primo commit della tappa è fallito: nel worktree non c'era il trailer (`ryzhukos-trailer` assente nella cartella `.git` comune) e l'incarico non diceva di passarlo | Banale | PG0b-2b (esecutore) | Un esecutore in worktree passa il trailer con `RYZHUK_TRAILER=… scripts/commit.sh`; `commit.sh` si ferma con un messaggio chiaro, quindi nessun commit parte senza attribuzione |
