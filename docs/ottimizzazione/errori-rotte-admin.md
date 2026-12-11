# Errori della verifica «rotte admin»

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | `GET /api/ledger` (`ryzhuk_os/server.py:2002`) e `GET /api/cognitive/state` (`server.py:5373`) non chiamano `is_admin()`: un operatore legge le righe del registro firmato e le voci dell'Owner Inbox. L'interfaccia mostra a tutti la scheda «firmato» (`web/index.html:4995`) e la pagina `org/cognitive` (`web/index.html:7676`), quindi un 403 da solo la romperebbe (`led.rows.map` su `undefined`, `web/index.html:5114`) | Grave | rotte-admin | Ogni rotta GET con dati di altri utenti, del registro o dei segreti ha un test «operatore → 403» (`tests/test_admin_read_routes.py`); la scheda dell'interfaccia si nasconde con `eAmministratore()` nella stessa PR della correzione |
