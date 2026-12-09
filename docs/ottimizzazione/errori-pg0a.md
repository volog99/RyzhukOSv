# Errori della tappa PG0a

Stesse colonne di `errori.md`; numeri liberi, li assegna la chiusura del blocco (`scripts/riunisci_errori.py`).

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| - | `mentions._clean_path` toglieva anche il punto iniziale: `@file:.env` diventava `env`, quindi i file nascosti non si potevano citare e il controllo dei file riservati non vedeva `.env` (preesistente) | Medio | PG0a | A sinistra si tolgono solo le parentesi e le virgolette di apertura. Test `test_mention_di_un_file_riservato` in `tests/test_recinto.py` |
| - | Sostituzione con `python - <<EOF` su Windows: lo script da stdin è letto in cp1252, la stringa con `→` non combacia e l'`assert` ferma la modifica (nessun danno, giro perso) | Banale | PG0a | Testi con caratteri non ASCII: strumento Edit, oppure `python -X utf8`; mai uno script da stdin che li contiene |
