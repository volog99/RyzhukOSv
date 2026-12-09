# Errori della tappa S07 (Weave: stesso file, feed, assegnazione, crash)

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| S07-1 | Un test dava per scontato che cambiare una funzione chiamata rendesse STALE chi la chiama: invece `stage` ricostruisce sul testo di ora e il simbolo resta uguale. La dipendenza conta solo al `rebase` | Banale | S07 | Il test mette la transazione in STAGED prima dell'altro commit, poi `verify` la porta a STALE; il rifiuto del `rebase` per dipendenza cambiata è provato lì |
| S07-2 | Scrivere test con un heredoc Python e `\n` dentro stringhe di codice ha spezzato la riga del file di test | Banale | S07 | Nei file generati da script le sequenze `\n` si raddoppiano o si usa una stringa grezza; il lint di collection lo prende subito |
