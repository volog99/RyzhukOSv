# Errori della tappa S01 (porta unica dei costi)

Stesse colonne di `errori.md`; si riuniscono con `scripts/riunisci_errori.py` alla chiusura del blocco.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| S01-1 | Il test della sentinella creava l'agente con `credential_id=` invece di `credentialId=`: `Store.add_agent` ignora le chiavi sconosciute senza errore, il modello finto riceveva una chiave vuota e la prova sarebbe passata anche se la chiave fosse uscita | Medio | S01 | Un test sulla privacy controlla anche che il segreto sia arrivato davvero al modello finto (`assertEqual(fake.secrets, [SENTINEL])`), non solo che manchi dai log |
| S01-2 | Il comando composto (heredoc più `cat >>`) è stato rifiutato dall'isolamento del worktree: un giro e il testo del codice spesi a vuoto | Banale | S01 | Nel worktree le modifiche ai file si fanno con Edit e Write; Bash solo per comandi semplici |
| S01-3 | Prima PR: con un modello fuori listino la riserva pessimistica scadeva dopo 15 minuti senza `settle`, mentre `add_message` scriveva 0 $; la chiamata finiva per valere zero (trovato dalla revisione indipendente) | Grave | S01 | Ogni stima che scade va provata fino in fondo: test «nessun settle → il tetto la conta comunque» (`TestUnknownPriceCountsWithoutSettle`); la voce di costo scritta è sempre ≥ della stima pessimistica su un servizio a pagamento |
| S01-4 | Prima PR: `guard` leggeva la spesa e inseriva la riserva in due momenti; riserve scadute mai tolte; riserva di 15 minuti contro una finestra di `settle` di 24 ore; massimo pessimistico solo sul listino nel codice | Medio | S01 | Lettura, controllo e scrittura di un tetto stanno sotto un lucchetto, con un test a due thread; due durate che descrivono la stessa cosa sono una costante sola |
| S01-5 | `Path.write_text` su Windows ha riscritto `ledger.py` con fine riga CRLF | Banale | S01 | Le modifiche ai file si fanno con Edit; se serve uno script, `write_bytes` o `newline="\n"` |
