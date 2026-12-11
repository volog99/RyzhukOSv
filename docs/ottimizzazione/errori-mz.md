# Errori del blocco MZ (bozza)

Bozza per tappa: si riunisce in `errori.md` con `scripts/riunisci_errori.py` nella PR di chiusura del blocco.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Nella prova rossa due aiuti dei test erano sbagliati e si sono visti solo col codice scritto: `exec` di un modulo con `dataclass` senza registrarlo in `sys.modules`, e `from ryzhuk_os import x` letto come import di `ryzhuk_os` invece di `ryzhuk_os.x`; corretti dopo il commit rosso senza toccare le asserzioni | Banale | MZ0a | Gli aiuti dei test che eseguono sorgente o leggono import si provano subito su un caso noto; lo fanno ora `tests/motore/test_aggiunta_plugin.py` (`esegui_sorgente`) e `tests/test_architecture_motore.py` (`import_assoluti`) |
