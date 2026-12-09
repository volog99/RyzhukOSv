# Errori della tappa S05 (ponte Weave)

Si riuniscono in `errori.md` alla chiusura del blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Un comando bash composto con un indirizzo di GitHub (cartella temporanea, poi download) è stato rifiutato dal guard del worktree | Banale | S05 | Nel worktree i comandi con un indirizzo di GitHub si danno uno per volta: prima `mktemp`, poi ogni `curl` da solo |
| 2 | Il primo controllo «file tutto CRLF» guardava solo se restavano `\r` isolati: un file con una sola riga CRLF passava per «tutto CRLF» e veniva normalizzato. Preso dal test sui fine riga misti | Medio | S05 | Un controllo «tutto il file è così» conta tutti i casi (`count("\r") == count("\n") == count("\r\n")`) e ha un test col caso misto |
| 3 | Il contratto `bridge.py` è stato scritto prima del suo test (TDD non rispettato per quel file; il ponte invece è nato dai test rossi) | Banale | S05 | Il test del contratto si scrive per primo anche quando la forma sembra ovvia: andata e ritorno, rifiuti e valori vuoti |
| 4 | La voce `weave` era registrata nel costruttore di `Store`: aprire l'archivio scriveva 11 manifest ed emetteva 11 eventi di dominio, e `test_save_emits_a_domain_event` dava `12 != 1` in CI su 8/8. In locale non era stato eseguito `tests/contracts/` intero | Grave | S05 | Aprire `Store` non scrive niente: i semi vanno nel catalogo e si scrivono al primo uso (`ToolCatalog(seeds=...)`, test `test_opening_the_store_writes_nothing`); chi tocca `Store.__init__` esegue tutta `tests/contracts/` |
| 5 | Un commento prometteva un limite di uscita (`MAX_OUTPUT_BYTES`), ma il controllo avveniva solo dopo aver letto tutto in memoria con `capture_output` | Medio | S05 | Un limite si fa rispettare durante la lettura (a blocchi, con arresto del programma) e ha il suo test |
| 6 | La versione del programma esterno era verificata una volta per sempre (booleano), anche se cambiavano percorso o file | Medio | S05 | Una verifica in cache porta con sé l'identità di ciò che ha verificato (riga di comando, dimensione e data dei file) |
