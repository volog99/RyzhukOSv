# Verifica obbligatoria

1. Prima di dichiarare successo, esegui comandi reali e controlla exit code e output.
2. Distingui test non eseguito, skipped, fallito e superato.
3. Non modificare o indebolire test per nascondere un errore dell'implementazione.
4. Testa percorso positivo, input invalido, permesso negato, errore dipendenza e ripresa quando applicabili.
5. Per bug, aggiungi un test di regressione.
6. Per persistenza, verifica round-trip, migrazione e riavvio.
7. Per azioni esterne, verifica idempotenza e dry-run/fixture prima del live.
8. Per frontend, verifica rendering, stato loading/error/success e flusso utente; esegui test accessibilità se disponibili.
9. Per sicurezza, verifica segreti, ACL, validazione input e comportamento fail-closed.
10. Se un controllo non può essere eseguito, dichiaralo con motivo, rischio e comando che resta da eseguire.
