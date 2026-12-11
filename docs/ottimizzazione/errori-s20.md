# Errori della tappa S20

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Dopo un riavvio `RecoveryController.recover` creava una nuova continuazione e la pagava di nuovo: il figlio già eseguito (o partito con esito ignoto) non veniva cercato | Grave | S20 | Prima di creare una continuazione si chiede `paid_continuation`: un figlio fatto si riusa, uno pagato o con esito ignoto ferma la ripresa con «verify»; test `test_resume_no_repeat.py` |
| 2 | `_chain_spend` leggeva solo la tabella `cost_ledger`: la spesa scritta solo nel registro firmato (`record_unconfirmed`) non riduceva il budget del figlio | Grave | S20 | La spesa della catena è il massimo fra tabella e registro (`Ledger.spent_on_task`) per incarico; test `test_spesa_della_catena_letta_dal_registro` |
| 3 | L'ultimo tentativo del recupero veniva eseguito (e pagato) ma mai giudicato: un esito accettabile usciva come `max_attempts`, quindi da rifare. I finti cicli di `test_recovery_controller.py` erano fermi a prima di `cc716c4` (niente status/result/stages né prove) e i due test erano finiti in baseline | Medio | S20 | Il controller giudica anche l'ultimo ciclo; i finti cicli hanno la forma di `AgentCycle`; righe tolte da `tests_baseline.txt` |
| 4 | `scripts/commit.sh` fa anche il push se non si passa `NO_PUSH=1`: contrario a «push solo a fine giro» | Banale | S20 | Negli incarichi delle tappe: `NO_PUSH=1 scripts/commit.sh` fino al push di fine giro |
| 5 | Primo giro di CI rosso su mypy (2 errori in `long_running_runtime.py`: `dict.get` su un valore che poteva essere `None`): mypy non lanciato in locale per il limite di RAM | Banale | S20 | Con poca RAM si annotano i tipi dei valori letti da dict non fidati (`found = d.get(k)`, poi `x: dict[str, Any] = found if isinstance(found, dict) else {}`) |
