# Errori della verifica «rotte admin»

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | `GET /api/ledger` (`ryzhuk_os/server.py:2002`) e `GET /api/cognitive/state` (`server.py:5373`) non chiamano `is_admin()`: un operatore legge le righe del registro firmato e le voci dell'Owner Inbox. L'interfaccia mostra a tutti la scheda «firmato» (`web/index.html:4995`) e la pagina `org/cognitive` (`web/index.html:7676`), quindi un 403 da solo la romperebbe (`led.rows.map` su `undefined`, `web/index.html:5114`) | Grave | rotte-admin | Ogni rotta GET con dati di altri utenti, del registro o dei segreti ha un test «operatore → 403» (`tests/test_admin_read_routes.py`); la pagina che la legge va in `SOLO_AMMINISTRATORE` (`web/index.html`) nella stessa PR |
| 2 | Stesso difetto su `GET /api/audit`, `/api/traces`, `/api/traces/<id>`, `/api/otel/traces`; `GET /api/panel` dava a un operatore audit, attese e proposte di tutti gli agenti | Grave | rotte-admin | Rotte bloccate con `is_admin()`; il pannello filtra con `_own_agent_rows` (solo agenti di proprietà, non i condivisi); test in `tests/test_admin_read_routes.py` |
| 3 | Dalla revisione: gli stessi dati uscivano ancora da `/api/state` (attese), `GET /api/proposals`, e un operatore poteva decidere sulle voci dell'Owner Inbox (`POST /api/cognitive/inbox/...`); la navigazione diretta (`#/controllo/firmato`) apriva le pagine nascoste | Medio | rotte-admin (rev. #88) | Quando si protegge un dato si cercano tutte le rotte che lo restituiscono (`grep` sulla funzione dello Store) e anche le scritture sullo stesso oggetto; `vai()` passa da `paginaVisibile`; test in `tests/test_admin_read_routes.py` |
