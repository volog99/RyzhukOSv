# Agent Message Bus

## Scopo

Il Message Bus e' il canale operativo interno tra agenti. La chat comune resta
una superficie di discussione e osservazione, non la fonte primaria di
coordinamento.

## Contratto

Il bus usa `ryzhuk_os.contracts.events.EventEnvelope` e
`ContractRepository` gia' presenti nel progetto. Non introduce un secondo
database.

Messaggi supportati:

- `intent_route`
- `task_assignment`
- `context_request`
- `context_answer`
- `handoff`
- `artifact_created`
- `patch_proposal`
- `review_request`
- `review_result`
- `blocker`
- `decision_record`
- `cost_warning`

Ogni messaggio richiede mittente, destinatario, sintesi e almeno
`project_id` oppure `task_id`.

## Delivery

La semantica iniziale e' **at-least-once**:

1. `publish()` registra un evento durevole.
2. `pending()` recupera i messaggi non terminali per destinatario.
3. `ack()` registra una conferma separata.
4. `reject()` registra un rifiuto con motivazione.
5. Un eventuale listener locale e' best-effort e non puo' impedire la
   persistenza.

Gli ack/reject sono eventi correlati al `message_id`, quindi sono auditabili e
riproducibili.

## Economia e precisione

Il bus trasporta una sintesi e riferimenti a context/artifact, non grandi
blocchi di conversazione. Il Context Broker del punto successivo potra'
risolvere i riferimenti solo quando servono. Questo evita di usare la chat
comune come contenitore obbligatorio del contesto di ogni agente.

## Limiti della fase 1

Questa fase non decide ancora *chi* deve ricevere un task e non esegue il task:
routing/orchestrazione appartengono alle fasi successive. Non viene quindi
introdotta una falsa autonomia nel bus.
