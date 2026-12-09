# Errori della tappa S08 (Live Workspace)

Stesse colonne di `errori.md`; i numeri partono da 80 per non scontrarsi con le altre tappe.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 80 | Le letture del Workspace usavano la stessa connessione SQLite delle scritture: un thread che leggeva mentre un altro aveva una transazione aperta vedeva dati non ancora confermati (in particolare lo stato di una proposta a metà promozione). Visto rileggendo il codice, prima della revisione | Medio | S08 | Le letture passano da una connessione a parte (`_ro`), che vede solo il già scritto; test dei 4 thread sulla stessa testa (`test_ws03_threads_on_one_head_promote_only_once`) |
| 81 | `gc` confrontava l'età dei file con l'orologio dei lease (finto nei test, regolabile): con un orologio diverso da quello del disco nessun blob risultava abbastanza vecchio e nessuno veniva tolto. Test rosso al primo giro | Banale | S08 | L'età dei file si misura con `time.time()`, i lease con l'orologio del server: due cose, due orologi |
| 82 | Nei test, `files or {default}` trattava il progetto vuoto come «niente» e lo riempiva: un caso limite (valore vuoto) non veniva provato. Test rosso al primo giro | Banale | S08 | `is None` per i valori che possono essere vuoti, anche nei test d'aiuto |
