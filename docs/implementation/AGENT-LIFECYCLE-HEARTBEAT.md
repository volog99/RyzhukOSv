# Punto 14 — Agent Lifecycle & Heartbeat

## Obiettivo
Stato operativo affidabile per ogni agente: registrazione, heartbeat,
disponibilità, lavoro corrente, degrado, offline e stop.

## Regole
- Un heartbeat scaduto porta l'agente a OFFLINE.
- OFFLINE non può ricevere nuovo lavoro.
- DEGRADED non riceve nuovo lavoro.
- STOPPED non può essere riattivato con un heartbeat.
- Il lavoro perso non viene riassegnato automaticamente: recovery resta esplicito.

## Integrazione
Il daemon esistente gestisce autenticazione e heartbeat di trasporto.
Questo registro gestisce lo stato operativo applicativo.
Non crea database, queue o policy duplicate.

## Costi
Una tantum: €0 infrastruttura aggiuntiva.
Ricorrente: €0/mese infrastruttura aggiuntiva.
Nessun provider AI aggiuntivo.
