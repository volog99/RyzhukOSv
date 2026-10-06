# Punto 7 - Agent Workspace

## Obiettivo

Dare a ogni agente un'unica superficie operativa per vedere e aggiornare il
proprio lavoro senza costringerlo a usare la chat condivisa.

Il workspace e una facciata: non crea un nuovo database, una nuova coda o un
nuovo protocollo.

## Componenti

- Inbox: AgentInbox / AgentMessageBus
- Tasks: WorkOrderEngine
- Artifacts: ArtifactStore
- Decisions: eventi durevoli EventEnvelope
- Outbox: invio tramite lo stesso AgentMessageBus
- Snapshot: vista aggregata e filtrata per agente/progetto.

## Flusso

Director -> Work Order -> Message Bus -> Agent Workspace

L'agente puo:
1. leggere i messaggi destinati a lui;
2. vedere solo i Work Order assegnati a lui;
3. vedere lo stato del lavoro;
4. registrare una decisione con motivazione ed evidenze;
5. registrare un artefatto tramite content hash;
6. rispondere ad altri agenti attraverso il Message Bus.

La chat rimane una superficie utente opzionale, non la fonte di verita.

## Isolamento

Lo snapshot e filtrato per agent_id. Un agente non puo modificare l'identita
del workspace quando invia un messaggio. Ack/reject continuano a essere
autorizzati dal Message Bus in base al destinatario reale.

## Persistenza

Il workspace riutilizza ContractRepository, AgentMessageBus e ArtifactStore.
Non introduce una seconda persistenza per lo stato operativo.

## Costi

- Una tantum infrastruttura: EUR 0
- Ricorrente infrastruttura: EUR 0/mese
- AI aggiuntiva: EUR 0 nel componente
- eventuale storage reale degli artefatti resta un costo dipendente dalla
  dimensione dei dati, non dal workspace.
