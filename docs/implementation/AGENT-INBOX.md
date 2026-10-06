# Agent Inbox

## Stato
Punto 5 completato.

L'Inbox è una vista operativa per singolo agente sopra AgentMessageBus.
Non introduce database, coda o protocollo duplicato.

## API
- list() per messaggi pendenti;
- filtri per progetto, task e tipo;
- get() per un messaggio specifico;
- acknowledge() e reject() usando automaticamente l'identità dell'agente;
- subscribe() per notifiche locali filtrate.

## Flusso
Director -> WorkOrderEngine -> MessageBus -> AgentInbox -> Agent

L'agente non deve leggere la chat generale per capire cosa deve fare.
La chat resta una superficie UI.

## Sicurezza
L'identità dell'agente è fissata all'istanza Inbox. Un agente diverso non può
confermare o rifiutare un messaggio destinato a un altro destinatario.

## Costi
- una tantum infrastruttura: EUR 0;
- ricorrente infrastruttura: EUR 0;
- AI aggiuntiva: EUR 0 nel MVP.
