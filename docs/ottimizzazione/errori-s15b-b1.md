# Errori della tappa S15b (parte B1)

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 131 | Lanciato `mypy` in locale insieme a pytest, contro l'incarico («niente mypy in locale»): fermato dall'hook, un giro perso | Banale | S15b-B1 | `.claude/hooks/bash_guard.py` lo blocca; in locale solo pytest del file e ruff dei file toccati |
| 132 | Metodo di test inserito prima di `class TestPublish` lasciando le due righe vuote sopra: indentazione giusta ma formato sbagliato | Banale | S15b-B1 | `ruff format --check` sui file toccati prima del commit (hook pre-push) |
| 133 | Le proposte salvavano su disco `params.permessi` dell'agente e `apply`/`rollback` li passavano al Gate: dopo un riavvio valeva un permesso abbassato dal capo come se fosse ancora acceso, e chi modifica `proposals.store` si assegnava `on` | Grave | S15b-B1 (revisione #98) | Sul disco solo l'id dell'agente; ogni azione che passa dal Gate rilegge l'agente dallo Store e rifiuta, con riga nel registro, se non c'è più (`test_permesso_abbassato_*`, `test_permessi_inventati_*`, `test_agente_cancellato_*`) |
| 134 | Lo stato a metà di `apply`/`rollback` restava solo in memoria: un crash tra la scrittura del file e il salvataggio lasciava la proposta `open` (o `applied`) con il file già cambiato | Medio | S15b-B1 (revisione #98) | `applying`/`rolling_back` si salvano con l'id di transazione prima di toccare i file e al caricamento si riconciliano con il journal, senza riapplicare (`test_crash_durante_*`, un caso per ogni punto) |
| 135 | Una sola riga non valida rendeva inutilizzabile tutta la scrivania e `_save` scartava in silenzio righe e ricevute non risolvibili | Medio | S15b-B1 (revisione #98) | Riga non valida saltata con riga nel registro e conservata al salvataggio; errore solo per l'archivio intero illeggibile (`test_riga_*`, `test_salvataggio_tiene_*`) |
| 136 | Un file OneDrive scaricato con mtime e dimensione uguali restava senza testo: il primo diff vero diventava «binario» | Banale | S15b-B1 (revisione #98) | L'osservatore ricorda i file solo online e li rilegge quando l'attributo sparisce (`test_file_scaricato_si_rilegge_anche_con_firma_uguale`) |
| 137 | Script di modifica nello stesso comando di `pytest` su 5 file: l'hook ha fermato tutto e la modifica non è stata applicata (stessa causa del n. 3 di S15b-A) | Banale | S15b-B1 (revisione #98) | Già in regola: modifiche e `pytest` in comandi separati, al massimo 3 file di test |
