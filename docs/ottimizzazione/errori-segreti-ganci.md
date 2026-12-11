# Errori della tappa segreti-ganci

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il brief indicava `store.py` riga 84 come colonna dei ganci: è `credentials.secret`, viva (sigillata, letta da `credential_secret`); la colonna dei ganci è `event_hooks.secret`, tolta dallo schema in G1 e rimasta solo nei DB vecchi. Trovato col grep chiesto dal brief, prima di toccare codice | Grave | Progettazione (Carlo) | Un brief che fa cancellare o svuotare dati nomina tabella e colonna, non una riga di file; l'esecutore verifica con grep e `git log -S` prima di scrivere. Nessun controllo: la regola riguarda il testo dei brief, che nessuno script può giudicare; sta in AGENTS.md |
| 2 | La prima prova sui byte del file usava una sola riga: SQLite riscriveva la pagina da capo e la prova passava anche senza `secure_delete` (prova debole) | Medio | segreti-ganci | Una prova di cancellazione sicura si valida togliendo la protezione (mutazione) e vedendola rossa; in `tests/test_ganci_segreti.py` più righe nella stessa pagina e finestre di 8 byte |
