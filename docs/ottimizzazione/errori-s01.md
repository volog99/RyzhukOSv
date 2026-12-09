# Errori della tappa S01 (porta unica dei costi)

Stesse colonne di `errori.md`; si riuniscono con `scripts/riunisci_errori.py` alla chiusura del blocco.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| S01-1 | Il test della sentinella creava l'agente con `credential_id=` invece di `credentialId=`: `Store.add_agent` ignora le chiavi sconosciute senza errore, il modello finto riceveva una chiave vuota e la prova sarebbe passata anche se la chiave fosse uscita | Medio | S01 | Un test sulla privacy controlla anche che il segreto sia arrivato davvero al modello finto (`assertEqual(fake.secrets, [SENTINEL])`), non solo che manchi dai log |
| S01-2 | Il comando composto (heredoc più `cat >>`) è stato rifiutato dall'isolamento del worktree: un giro e il testo del codice spesi a vuoto | Banale | S01 | Nel worktree le modifiche ai file si fanno con Edit e Write; Bash solo per comandi semplici |
