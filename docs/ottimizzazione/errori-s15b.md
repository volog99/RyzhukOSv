# Errori della tappa S15b (parte A)

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Con l'orologio finto a 1000.0, `1000.3 - 1000.0 < 0.3` in virgola mobile: l'osservatore saltava la scansione a 300 ms esatti e due test restavano rossi | Banale | S15b-A (esecutore) | I confronti di intervalli con un orologio a float hanno una tolleranza (`interval - 1e-9`); i test con orologio finto provano anche il passo esatto dell'intervallo (`test_osservatore_non_guarda_prima_di_300_ms`) |
| 2 | L'incarico chiedeva `mypy` sui file toccati, ma l'hook `bash_guard.py` lo vieta in locale (lo esegue la CI) | Banale | S15b-A (regia) | I brief delle tappe non chiedono `mypy` in locale: l'esito si legge dai controlli `quality` con `scripts/rossi-ci.sh <pr>` |
| 3 | L'incarico di correzione della PR #93 chiedeva un solo comando `pytest` su 4 file di test, ma `bash_guard.py` ne ammette al massimo 3: comando fermato e nessuna modifica applicata (lo script di modifica era nella stessa riga) | Banale | S15b-A (correzione #93) | I brief elencano al massimo 3 file di test per comando; gli script che modificano file non stanno nello stesso comando di `pytest` |
| 4 | Le scansioni parziali (oltre `MAX_FILES`) davano finte cancellazioni e, cambiando l'ordine del disco, anche finte creazioni | Medio | S15b-A (correzione #93) | Con `partial` i file non visti restano in base e quelli mai visti entrano senza evento (`test_oltre_max_files_niente_finte_cancellazioni`, con ordine del disco che cambia) |
| 5 | Il confronto dei percorsi senza maiuscole non bastava: punti e spazi finali, `:flusso` e nomi corti 8.3 (`GIT~1`, `ENV~1`) aprono su Windows lo stesso file con un altro nome e aggiravano DENIED, lease e `is_sensitive` | Medio | S15b-A (delta-revisione #93) | Ogni parte di un percorso che arriva da un agente passa da `native_edit.windows_alias` e, se è un alias, viene rifiutata (`test_alias_windows_rifiutati`); in `edit.live` un alias conta come segreto |
