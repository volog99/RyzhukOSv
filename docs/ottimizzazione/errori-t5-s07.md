# Errori della tappa S07 (Weave: stesso file, feed, assegnazione, crash)

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| S07-1 | Un test dava per scontato che cambiare una funzione chiamata rendesse STALE chi la chiama: invece `stage` ricostruisce sul testo di ora e il simbolo resta uguale. La dipendenza conta solo al `rebase` | Banale | S07 | Il test mette la transazione in STAGED prima dell'altro commit, poi `verify` la porta a STALE; il rifiuto del `rebase` per dipendenza cambiata è provato lì |
| S07-2 | Scrivere test con un heredoc Python e `\n` dentro stringhe di codice ha spezzato la riga del file di test | Banale | S07 | Nei file generati da script le sequenze `\n` si raddoppiano o si usa una stringa grezza; il lint di collection lo prende subito |
| S07-3 | Prima revisione: il diario non tagliava la coda spezzata, quindi la riga scritta dopo un arresto si attaccava al frammento e andava persa al riavvio (anche lo STALE di `recover`). Trovato dalla revisione, non dai test | Grave | S07 | Ogni scrittura su un file di righe controlla che il file finisca con `\n`; test «frammento + riga successiva + riavvio» |
| S07-4 | Controlli di protezione su percorsi scritti come arrivano (`gate.py.`, spazio finale, `:$DATA`, nomi 8.3, `.git.`): il nome vero è un'altra cosa | Medio | S07 | Si normalizza il nome e si controlla anche il percorso risolto, nel livello ibct e nel gateway |
| S07-5 | I controlli obbligatori di §12.4 dipendevano da `requested_gates`, scelto dall'agente; lo stato `spec_version` non finiva nel diario | Medio | S07 | La policy aggiunge i controlli da percorso e contenuto; ogni stato che serve alla ripartenza ha un record nel diario |
