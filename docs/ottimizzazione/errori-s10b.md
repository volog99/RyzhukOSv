# Errori della tappa S10b

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 121 | L'aiuto dei test `who or self.a` trasformava l'agente vuoto `{}` nell'agente con permessi: il caso «valore vuoto» passava per sbaglio | Banale | S10b (API) | Negli aiuti dei test un valore vuoto non si sostituisce con `or`: «assente» è `None`; il caso vuoto chiama la funzione direttamente (`tests/test_weave_api.py`, `test_empty_values_do_not_break`) |
| 122 | Il banco toglieva dalla coda la proposta prima di sapere se la promozione era riuscita: chi perdeva il CAS spariva e il rapporto avrebbe mostrato «perse 2» a carico di Weave | Medio | S10b (banco) | In un ciclo di tentativi un elemento esce dalla coda solo dopo il successo; un numero sfavorevole del banco si verifica con un test prima di pubblicarlo (`tests/test_banco_weave.py`, `test_contended_promotions_lose_nothing`) |
| 123 | Un `mkdir ../../../tmp_s10b` ha creato una cartella fuori dal worktree | Banale | S10b (preparazione) | Le cartelle di prova si creano con `tempfile` o dentro il worktree, mai con percorsi verso l'alto |
| 124 | Uno script Python in heredoc che contiene la parola `git` viene rifiutato dalla guardia del worktree, anche se non lancia git | Banale | S10b (modifiche) | Le sostituzioni nei file si fanno con Edit; gli script da eseguire si scrivono in un file temporaneo fuori dal repository e si lanciano a parte |
