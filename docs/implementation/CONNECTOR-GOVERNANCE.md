# Connector Governance

Separa il trasporto MCP esistente dalla decisione di fidarsi di un connettore.

Lifecycle: discover -> quarantine -> verify -> owner approval -> admit -> disable/update.

Regole:
- discovery non avvia processi;
- licenza e sicurezza sono obbligatorie;
- approvazione esplicita;
- update torna in quarantena e azzera le verifiche;
- in produzione l'admission e' read-only;
- nessun segreto nel manifest;
- snapshot/restore permette la persistenza nello Store esistente;
- il manager non esegue il connettore: transport, lease e policy restano separati.

Costo software: €0. Infrastruttura aggiuntiva: €0. Costi API: variabili solo per i servizi scelti.
