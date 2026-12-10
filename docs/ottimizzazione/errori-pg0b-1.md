# Errori della tappa PG0b-1 (egress)

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il filtro d'uscita saltava ogni cartella `data` a qualunque profondità (riuso di `files.NASCOSTE`), così il `.env` in `data/` di un progetto restava fuori | Medio | PG0b-1 (revisione #45) | Riusare un elenco di esclusioni di un altro modulo solo dopo aver verificato che lo scopo coincida; test `test_cartella_data_del_progetto_filtrata` |
| 2 | Commenti e valori comuni dei file sensibili (`configuration`, `localhost`, `production`, URL OAuth) diventavano segreti e rompevano il testo in uscita | Medio | PG0b-1 (revisione #45) | Ogni regola che ricava segreti da un testo ha un test con i falsi positivi tipici accanto a quelli veri; test `test_commenti_e_valori_comuni_restano` |
| 3 | Il controllo AST saltava le chiamate indirette: un chiamante nuovo di `safe_http.post` fuori mappa passava | Medio | PG0b-1 (revisione #45) | Ogni categoria di righe che un controllo salta ha una riga nel file finto degli aggiramenti; prova di mutazione nel rapporto |
