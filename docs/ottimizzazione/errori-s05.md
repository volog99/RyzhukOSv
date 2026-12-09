# Errori della tappa S05 (ponte Weave)

Si riuniscono in `errori.md` alla chiusura del blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Un comando bash composto con un indirizzo di GitHub (cartella temporanea, poi download) è stato rifiutato dal guard del worktree | Banale | S05 | Nel worktree i comandi con un indirizzo di GitHub si danno uno per volta: prima `mktemp`, poi ogni `curl` da solo |
| 2 | Il primo controllo «file tutto CRLF» guardava solo se restavano `\r` isolati: un file con una sola riga CRLF passava per «tutto CRLF» e veniva normalizzato. Preso dal test sui fine riga misti | Medio | S05 | Un controllo «tutto il file è così» conta tutti i casi (`count("\r") == count("\n") == count("\r\n")`) e ha un test col caso misto |
| 3 | Il contratto `bridge.py` è stato scritto prima del suo test (TDD non rispettato per quel file; il ponte invece è nato dai test rossi) | Banale | S05 | Il test del contratto si scrive per primo anche quando la forma sembra ovvia: andata e ritorno, rifiuti e valori vuoti |
