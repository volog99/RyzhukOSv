# Marketplace persistence

## Stato

Il marketplace di RyzhukOS ora mantiene il proprio stato nel database SQLite già usato dal `Store`.

Chiave persistente:

`marketplace.packages.v1`

## Cosa viene salvato

Per ogni package:

- manifest e versione;
- checksum;
- sorgente;
- licenza;
- dipendenze/capabilities/permissions;
- verifiche security e license;
- approvazione;
- stato corrente;
- versione installata;
- storico delle transizioni.

Non vengono salvati:

- credenziali;
- token;
- contenuto scaricato;
- codice eseguibile.

## Ciclo

`discover -> quarantined -> verify -> approved -> installed`

Ogni transizione viene persistita immediatamente. Un riavvio del server ricostruisce il registro dal database.

Gli aggiornamenti riportano sempre il package in quarantena e azzerano approvazioni/verifiche, quindi una nuova versione non eredita automaticamente la fiducia della precedente.

## Sicurezza

La persistenza usa il meccanismo `settings` già esistente nello Store: non viene introdotto un secondo database o un secondo sistema di verità.

Il Marketplace Installer continua a impedire l'installazione automatica di plugin eseguibili arbitrari.

## Costi

- infrastruttura aggiuntiva: €0;
- database aggiuntivo: €0;
- costo mensile aggiuntivo: €0.
