# Agent Control Plane

Coordina i servizi gia' presenti prima di far partire lavoro su un agente.

1. AgentLifecycle verifica lease, heartbeat e stato.
2. permissions e Gate applicano la policy esistente.
3. WorkOrderEngine resta l'autorita' sullo stato del lavoro.
4. AgentMessageBus comunica blocker e altri eventi.

Non introduce un secondo policy engine, queue o database.

Regole:
- fail-closed: agente non vivo = nessuna assegnazione;
- capability negata = nessuna assegnazione;
- assegnazione e claim vengono registrati in sequenza;
- completamento libera la lease;
- rifiuto esplicito libera la lease e invia un blocker al Director.

Costi: infrastruttura aggiuntiva €0 una tantum / €0 al mese.
