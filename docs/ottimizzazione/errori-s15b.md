# Errori della tappa S15b (parte A)

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Con l'orologio finto a 1000.0, `1000.3 - 1000.0 < 0.3` in virgola mobile: l'osservatore saltava la scansione a 300 ms esatti e due test restavano rossi | Banale | S15b-A (esecutore) | I confronti di intervalli con un orologio a float hanno una tolleranza (`interval - 1e-9`); i test con orologio finto provano anche il passo esatto dell'intervallo (`test_osservatore_non_guarda_prima_di_300_ms`) |
| 2 | L'incarico chiedeva `mypy` sui file toccati, ma l'hook `bash_guard.py` lo vieta in locale (lo esegue la CI) | Banale | S15b-A (regia) | I brief delle tappe non chiedono `mypy` in locale: l'esito si legge dai controlli `quality` con `scripts/rossi-ci.sh <pr>` |
