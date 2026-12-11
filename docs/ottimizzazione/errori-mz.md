# Errori del blocco MZ (bozza)

Bozza per tappa: si riunisce in `errori.md` con `scripts/riunisci_errori.py` nella PR di chiusura del blocco.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Nella prova rossa due aiuti dei test erano sbagliati e si sono visti solo col codice scritto: `exec` di un modulo con `dataclass` senza registrarlo in `sys.modules`, e `from ryzhuk_os import x` letto come import di `ryzhuk_os` invece di `ryzhuk_os.x`; corretti dopo il commit rosso senza toccare le asserzioni | Banale | MZ0a | Gli aiuti dei test che eseguono sorgente o leggono import si provano subito su un caso noto; lo fanno ora `tests/motore/test_aggiunta_plugin.py` (`esegui_sorgente`) e `tests/test_architecture_motore.py` (`import_assoluti`) |
| 2 | Un `importlib.import_module` nuovo (`motore/registro.py:_carica`) e' arrivato in CI senza voce in `tests/uscite_approvate.json`: il test della scansione delle uscite non era fra quelli eseguiti in locale | Medio | MZ0a | Chi aggiunge import dinamici, rete, processi o file nel backend esegue in locale anche `tests/test_egress_choke.py`; il test stesso resta il controllo automatico |
| 3 | La scansione dei plugin ammetteva moduli interi: un modulo ammesso riesponeva sys/os/inspect (`typing.sys`) e `operator.attrgetter`/`str.format` leggevano attributi per stringa | Medio | MZ0a | Elenco di nomi per modulo in `motore/controllo.py` (`NOMI_PER_MODULO`), provato in `tests/motore/test_plugin_contratto.py`; una scansione si scrive a elenco ammesso fin dall'inizio, mai a divieti |
| 4 | Un test rosso di MZ0b presupponeva che ogni contratto motore-* rifiutasse dati vuoti (`motore-esito` ha tutti i campi facoltativi e li accetta): l'asserzione e' stata allargata dopo il commit rosso | Banale | MZ0b | Un test che scorre `REGISTRATI` non presuppone campi obbligatori: verifica l'esito atteso (oggetto con la versione della busta o errore diverso da quello di versione) |
