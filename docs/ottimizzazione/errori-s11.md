# Errori nuovi — S11 (Plancia della squadra)

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 21 | Un `sed` per correggere una riga di Python ha mangiato il `\s` di un'espressione regolare (dentro apici singoli la barra rovesciata si perde), e il test lo ha mostrato solo dopo | Banale | S11 | Le espressioni regolari non si correggono con `sed`: si usa lo strumento Edit con l'ancora minima, poi il test del file |
| 22 | I numeri di riga citati nelle note di una mappa di riuso (non solo nella colonna Sorgente) erano scritti a memoria e uno era sbagliato di una riga (`task-status.ts:35` invece di `:34`) | Banale | S11 | Ogni `file:riga` citato, anche nelle note, si verifica con `sed -n Np` sul sorgente al commit annotato prima di consegnare |
