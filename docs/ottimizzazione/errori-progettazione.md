# Errori della progettazione (bozza)

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 82 | Carlo ha detto al capo che la #40 portava il test rafforzato di S09 e che il blocco era chiuso, senza verificare che 264e66b fosse su main | Medio | Progettazione (Carlo) | Dopo ogni unione Carlo verifica il commit atteso con `git merge-base --is-ancestor <commit> origin/main` prima di dirlo al capo |
